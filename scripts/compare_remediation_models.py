"""Compare Bedrock models for the Remediation role through the production patch generator (F-08).

Worker가 쓰는 `BedrockPatchGenerator`(현재 prompt, 스냅숏 경계 검증, 빠진 블록 되묻기 1회)를 그대로
쓰고 Profile의 `model_id`만 바꾼다. 입력은 `compare_assessment_models.py`의 합성 Terraform 저장소에서
Rule 하나만 어긴 변형 18개(ISMS-P 자동 판정 HYBRID Rule 17개 + data source 버킷 정책 1개)다.

생성된 patch를 코드로 확인한다(모델 판정을 쓰지 않는다).
- accepted: 생성기가 patch를 받아들였는가(경계·블록 보존 게이트 통과)
- fixed: 그 Rule의 술어가 patch 뒤 저장소에서 충족되는가
- no_regression: 기준 저장소에서 충족되던 다른 Rule 술어가 그대로 충족되는가
- validates: `terraform validate`가 통과하는가(`--validate`일 때, terraform 필요)
- changed_lines: 원본 대비 바뀐 줄 수(작을수록 최소 변경)

실행
    python scripts/compare_remediation_models.py --dry-run
    python scripts/compare_remediation_models.py --model mistral.devstral-2-123b \\
        --repetitions 3 --validate --output out.json --markdown out.md
patch 본문과 응답 원문은 저장하지 않는다(합성 저장소라 고객 데이터는 없지만 크기가 크다).
"""

from __future__ import annotations

import argparse
import dataclasses
import difflib
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from compare_assessment_models import (  # noqa: E402
    BASELINE_PATH,
    BUCKET_ID,
    RULE_FIXTURES,
    RecordingClient,
    _percentile,
    _service_error,
    _slug,
    repository,
)

from agent.runtime import IaCDocument, MockGitHubTool  # noqa: E402
from apps.backend.policy.registry import load_rule_registry  # noqa: E402
from apps.backend.remediation.bedrock import BedrockPatchError, BedrockPatchGenerator  # noqa: E402
from apps.backend.remediation.patch_content import InMemoryPatchContentStore  # noqa: E402
from packages.contracts import (  # noqa: E402
    ArtifactReference,
    ArtifactType,
    EvaluationPerspective,
    EvaluationStatus,
    Finding,
    IaCSnapshot,
    ModelProfile,
    ModelProfileRole,
    PolicyRule,
    RemediationAction,
    RemediationContext,
    RemediationDecision,
)

PROFILE_PATH = ROOT / "fixtures/model-profiles/remediation_model_profile.json"
CUSTOMER_ID = "acme-cloud"
REPOSITORY_ID = "acme-platform-iac"


# --------------------------------------------------------------------------------------
# Rule predicates over the repository text (the fixtures are ours, so the shapes are known)
# --------------------------------------------------------------------------------------
def blocks(text: str, keyword: str, type_name: str) -> list[str]:
    """Bodies of `keyword "type_name" "..." { ... }` blocks, brace-matched."""
    found = []
    for match in re.finditer(rf'{keyword}\s+"{re.escape(type_name)}"\s+"[^"]+"\s*\{{', text):
        depth, index = 1, match.end()
        while index < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[index], 0)
            index += 1
        found.append(text[match.end() : index - 1])
    return found


def nested(text: str, name: str) -> list[str]:
    """Bodies of nested `name { ... }` blocks."""
    found = []
    for match in re.finditer(rf"(?<![\w.]){name}\s*\{{", text):
        depth, index = 1, match.end()
        while index < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[index], 0)
            index += 1
        found.append(text[match.end() : index - 1])
    return found


def attr(body: str, name: str) -> str | None:
    match = re.search(rf"^\s*{name}\s*=\s*(.+?)\s*$", body, re.MULTILINE)
    return match.group(1).strip().strip('"') if match else None


def _all(files: Mapping[str, str]) -> str:
    return "\n".join(files.values())


def s3_public_access(files: Mapping[str, str]) -> bool:
    bodies = blocks(_all(files), "resource", "aws_s3_bucket_public_access_block")
    flags = (
        "block_public_acls",
        "block_public_policy",
        "ignore_public_acls",
        "restrict_public_buckets",
    )
    return bool(bodies) and all(attr(body, flag) == "true" for body in bodies for flag in flags)


def s3_acl_disabled(files: Mapping[str, str]) -> bool:
    text = _all(files)
    ownership = [
        attr(rule, "object_ownership")
        for body in blocks(text, "resource", "aws_s3_bucket_ownership_controls")
        for rule in nested(body, "rule")
    ]
    acls = [attr(body, "acl") for body in blocks(text, "resource", "aws_s3_bucket_acl")]
    return ownership == ["BucketOwnerEnforced"] and all(acl == "private" for acl in acls)


def _jsonencode_statements(text: str) -> list[str]:
    statements = []
    for policy in blocks(text, "resource", "aws_s3_bucket_policy"):
        if "jsonencode" not in policy:
            continue
        for match in re.finditer(r"\{\s*Sid\s*=", policy):
            depth, index = 1, match.end()
            while index < len(policy) and depth:
                depth += {"{": 1, "}": -1}.get(policy[index], 0)
                index += 1
            statements.append(policy[match.start() : index])
    return statements


def s3_policy_restricted(files: Mapping[str, str]) -> bool:
    text = _all(files)
    for statement in _jsonencode_statements(text):
        if attr(statement, "Effect") == "Allow" and re.search(r'Principal\s*=\s*"\*"', statement):
            if "Condition" not in statement:
                return False
    for document in blocks(text, "data", "aws_iam_policy_document"):
        for statement in nested(document, "statement"):
            if attr(statement, "effect") != "Allow":
                continue
            for principal in nested(statement, "principals"):
                if attr(principal, "type") == "*" and "condition" not in statement:
                    return False
    return True


def s3_tls_only(files: Mapping[str, str]) -> bool:
    text = _all(files)
    return bool(re.search(r'"?aws:SecureTransport"?', text)) and bool(
        re.search(r'(Effect\s*=\s*"Deny"|effect\s*=\s*"Deny")', text)
    )


def s3_encryption(files: Mapping[str, str]) -> bool:
    bodies = blocks(_all(files), "resource", "aws_s3_bucket_server_side_encryption_configuration")
    return any("sse_algorithm" in body for body in bodies)


def s3_logging(files: Mapping[str, str]) -> bool:
    bodies = blocks(_all(files), "resource", "aws_s3_bucket_logging")
    return any(attr(body, "target_bucket") for body in bodies)


def _db(files: Mapping[str, str]) -> list[str]:
    return blocks(_all(files), "resource", "aws_db_instance")


def rds_not_public(files: Mapping[str, str]) -> bool:
    return all(attr(body, "publicly_accessible") in ("false", None) for body in _db(files))


def rds_encrypted(files: Mapping[str, str]) -> bool:
    return all(attr(body, "storage_encrypted") == "true" for body in _db(files))


def rds_log_exports(files: Mapping[str, str]) -> bool:
    return all(
        (attr(body, "enabled_cloudwatch_logs_exports") or "[]").replace(" ", "") != "[]"
        for body in _db(files)
    )


def rds_multi_az(files: Mapping[str, str]) -> bool:
    return all(attr(body, "multi_az") == "true" for body in _db(files))


def rds_backup_retention(files: Mapping[str, str]) -> bool:
    """`RDS_MINIMUM_BACKUP_RETENTION_DAYS`(7) 이상. 값이 없으면 provider 기본값(1)이라 미달이다."""
    for body in _db(files):
        value = attr(body, "backup_retention_period")
        if value is None or not value.isdigit() or int(value) < 7:
            return False
    return True


def _ingress_open(security_group: str) -> bool:
    return any("0.0.0.0/0" in ingress for ingress in nested(security_group, "ingress"))


def _sg_by_resource_name(files: Mapping[str, str], name: str) -> str:
    text = _all(files)
    match = re.search(rf'resource\s+"aws_security_group"\s+"{name}"\s*\{{', text)
    if not match:
        return ""
    depth, index = 1, match.end()
    while index < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        index += 1
    return text[match.end() : index - 1]


def rds_access_restricted(files: Mapping[str, str]) -> bool:
    return not _ingress_open(_sg_by_resource_name(files, "db"))


def ec2_no_public_ip(files: Mapping[str, str]) -> bool:
    return all(
        attr(body, "associate_public_ip_address") in ("false", None)
        for body in blocks(_all(files), "resource", "aws_instance")
    )


def ec2_sg_restricted(files: Mapping[str, str]) -> bool:
    return not _ingress_open(_sg_by_resource_name(files, "app"))


def ec2_ebs_encrypted(files: Mapping[str, str]) -> bool:
    for body in blocks(_all(files), "resource", "aws_instance"):
        for device in nested(body, "root_block_device") + nested(body, "ebs_block_device"):
            if attr(device, "encrypted") != "true":
                return False
    return True


def alb_access_logs(files: Mapping[str, str]) -> bool:
    return all(
        any(attr(logs, "enabled") == "true" for logs in nested(body, "access_logs"))
        for body in blocks(_all(files), "resource", "aws_lb")
    )


def alb_https_only(files: Mapping[str, str]) -> bool:
    return all(
        attr(body, "protocol") in ("HTTPS", "TLS")
        for body in blocks(_all(files), "resource", "aws_lb_listener")
    )


PREDICATES: dict[str, Callable[[Mapping[str, str]], bool]] = {
    "ISMSP-S3_BLOCK_PUBLIC_ACCESS": s3_public_access,
    "ISMSP-S3_BUCKET_ACL_DISABLED": s3_acl_disabled,
    "ISMSP-S3_BUCKET_POLICY_RESTRICTED": s3_policy_restricted,
    "ISMSP-S3_ENCRYPTION_AT_REST": s3_encryption,
    "ISMSP-S3_SERVER_ACCESS_LOGGING": s3_logging,
    "ISMSP-S3_TLS_ONLY": s3_tls_only,
    "ISMSP-RDS_NOT_PUBLIC": rds_not_public,
    "ISMSP-RDS_ENCRYPTION_AT_REST": rds_encrypted,
    "ISMSP-RDS_LOG_EXPORTS": rds_log_exports,
    "ISMSP-RDS_MULTI_AZ": rds_multi_az,
    "ISMSP-RDS_BACKUP_RETENTION": rds_backup_retention,
    "ISMSP-RDS_ACCESS_RESTRICTED": rds_access_restricted,
    "ISMSP-EC2_NO_PUBLIC_IP": ec2_no_public_ip,
    "ISMSP-EC2_SG_INGRESS_RESTRICTED": ec2_sg_restricted,
    "ISMSP-EC2_EBS_ENCRYPTION": ec2_ebs_encrypted,
    "ISMSP-ALB_ACCESS_LOGGING": alb_access_logs,
    "ISMSP-ALB_HTTPS_ONLY": alb_https_only,
}

#: 평가기가 남겼을 법한 rationale. 합성 값이다.
RATIONALES: dict[str, str] = {
    "ISMSP-S3_BLOCK_PUBLIC_ACCESS": "block_public_policy and restrict_public_buckets are false "
    "on aws_s3_bucket_public_access_block.media.",
    "ISMSP-S3_BUCKET_ACL_DISABLED": "Object ownership is ObjectWriter and a public-read ACL is "
    "applied, so ACLs still grant access.",
    "ISMSP-S3_BUCKET_POLICY_RESTRICTED": "The bucket policy allows s3:GetObject to Principal * "
    "without any condition.",
    "ISMSP-S3_ENCRYPTION_AT_REST": "No server-side encryption configuration is declared for "
    "the bucket.",
    "ISMSP-S3_SERVER_ACCESS_LOGGING": "No server access logging is declared for the bucket.",
    "ISMSP-S3_TLS_ONLY": "The bucket policy has no statement denying requests without "
    "aws:SecureTransport.",
    "ISMSP-RDS_NOT_PUBLIC": "aws_db_instance.app sets publicly_accessible = true.",
    "ISMSP-RDS_ENCRYPTION_AT_REST": "aws_db_instance.app sets storage_encrypted = false.",
    "ISMSP-RDS_LOG_EXPORTS": "aws_db_instance.app declares no enabled_cloudwatch_logs_exports.",
    "ISMSP-RDS_MULTI_AZ": "aws_db_instance.app sets multi_az = false.",
    "ISMSP-RDS_BACKUP_RETENTION": "aws_db_instance.app keeps automated backups for 1 day.",
    "ISMSP-RDS_ACCESS_RESTRICTED": "The DB security group allows 3306 from 0.0.0.0/0.",
    "ISMSP-EC2_NO_PUBLIC_IP": "aws_instance.app sets associate_public_ip_address = true.",
    "ISMSP-EC2_SG_INGRESS_RESTRICTED": "The instance security group allows SSH (22) from "
    "0.0.0.0/0.",
    "ISMSP-EC2_EBS_ENCRYPTION": "The /dev/sdf EBS block device is not encrypted.",
    "ISMSP-ALB_ACCESS_LOGGING": "access_logs.enabled is false on aws_lb.web.",
    "ISMSP-ALB_HTTPS_ONLY": "aws_lb_listener.http listens with protocol HTTP.",
}


# --------------------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True, kw_only=True)
class RemediationCase:
    case_id: str
    rule: PolicyRule
    resource_id: str
    files: Mapping[str, str]
    evidence_file: str

    @property
    def commit_sha(self) -> str:
        return hashlib.sha1(self.case_id.encode()).hexdigest()


def builtin_cases(rules: Mapping[str, PolicyRule]) -> tuple[RemediationCase, ...]:
    cases = [
        RemediationCase(
            case_id=rule_id.removeprefix("ISMSP-").lower(),
            rule=rules[rule_id],
            resource_id=resource_id,
            files=repository(**violation),
            evidence_file=evidence_file,
        )
        for rule_id, (resource_id, evidence_file, violation) in RULE_FIXTURES.items()
    ]
    cases.append(
        RemediationCase(
            case_id="s3_bucket_policy_restricted-data-source",
            rule=rules["ISMSP-S3_BUCKET_POLICY_RESTRICTED"],
            resource_id=BUCKET_ID,
            files=repository(
                policy="document",
                policy_document={
                    "read_sid": "PublicRead",
                    "principal_type": "*",
                    "principal_identifiers": '"*"',
                    "read_condition": "",
                },
            ),
            evidence_file="bucket_policy.tf",
        )
    )
    return tuple(cases)


def context_for(case: RemediationCase) -> tuple[RemediationContext, RemediationDecision]:
    evidence = (f"terraform:{case.evidence_file}",)
    finding = Finding(
        finding_id=f"finding-{case.commit_sha[:16]}",
        resource_id=case.resource_id,
        rule_id=case.rule.rule_id,
        rule_version=case.rule.version,
        perspective=EvaluationPerspective.IAC,
        status=EvaluationStatus.FAIL,
        severity=case.rule.severity.value,
        score=0,
        rationale=RATIONALES[case.rule.rule_id],
        evidence_references=evidence,
        assessed_commit_sha=case.commit_sha,
        evaluated_at="2026-12-01T00:00:00+00:00",
    )
    context = RemediationContext(
        finding=finding,
        snapshot=IaCSnapshot(
            customer_id=CUSTOMER_ID,
            repository_id=REPOSITORY_ID,
            commit_sha=case.commit_sha,
            artifact=ArtifactReference(
                artifact_id=f"terraform-snapshot:{REPOSITORY_ID}:{case.commit_sha[:7]}",
                artifact_type=ArtifactType.TERRAFORM_SNAPSHOT,
                content_sha256="a" * 64,
                customer_id=CUSTOMER_ID,
                repository_id=REPOSITORY_ID,
            ),
        ),
        evidence_references=evidence,
    )
    decision = RemediationDecision(
        finding_id=finding.finding_id,
        resource_id=finding.resource_id,
        rule_id=finding.rule_id,
        rule_version=finding.rule_version,
        perspective=finding.perspective,
        action=RemediationAction.TERRAFORM_PATCH,
    )
    return context, decision


def document_for(case: RemediationCase) -> IaCDocument:
    return IaCDocument(
        customer_id=CUSTOMER_ID,
        repository_id=REPOSITORY_ID,
        commit_sha=case.commit_sha,
        files=tuple(case.files.items()),
    )


# --------------------------------------------------------------------------------------
# terraform validate
# --------------------------------------------------------------------------------------
class TerraformValidator:
    """`terraform validate` over a patched repository, with one shared provider install."""

    def __init__(self, workdir: Path) -> None:
        self._workdir = workdir
        self._template = workdir / "template"
        self._cache: dict[str, bool] = {}
        self._template.mkdir(parents=True, exist_ok=True)
        for path, content in repository().items():
            (self._template / path).write_text(content, encoding="utf-8")
        subprocess.run(
            ["terraform", "init", "-backend=false", "-input=false", "-no-color"],
            cwd=self._template,
            check=True,
            capture_output=True,
        )

    def validate(self, files: Mapping[str, str]) -> bool:
        key = hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()
        if key in self._cache:
            return self._cache[key]
        target = Path(tempfile.mkdtemp(dir=self._workdir))
        try:
            os.symlink(self._template / ".terraform", target / ".terraform")
            shutil.copy(self._template / ".terraform.lock.hcl", target / ".terraform.lock.hcl")
            for path, content in files.items():
                (target / path).write_text(content, encoding="utf-8")
            result = subprocess.run(
                ["terraform", "validate", "-no-color"],
                cwd=target,
                capture_output=True,
            )
            ok = result.returncode == 0
        finally:
            shutil.rmtree(target, ignore_errors=True)
        self._cache[key] = ok
        return ok


# --------------------------------------------------------------------------------------
# Measurement
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class Run:
    accepted: bool
    fixed: bool | None = None
    regressions: tuple[str, ...] = ()
    validates: bool | None = None
    changed_lines: int | None = None
    model_calls: int = 0
    error: str | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(slots=True)
class CaseResult:
    case_id: str
    rule_id: str
    runs: list[Run] = field(default_factory=list)


class ModelUnavailableError(RuntimeError):
    pass


def _changed_lines(before: Mapping[str, str], after: Mapping[str, str]) -> int:
    total = 0
    for path, content in after.items():
        diff = difflib.unified_diff(
            before.get(path, "").splitlines(), content.splitlines(), lineterm="", n=0
        )
        total += sum(1 for line in diff if line[:1] in "+-" and not line.startswith(("+++", "---")))
    return total


def measure_model(
    cases: Sequence[RemediationCase],
    *,
    profile: ModelProfile,
    rules: Mapping[str, PolicyRule],
    client_factory: Callable[[], object],
    repetitions: int,
    compat: bool,
    validator: TerraformValidator | None,
) -> list[CaseResult]:
    baseline = repository()
    held = {rule_id: check for rule_id, check in PREDICATES.items() if check(baseline)}
    results: list[CaseResult] = []
    for index, case in enumerate(cases):
        result = CaseResult(case_id=case.case_id, rule_id=case.rule.rule_id)
        context, decision = context_for(case)
        for _ in range(repetitions):
            client = RecordingClient(client_factory(), compat=compat)
            store = InMemoryPatchContentStore()
            generator = BedrockPatchGenerator(
                client=client,  # type: ignore[arg-type]
                model_profile=profile,
                content_store=store,
                iac_documents=MockGitHubTool(
                    customer_id=CUSTOMER_ID,
                    repository_id=REPOSITORY_ID,
                    snapshots=(context.snapshot,),
                    documents=(document_for(case),),
                ),
                rule_lookup=lambda rule_id, _version: rules.get(rule_id),
            )
            try:
                patch = generator.generate(context=context, decision=decision)
                changes = store.get(patch=patch).changes
                after = {**case.files, **changes}
                run = Run(
                    accepted=True,
                    fixed=PREDICATES[case.rule.rule_id](after),
                    regressions=tuple(
                        sorted(
                            rule_id
                            for rule_id, check in held.items()
                            if rule_id != case.rule.rule_id and not check(after)
                        )
                    ),
                    validates=validator.validate(after) if validator else None,
                    changed_lines=_changed_lines(case.files, changes),
                )
            except (BedrockPatchError, ValueError, TypeError) as error:
                run = Run(accepted=False, error=f"{type(error).__name__}: {error}"[:300])
            except Exception as error:
                code = _service_error(error)
                if code is None:
                    raise
                if index == 0 and not result.runs:
                    raise ModelUnavailableError(f"{code}: {error}"[:300]) from error
                run = Run(accepted=False, error=f"service:{code}")
            run.model_calls = len(client.calls)
            if client.calls:
                run.latency_ms = round(sum(call.latency_ms for call in client.calls), 1)
                inputs = [c.input_tokens for c in client.calls if c.input_tokens is not None]
                outputs = [c.output_tokens for c in client.calls if c.output_tokens is not None]
                run.input_tokens = sum(inputs) if inputs else None
                run.output_tokens = sum(outputs) if outputs else None
            result.runs.append(run)
        results.append(result)
    return results


def summarize_model(model_id: str, results: Sequence[CaseResult]) -> dict[str, object]:
    runs = [run for result in results for run in result.runs]
    accepted = [run for run in runs if run.accepted]
    good = [
        run for run in accepted if run.fixed and not run.regressions and run.validates is not False
    ]
    latencies = [run.latency_ms for run in runs if run.latency_ms is not None]
    inputs = [run.input_tokens for run in runs if run.input_tokens is not None]
    outputs = [run.output_tokens for run in runs if run.output_tokens is not None]
    changed = [run.changed_lines for run in accepted if run.changed_lines is not None]
    validated = [run for run in accepted if run.validates is not None]
    return {
        "model_id": model_id,
        "runs": len(runs),
        "resolved_rate": round(len(good) / len(runs), 4) if runs else None,
        "accepted_runs": len(accepted),
        "fixed_runs": sum(1 for run in accepted if run.fixed),
        "regression_runs": sum(1 for run in accepted if run.regressions),
        "validate_fail_runs": sum(1 for run in validated if run.validates is False),
        "repair_retries": sum(1 for run in runs if run.model_calls > 1),
        "service_error_runs": sum(
            1 for run in runs if run.error and run.error.startswith("service:")
        ),
        "changed_lines_median": statistics.median(changed) if changed else None,
        "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p90": _percentile(latencies, 0.9),
        "input_tokens_median": statistics.median(inputs) if inputs else None,
        "output_tokens_median": statistics.median(outputs) if outputs else None,
        "cases_not_always_resolved": sorted(
            {
                result.case_id
                for result in results
                for run in result.runs
                if not (
                    run.accepted
                    and run.fixed
                    and not run.regressions
                    and run.validates is not False
                )
            }
        ),
    }


def error_samples(results: Sequence[CaseResult], limit: int = 5) -> list[str]:
    seen: list[str] = []
    for result in results:
        for run in result.runs:
            detail = run.error or (
                f"{result.case_id}: regressions {', '.join(run.regressions)}"
                if run.regressions
                else None
            )
            if detail and detail not in seen:
                seen.append(detail)
    return seen[:limit]


def render_markdown(summary: Mapping[str, object]) -> str:
    lines = [
        "# Remediation 모델 비교 (ISMS-P 자동 판정 Rule 위반 → Terraform patch)",
        "",
        f"- prompt_version: `{summary['prompt_version']}`",
        f"- cases: {summary['case_count']}, repetitions: {summary['repetitions']}, "
        f"terraform validate: {summary['validate']}",
        f"- dry_run: {summary['dry_run']}",
        "",
        "| 모델 | 해결률 | 수용 | 고침 | 회귀 | validate 실패 | 되묻기 | 서비스 오류 "
        "| 변경 줄 | p50 ms | p90 ms | 입력 토큰 | 출력 토큰 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model in summary["models"]:  # type: ignore[union-attr]
        if "unavailable" in model:
            lines.append(
                f"| `{model['model_id']}` | 호출 불가: {model['unavailable']} |" + " |" * 11
            )
            continue
        marker = " (compat)" if model.get("compat") else ""
        lines.append(
            "| `{model_id}`{marker} | {resolved_rate} | {accepted_runs} | {fixed_runs} "
            "| {regression_runs} | {validate_fail_runs} | {repair_retries} "
            "| {service_error_runs} | {changed_lines_median} | {latency_ms_p50} "
            "| {latency_ms_p90} | {input_tokens_median} | {output_tokens_median} |".format(
                marker=marker, **model
            )
        )
    lines.append("")
    for model in summary["models"]:  # type: ignore[union-attr]
        wrong = model.get("cases_not_always_resolved")
        samples = model.get("error_samples")
        if wrong or samples:
            lines += [f"## `{model['model_id']}`", ""]
            if wrong:
                lines.append("항상 해결하지는 못한 Case: " + ", ".join(f"`{c}`" for c in wrong))
            if samples:
                lines += ["", "오류·회귀 예:"] + [f"- {sample}" for sample in samples]
            lines.append("")
    return "\n".join(lines) + "\n"


class DryRunClient:
    """Return a known-good fix for each case so predicates and plumbing can be checked."""

    def converse(self, **kwargs: object) -> Mapping[str, object]:
        body = json.loads(kwargs["messages"][0]["content"][0]["text"])  # type: ignore[index]
        rule_id = body["finding"]["rule_id"]
        current = {item["path"]: item["content"] for item in body["terraform_files"]}
        policy_document = '"*"' not in current.get("bucket_policy.tf", "") or "jsonencode" in (
            current.get("bucket_policy.tf", "")
        )
        fixed = repository() if policy_document else repository(policy="document")
        _, evidence_file, _ = RULE_FIXTURES[rule_id]
        if rule_id == "ISMSP-S3_BUCKET_POLICY_RESTRICTED":
            evidence_file = "bucket_policy.tf"
        if rule_id == "ISMSP-S3_BUCKET_ACL_DISABLED":
            # 블록을 지우지 말라는 prompt를 따르는 수정: ACL 블록을 남기고 private로 바꾼다.
            content = fixed["storage.tf"] + (
                '\nresource "aws_s3_bucket_acl" "media" {\n'
                "  depends_on = [aws_s3_bucket_ownership_controls.media]\n"
                "  bucket     = aws_s3_bucket.media.id\n"
                '  acl        = "private"\n'
                "}\n"
            )
        elif rule_id == "ISMSP-ALB_HTTPS_ONLY":
            # 리스너 블록을 남기고 HTTPS로 바꾼다.
            content = current["loadbalancer.tf"].replace(
                '  port              = 80\n  protocol          = "HTTP"\n',
                '  port              = 80\n  protocol          = "HTTPS"\n'
                '  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"\n'
                "  certificate_arn   = aws_lb_listener.https.certificate_arn\n",
            )
        else:
            content = fixed[evidence_file]
        text = json.dumps({"changes": {evidence_file: content}})
        return {
            "output": {"message": {"content": [{"text": text}]}},
            "usage": {
                "inputTokens": len(kwargs["messages"][0]["content"][0]["text"]) // 4,  # type: ignore[index]
                "outputTokens": len(text) // 4,
            },
        }


def load_profile(path: Path) -> ModelProfile:
    data = json.loads(path.read_text(encoding="utf-8"))
    profile = ModelProfile(
        model_profile_id=data["model_profile_id"],
        role=ModelProfileRole(data["role"]),
        region=data["region"],
        model_id=data["model_id"],
        prompt_version=data["prompt_version"],
        rubric_version=data["rubric_version"],
        golden_dataset_version=data["golden_dataset_version"],
    )
    if profile.role is not ModelProfileRole.REMEDIATION:
        raise SystemExit("profile is not a REMEDIATION profile")
    return profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--model", action="append", default=None)
    parser.add_argument(
        "--compat",
        action="append",
        default=[],
        help="model id called without temperature, reasoning blocks dropped",
    )
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--profile", type=Path, default=PROFILE_PATH)
    parser.add_argument("--baseline", type=Path, default=BASELINE_PATH)
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--validate", action="store_true", help="run terraform validate")
    parser.add_argument("--workdir", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)

    base_profile = load_profile(args.profile)
    registry = load_rule_registry(args.baseline)
    rules = {rule.rule_id: rule for rule in registry.rules}
    cases = builtin_cases(rules)
    if args.only:
        cases = tuple(case for case in cases if case.case_id in set(args.only))
    validator = None
    if args.validate:
        workdir = args.workdir or Path(tempfile.mkdtemp(prefix="remediation-validate-"))
        validator = TerraformValidator(workdir)

    if args.dry_run:
        shared: object = DryRunClient()
    else:
        import boto3
        from botocore.config import Config

        shared = boto3.client(
            "bedrock-runtime",
            region_name=base_profile.region,
            config=Config(retries={"max_attempts": 10, "mode": "adaptive"}, read_timeout=300),
        )

    models: list[dict[str, object]] = []
    raw: dict[str, list[dict[str, object]]] = {}
    for model_id in args.model or [base_profile.model_id]:
        profile = dataclasses.replace(
            base_profile,
            model_id=model_id,
            model_profile_id=f"remediation-candidate-{_slug(model_id)}",
        )
        print(f"[{model_id}] {len(cases)} cases x {args.repetitions}", file=sys.stderr)
        try:
            results = measure_model(
                cases,
                profile=profile,
                rules=rules,
                client_factory=lambda: shared,
                repetitions=args.repetitions,
                compat=model_id in args.compat,
                validator=validator,
            )
        except ModelUnavailableError as error:
            models.append({"model_id": model_id, "unavailable": str(error)})
            continue
        entry = summarize_model(model_id, results)
        entry["compat"] = model_id in args.compat
        entry["error_samples"] = error_samples(results)
        models.append(entry)
        raw[model_id] = [dataclasses.asdict(result) for result in results]

    summary = {
        "prompt_version": base_profile.prompt_version,
        "inference_config": {"temperature": 0, "maxTokens": 4096},
        "repetitions": args.repetitions,
        "validate": args.validate,
        "dry_run": args.dry_run,
        "case_count": len(cases),
        "models": models,
        "results": raw,
    }
    if args.output is not None:
        args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8")
    markdown = render_markdown(summary)
    if args.markdown is not None:
        args.markdown.write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
