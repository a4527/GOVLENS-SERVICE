"""Measure the EC2, RDS and ALB Golden cases through the Initial assessment path."""

import argparse
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from measure_score_consistency import (
    ALB_ARN,
    ALB_TF,
    DB_ID,
    EC2_TF,
    INSTANCE_ID,
    RDS_TF,
    ROOT,
    ConsistencyCase,
    _actual_evidence,
    _alb_actual,
    _ec2_actual,
    _iac_document,
    _iac_evidence,
    _rds_actual,
    _rds_open_security_group,
    context_for,
    evaluator_for,
    load_profile,
)

from agent.runtime.github_tool import IaCDocument
from apps.backend.assessment.drift import derive_drift_results
from apps.backend.assessment.initial_iac import InitialIaCEvaluator, InitialTerraformFacts
from apps.backend.assessment.quality import GoldenDatasetRunner
from apps.backend.assessment.runner import AssessmentRunner
from apps.backend.policy.registry import load_rule_registry
from packages.contracts import (
    AssessmentPhase,
    EvaluationPerspective,
    EvaluationResult,
    EvaluationStatus,
    GoldenDatasetCase,
    ModelProfile,
    ScoringMode,
    score_for_status,
)

PASS = EvaluationStatus.PASS
FAIL = EvaluationStatus.FAIL
REVIEW = EvaluationStatus.MANUAL_REVIEW

EC2 = EC2_TF % {"public": "false"}
RDS = RDS_TF % {"public": "false", "encrypted": "true"}
ALB = ALB_TF % {
    "port": 443,
    "protocol": "HTTPS",
    "tls": '\n  ssl_policy = "ELBSecurityPolicy-TLS13-1-2-2021-06"\n  certificate_arn = var.certificate_arn',
}

EC2_STORAGE = (
    EC2.rstrip().removesuffix("}") + "  root_block_device {\n    encrypted = true\n  }\n}\n"
)
RDS_LOGS = (
    RDS.rstrip().removesuffix("}") + '  enabled_cloudwatch_logs_exports = ["audit", "error"]\n}\n'
)
ALB_LOGS = ALB.replace(
    "  internal           = false",
    '  internal           = false\n  access_logs {\n    enabled = true\n    bucket = "acme-access-logs"\n  }',
)
EC2_GROUP = (
    (EC2_TF % {"public": "true"}).rstrip().removesuffix("}")
    + """  vpc_security_group_ids = [aws_security_group.app.id]
}
resource "aws_security_group" "app" {
  ingress {
    protocol = "tcp"
    description = "Unrestricted administrative SSH"
    from_port = 22
    to_port = 22
    cidr_blocks = ["0.0.0.0/0"]
  }
}
"""
)
RDS_GROUP = (
    RDS.rstrip().removesuffix("}")
    + """  vpc_security_group_ids = [aws_security_group.db.id]
}
resource "aws_security_group" "db" {
  ingress {
    protocol = "tcp"
    from_port = 3306
    to_port = 3306
    cidr_blocks = ["10.0.0.0/16"]
  }
}
"""
)


@dataclass(frozen=True)
class Fixture:
    rule_id: str
    resource_id: str
    hcl: str
    actual: Mapping[str, object]
    iac_status: EvaluationStatus = PASS
    actual_status: EvaluationStatus = PASS
    drift_status: EvaluationStatus = PASS
    terraform_address: str | None = None


def fixtures() -> tuple[Fixture, ...]:
    ec2 = _ec2_actual(public=False)
    open_ec2 = _ec2_actual(public=True)
    open_ec2["attributes"]["security_groups"] = [
        {
            "GroupId": "sg-app",
            "IpPermissions": [
                {
                    "IpProtocol": "tcp",
                    "FromPort": 22,
                    "ToPort": 22,
                    "IpRanges": [{"CidrIp": "0.0.0.0/0"}],
                }
            ],
        }
    ]
    unencrypted_rds = _rds_actual(public=False, encrypted=False)
    alb = _alb_actual(https=True)
    return (
        Fixture("EC2-EBS-ENCRYPT-001", INSTANCE_ID, EC2_STORAGE, ec2),
        Fixture("EC2-PUBLIC-IP-001", INSTANCE_ID, EC2, _ec2_actual(public=True), PASS, FAIL, FAIL),
        Fixture(
            "EC2-SG-INGRESS-001",
            INSTANCE_ID,
            EC2_GROUP,
            open_ec2,
            FAIL,
            FAIL,
            PASS,
        ),
        Fixture("RDS-PUBLIC-001", DB_ID, RDS, unencrypted_rds),
        Fixture(
            "RDS-ACCESS-001",
            DB_ID,
            RDS_GROUP.replace("10.0.0.0/16", "0.0.0.0/0"),
            _rds_open_security_group(),
            FAIL,
            FAIL,
            PASS,
        ),
        Fixture("RDS-ENCRYPT-001", DB_ID, RDS, unencrypted_rds, PASS, FAIL, FAIL),
        Fixture("RDS-LOGGING-001", DB_ID, RDS_LOGS, unencrypted_rds, PASS, FAIL, FAIL),
        Fixture("ALB-HTTPS-001", ALB_ARN, ALB, _alb_actual(https=False), PASS, FAIL, REVIEW),
        Fixture(
            "ALB-LOGGING-001",
            ALB_ARN,
            ALB_LOGS,
            alb,
            PASS,
            FAIL,
            FAIL,
            terraform_address="aws_lb.web",
        ),
    )


class ObservedRuns:
    def __init__(self, results: list[EvaluationResult]) -> None:
        self._results = iter(results)

    def evaluate_case(self, case: GoldenDatasetCase) -> EvaluationResult:
        return next(self._results)


def run(profile: ModelProfile, client: object, repetitions: int) -> list[dict[str, object]]:
    registry = load_rule_registry(ROOT / "fixtures/rules")
    rules = {rule.rule_id: rule for rule in registry.rules}
    reports = []
    for sample in fixtures():
        rule = rules[sample.rule_id]
        files = {"main.tf": sample.hcl}
        perspectives = (
            (
                EvaluationPerspective.IAC,
                _iac_document(files),
                _iac_evidence(files),
                sample.iac_status,
            ),
            (
                EvaluationPerspective.AWS_ACTUAL,
                sample.actual,
                _actual_evidence(rule.resource_types[0], sample.resource_id),
                sample.actual_status,
            ),
        )
        cases = []
        outcomes: list[list[EvaluationResult]] = []
        for perspective, document, evidence, status in perspectives:
            golden = _golden(profile, sample.rule_id, perspective, evidence, status)
            case = ConsistencyCase(
                case_id=golden.case_id,
                kind="golden",
                rule=rule,
                perspective=perspective,
                resource_id=sample.resource_id,
                resource_document=document,
                evidence_references=evidence,
                expected_status=status,
            )
            adapter = evaluator_for(case, client)
            if perspective is EvaluationPerspective.IAC:
                snapshot = IaCDocument(
                    customer_id=document["customer_id"],
                    repository_id=document["repository_id"],
                    commit_sha=document["commit_sha"],
                    files=tuple(files.items()),
                )
                adapter = InitialIaCEvaluator(
                    adapter,
                    InitialTerraformFacts.from_document(snapshot),
                    terraform_address=sample.terraform_address,
                )
            evaluator = AssessmentRunner(adapter)
            context = context_for(case)
            cases.append(golden)
            outcomes.append(
                [
                    evaluator.evaluate_resource(
                        resource_id=case.resource_id, context=context, model_profile=profile
                    )[0]
                    for _ in range(repetitions)
                ]
            )

        drift = _golden(
            profile,
            sample.rule_id,
            EvaluationPerspective.DRIFT,
            (*cases[0].expected_evidence_references, *cases[1].expected_evidence_references),
            sample.drift_status,
        )
        cases.append(drift)
        outcomes.append(
            [
                derive_drift_results(iac_results=(iac,), actual_results=(actual,))[0]
                for iac, actual in zip(*outcomes, strict=True)
            ]
        )
        for case, results in zip(cases, outcomes, strict=True):
            # A file locator and a validated block/line within that same file cite the
            # same synthetic input. Measure resource evidence separately from optional
            # policy-source citations, which do not establish the observed resource state.
            normalized = [
                replace(result, evidence_references=_resource_evidence(result))
                for result in results
            ]
            report = GoldenDatasetRunner(ObservedRuns(normalized)).evaluate(
                case, repetitions=repetitions
            )
            reports.append(
                {
                    **asdict(report),
                    "expected_status": case.expected_status.value,
                    "statuses": [result.status.value for result in results],
                    "decided_by": sorted({result.decided_by.value for result in results}),
                    "passes": report.passes_quality_gate,
                }
            )
    return reports


def _resource_evidence(result: EvaluationResult) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            (reference.split("#", 1)[0] if reference.startswith("terraform:") else reference)
            for reference in result.evidence_references
            if reference.startswith(("terraform:", "aws:"))
        )
    )


def _golden(
    profile: ModelProfile,
    rule_id: str,
    perspective: EvaluationPerspective,
    evidence: tuple[str, ...],
    status: EvaluationStatus,
) -> GoldenDatasetCase:
    case_id = f"golden-initial-{rule_id.lower()}-{perspective.value.lower()}"
    return GoldenDatasetCase(
        case_id=case_id,
        perspective=perspective,
        phase=AssessmentPhase.INITIAL,
        rubric_version=profile.rubric_version,
        scoring_mode=ScoringMode.CONTINUOUS,
        resource_snapshot_artifact_id=f"synthetic-{case_id}",
        expected_status=status,
        expected_score_min=score_for_status(status),
        expected_score_max=score_for_status(status),
        expected_evidence_references=evidence,
    )


def main() -> int:
    import boto3
    from botocore.config import Config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repetitions < 2:
        parser.error("--repetitions must be at least 2")
    profile = load_profile(ROOT / "fixtures/model-profiles/assessment_model_profile.json")
    client = boto3.client(
        "bedrock-runtime",
        region_name=profile.region,
        config=Config(retries={"mode": "adaptive", "total_max_attempts": 5}),
    )
    reports = run(profile, client, args.repetitions)
    passed = sum(bool(report["passes"]) for report in reports)
    args.output.write_text(
        json.dumps(
            {
                "model_profile_id": profile.model_profile_id,
                "prompt_version": profile.prompt_version,
                "rubric_version": profile.rubric_version,
                "repetitions": args.repetitions,
                "cases": reports,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"{passed}/{len(reports)} Golden cases passed")
    return 0 if passed == len(reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
