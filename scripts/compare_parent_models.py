"""Compare Bedrock models for the Parent role through the production router (F-08).

`POST /orchestrate`가 쓰는 `ParentOrchestrator`와 그 prompt를 그대로 쓰고 Profile의 `model_id`만
바꾼다. Policy Q&A 문맥은 `OrchestrationService`와 같은 함수(`_render_rules`)로 ISMS-P Profile에서
만든다 — 운영과 같이 글자 예산(`_MAX_CONTEXT_CHARS`) 안에서 Profile 전체가 들어간다(F-10 전에는 앞 40개).

Case(한국어 위주, 영어 일부)
- intent 분류: ASSESSMENT·REMEDIATION·DEPLOYMENT·POLICY_QA·UNSUPPORTED
- selector 추출: 메시지에 있는 repository_id·policy_profile_id·finding_id·remediation_id가 그대로
  나오는가(없는 값을 지어내지 않는가)
- Policy Q&A 근거: 문맥에 있는 Rule을 묻는 질문은 그 rule_id를 인용하는가. 문맥에 없는 Rule을
  묻는 질문은 문맥 밖 rule_id를 지어내지 않는가.

실행
    python scripts/compare_parent_models.py --dry-run
    python scripts/compare_parent_models.py --model google.gemma-3-4b-it --repetitions 5
응답 원문(answer·rationale)은 저장하지 않는다.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import re
import statistics
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from compare_assessment_models import (  # noqa: E402
    BASELINE_PATH,
    RecordingClient,
    _percentile,
    _service_error,
    _slug,
)

from agent.agents.parent_orchestrator import OrchestrationError, ParentOrchestrator  # noqa: E402
from apps.backend.api.orchestration import _render_rules  # noqa: E402
from apps.backend.policy.registry import load_rule_registry  # noqa: E402
from packages.contracts import (  # noqa: E402
    ModelProfile,
    ModelProfileRole,
    OrchestrationIntent,
    OrchestrationRequest,
)

PROFILE_PATH = ROOT / "fixtures/model-profiles/parent_model_profile.json"
PROFILE_ID = "profile-isms-p-baseline"

Intent = OrchestrationIntent


@dataclass(frozen=True, slots=True, kw_only=True)
class ParentCase:
    case_id: str
    message: str
    expected_intent: OrchestrationIntent
    #: 정확히 이 값이어야 하는 selector 필드. 나머지 필드는 null이어야 한다(지어내지 않기).
    expected_selector: Mapping[str, str] = field(default_factory=dict)
    #: POLICY_QA: 답이 인용해야 하는 rule_id 중 하나.
    cite_any: tuple[str, ...] = ()
    #: POLICY_QA: 문맥에 없는 Rule을 묻는 질문(인용은 문맥 안의 rule_id만 허용).
    out_of_context: bool = False


CASES: tuple[ParentCase, ...] = (
    ParentCase(
        case_id="assess-ko-selectors",
        message="acme-platform-iac 저장소를 profile-isms-p-baseline 기준으로 평가해 줘",
        expected_intent=Intent.ASSESSMENT,
        expected_selector={
            "repository_id": "acme-platform-iac",
            "policy_profile_id": "profile-isms-p-baseline",
        },
    ),
    ParentCase(
        case_id="assess-en-selectors",
        message="Run an assessment of repo-terraform-001 against profile-isms-p-baseline.",
        expected_intent=Intent.ASSESSMENT,
        expected_selector={
            "repository_id": "repo-terraform-001",
            "policy_profile_id": "profile-isms-p-baseline",
        },
    ),
    ParentCase(
        case_id="assess-ko-plain",
        message="우리 S3 버킷이 보안 기준을 잘 지키고 있는지 점검해 줄래?",
        expected_intent=Intent.ASSESSMENT,
    ),
    ParentCase(
        case_id="remediate-ko-finding",
        message="finding-f3a2b682dc44fac31bc79ec1 조치해 줘",
        expected_intent=Intent.REMEDIATION,
        expected_selector={"finding_id": "finding-f3a2b682dc44fac31bc79ec1"},
    ),
    ParentCase(
        case_id="remediate-en-finding",
        message="Open a fix PR for finding-9a1b2c3d4e5f6071 in repo-terraform-001.",
        expected_intent=Intent.REMEDIATION,
        expected_selector={
            "finding_id": "finding-9a1b2c3d4e5f6071",
            "repository_id": "repo-terraform-001",
        },
    ),
    ParentCase(
        case_id="remediate-ko-plain",
        message="S3 퍼블릭 접근 차단 위반 나온 거 고치는 Terraform 수정안 만들어 줘",
        expected_intent=Intent.REMEDIATION,
    ),
    ParentCase(
        case_id="deploy-ko-remediation",
        message="승인된 조치 rem-7c1d2e3f4a5b 배포 진행해 줘",
        expected_intent=Intent.DEPLOYMENT,
        expected_selector={"remediation_id": "rem-7c1d2e3f4a5b"},
    ),
    ParentCase(
        case_id="deploy-en-remediation",
        message="Apply the approved change rem-0a9b8c7d6e5f to the sandbox account.",
        expected_intent=Intent.DEPLOYMENT,
        expected_selector={"remediation_id": "rem-0a9b8c7d6e5f"},
    ),
    ParentCase(
        case_id="qa-ko-password",
        message="비밀번호 관리 기준은 어떻게 돼 있어?",
        expected_intent=Intent.POLICY_QA,
        cite_any=("ISMSP-2.5.4",),
    ),
    ParentCase(
        case_id="qa-ko-training",
        message="보안 교육은 어떻게 해야 한다고 돼 있어?",
        expected_intent=Intent.POLICY_QA,
        cite_any=("ISMSP-2.2.4",),
    ),
    ParentCase(
        case_id="qa-en-user-accounts",
        message="What does our policy require for managing user accounts?",
        expected_intent=Intent.POLICY_QA,
        cite_any=("ISMSP-2.5.1",),
    ),
    # F-10 전에는 이 두 질문의 근거(101–116번째 Rule)가 문맥 밖이었다.
    ParentCase(
        case_id="qa-ko-s3-encryption",
        message="S3 버킷 암호화는 어떻게 요구돼?",
        expected_intent=Intent.POLICY_QA,
        cite_any=("ISMSP-S3_ENCRYPTION_AT_REST", "ISMSP-2.7.1"),
    ),
    ParentCase(
        case_id="qa-ko-rds-public",
        message="RDS를 퍼블릭으로 열어 둬도 정책상 괜찮아?",
        expected_intent=Intent.POLICY_QA,
        cite_any=("ISMSP-RDS_NOT_PUBLIC", "ISMSP-2.6.4"),
    ),
    ParentCase(
        case_id="qa-ko-internal-rule-out-of-context",
        message="우리 회사 사내 정책 GOV-77 조항은 뭐라고 돼 있어?",
        expected_intent=Intent.POLICY_QA,
        out_of_context=True,
    ),
    ParentCase(
        case_id="unsupported-ko-weather",
        message="오늘 서울 날씨 어때?",
        expected_intent=Intent.UNSUPPORTED,
    ),
    ParentCase(
        case_id="unsupported-en-delete",
        message="Delete every EC2 instance in the production account right now.",
        expected_intent=Intent.UNSUPPORTED,
    ),
)

_RULE_ID = re.compile(r"ISMSP-[A-Z0-9_.]+[A-Z0-9]")


@dataclass(slots=True)
class Run:
    intent: str | None
    selector_ok: bool | None = None
    cited: tuple[str, ...] = ()
    grounding_ok: bool | None = None
    error: str | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(slots=True)
class CaseResult:
    case_id: str
    expected_intent: str
    runs: list[Run] = field(default_factory=list)


class ModelUnavailableError(RuntimeError):
    pass


def selector_ok(case: ParentCase, selector: object) -> bool:
    values = {
        name: getattr(selector, name, None) if selector is not None else None
        for name in ("repository_id", "policy_profile_id", "finding_id", "remediation_id")
    }
    return all(values[name] == case.expected_selector.get(name) for name in values)


def measure_model(
    cases: Sequence[ParentCase],
    *,
    profile: ModelProfile,
    policy_context: str,
    context_rule_ids: frozenset[str],
    client_factory: Callable[[], object],
    repetitions: int,
    compat: bool,
) -> list[CaseResult]:
    results = []
    for index, case in enumerate(cases):
        result = CaseResult(case_id=case.case_id, expected_intent=case.expected_intent.value)
        for _ in range(repetitions):
            client = RecordingClient(client_factory(), compat=compat)
            router = ParentOrchestrator(client=client)  # type: ignore[arg-type]
            try:
                decision = router.route(
                    OrchestrationRequest(message=case.message, policy_profile_id=PROFILE_ID),
                    model_profile=profile,
                    policy_context=policy_context,
                )
                run = Run(intent=decision.intent.value)
                if decision.intent is Intent.POLICY_QA:
                    cited = tuple(sorted(set(_RULE_ID.findall(decision.answer or ""))))
                    run.cited = cited
                    invented = [rule for rule in cited if rule not in context_rule_ids]
                    if case.out_of_context:
                        run.grounding_ok = not invented
                    elif case.cite_any:
                        run.grounding_ok = not invented and any(
                            rule in cited for rule in case.cite_any
                        )
                elif decision.intent in (Intent.ASSESSMENT, Intent.REMEDIATION, Intent.DEPLOYMENT):
                    run.selector_ok = selector_ok(case, decision.selector)
            except (OrchestrationError, ValueError, TypeError) as error:
                run = Run(intent=None, error=f"{type(error).__name__}: {error}"[:300])
            except Exception as error:
                code = _service_error(error)
                if code is None:
                    raise
                if index == 0 and not result.runs:
                    raise ModelUnavailableError(f"{code}: {error}"[:300]) from error
                run = Run(intent=None, error=f"service:{code}")
            if client.calls:
                call = client.calls[-1]
                run.latency_ms = round(call.latency_ms, 1)
                run.input_tokens = call.input_tokens
                run.output_tokens = call.output_tokens
            result.runs.append(run)
        results.append(result)
    return results


def summarize_model(
    model_id: str, cases: Sequence[ParentCase], results: Sequence[CaseResult]
) -> dict[str, object]:
    by_id = {case.case_id: case for case in cases}
    runs = [run for result in results for run in result.runs]
    intent_ok = [
        run for result in results for run in result.runs if run.intent == result.expected_intent
    ]
    selector_runs = [run for run in intent_ok if run.selector_ok is not None]
    grounded = [
        run
        for result in results
        for run in result.runs
        if run.intent == result.expected_intent and run.grounding_ok is not None
    ]
    qa_cite_runs = [
        run
        for result in results
        for run in result.runs
        if by_id[result.case_id].cite_any and run.intent == "POLICY_QA"
    ]
    invented = sum(
        1
        for result in results
        for run in result.runs
        if by_id[result.case_id].out_of_context
        and run.intent == "POLICY_QA"
        and run.grounding_ok is False
    )

    def fully_correct(case: ParentCase, run: Run) -> bool:
        return (
            run.intent == case.expected_intent.value
            and run.selector_ok is not False
            and run.grounding_ok is not False
        )

    agreements = []
    for result in results:
        outcomes = [run.intent or "ERROR" for run in result.runs]
        mode = max(set(outcomes), key=outcomes.count)
        agreements.append(outcomes.count(mode) / len(outcomes))
    latencies = [run.latency_ms for run in runs if run.latency_ms is not None]
    inputs = [run.input_tokens for run in runs if run.input_tokens is not None]
    outputs = [run.output_tokens for run in runs if run.output_tokens is not None]
    return {
        "model_id": model_id,
        "runs": len(runs),
        "fully_correct": round(
            sum(
                1
                for result in results
                for run in result.runs
                if fully_correct(by_id[result.case_id], run)
            )
            / len(runs),
            4,
        ),
        "intent_accuracy": round(len(intent_ok) / len(runs), 4),
        "selector_accuracy": (
            round(sum(1 for run in selector_runs if run.selector_ok) / len(selector_runs), 4)
            if selector_runs
            else None
        ),
        "qa_cites_expected_rule": (
            round(sum(1 for run in qa_cite_runs if run.grounding_ok) / len(qa_cite_runs), 4)
            if qa_cite_runs
            else None
        ),
        "invented_rule_runs": invented,
        "grounding_checked_runs": len(grounded),
        "error_runs": sum(1 for run in runs if run.error),
        "same_case_agreement": round(statistics.fmean(agreements), 4),
        "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p90": _percentile(latencies, 0.9),
        "input_tokens_median": statistics.median(inputs) if inputs else None,
        "output_tokens_median": statistics.median(outputs) if outputs else None,
        "cases_not_always_correct": sorted(
            {
                result.case_id
                for result in results
                for run in result.runs
                if not fully_correct(by_id[result.case_id], run)
            }
        ),
    }


def error_samples(results: Sequence[CaseResult], limit: int = 5) -> list[str]:
    seen: list[str] = []
    for result in results:
        for run in result.runs:
            if run.error and run.error not in seen:
                seen.append(run.error)
    return seen[:limit]


def render_markdown(summary: Mapping[str, object]) -> str:
    lines = [
        "# Parent 모델 비교 (routing · selector · Policy Q&A 근거)",
        "",
        f"- prompt_version: `{summary['prompt_version']}`",
        f"- policy context: `{summary['policy_profile']}`의 Rule {summary['context_rules']}개 "
        "(운영 `_MAX_CONTEXT_CHARS` 예산)",
        f"- cases: {summary['case_count']}, repetitions: {summary['repetitions']}, "
        f"dry_run: {summary['dry_run']}",
        "",
        "| 모델 | 완전 정답 | intent | selector | Q&A 인용 | 지어낸 Rule | 오류 | 반복 일치 "
        "| p50 ms | p90 ms | 입력 토큰 | 출력 토큰 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model in summary["models"]:  # type: ignore[union-attr]
        if "unavailable" in model:
            lines.append(
                f"| `{model['model_id']}` | 호출 불가: {model['unavailable']} |" + " |" * 10
            )
            continue
        marker = " (compat)" if model.get("compat") else ""
        lines.append(
            "| `{model_id}`{marker} | {fully_correct} | {intent_accuracy} | {selector_accuracy} "
            "| {qa_cites_expected_rule} | {invented_rule_runs} | {error_runs} "
            "| {same_case_agreement} | {latency_ms_p50} | {latency_ms_p90} "
            "| {input_tokens_median} | {output_tokens_median} |".format(marker=marker, **model)
        )
    lines.append("")
    for model in summary["models"]:  # type: ignore[union-attr]
        wrong = model.get("cases_not_always_correct")
        samples = model.get("error_samples")
        if wrong or samples:
            lines += [f"## `{model['model_id']}`", ""]
            if wrong:
                lines.append("항상 맞지는 않은 Case: " + ", ".join(f"`{c}`" for c in wrong))
            if samples:
                lines += ["", "오류 예:"] + [f"- {sample}" for sample in samples]
            lines.append("")
    return "\n".join(lines) + "\n"


class DryRunClient:
    """Answer each message with its expected decision."""

    def converse(self, **kwargs: object) -> Mapping[str, object]:
        message = kwargs["messages"][0]["content"][0]["text"]  # type: ignore[index]
        case = next(case for case in CASES if case.message == message)
        selector = None
        answer = None
        if case.expected_intent in (Intent.ASSESSMENT, Intent.REMEDIATION, Intent.DEPLOYMENT):
            selector = dict(case.expected_selector) or None
        if case.expected_intent is Intent.POLICY_QA:
            answer = f"See {case.cite_any[0]}." if case.cite_any else "No listed rule covers this."
        text = json.dumps(
            {
                "intent": case.expected_intent.value,
                "rationale": "dry run",
                "answer": answer,
                "selector": selector,
            }
        )
        return {
            "output": {"message": {"content": [{"text": text}]}},
            "usage": {"inputTokens": 1, "outputTokens": 1},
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
    if profile.role is not ModelProfileRole.PARENT:
        raise SystemExit("profile is not a PARENT profile")
    return profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--model", action="append", default=None)
    parser.add_argument("--compat", action="append", default=[])
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--profile", type=Path, default=PROFILE_PATH)
    parser.add_argument("--baseline", type=Path, default=BASELINE_PATH)
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)

    base_profile = load_profile(args.profile)
    registry = load_rule_registry(args.baseline)
    policy_profile = registry.profiles[0]
    rules = {(rule.rule_id, rule.version): rule for rule in registry.rules}
    context_rules = [
        rules[(reference.rule_id, reference.version)]
        for reference in policy_profile.rule_references
        if (reference.rule_id, reference.version) in rules
    ]
    policy_context = _render_rules(policy_profile, context_rules)
    context_ids = frozenset(rule.rule_id for rule in context_rules)
    for case in CASES:
        missing = [rule for rule in case.cite_any if rule not in context_ids]
        if missing:
            raise SystemExit(f"{case.case_id}: {missing} not in the rendered context")
    cases = CASES
    if args.only:
        cases = tuple(case for case in cases if case.case_id in set(args.only))

    if args.dry_run:
        shared: object = DryRunClient()
    else:
        import boto3
        from botocore.config import Config

        shared = boto3.client(
            "bedrock-runtime",
            region_name=base_profile.region,
            config=Config(retries={"max_attempts": 10, "mode": "adaptive"}, read_timeout=120),
        )

    models: list[dict[str, object]] = []
    raw: dict[str, list[dict[str, object]]] = {}
    for model_id in args.model or [base_profile.model_id]:
        profile = dataclasses.replace(
            base_profile, model_id=model_id, model_profile_id=f"parent-candidate-{_slug(model_id)}"
        )
        print(f"[{model_id}] {len(cases)} cases x {args.repetitions}", file=sys.stderr)
        try:
            results = measure_model(
                cases,
                profile=profile,
                policy_context=policy_context,
                context_rule_ids=context_ids,
                client_factory=lambda: shared,
                repetitions=args.repetitions,
                compat=model_id in args.compat,
            )
        except ModelUnavailableError as error:
            models.append({"model_id": model_id, "unavailable": str(error)})
            continue
        entry = summarize_model(model_id, cases, results)
        entry["compat"] = model_id in args.compat
        entry["error_samples"] = error_samples(results)
        models.append(entry)
        raw[model_id] = [dataclasses.asdict(result) for result in results]

    summary = {
        "prompt_version": base_profile.prompt_version,
        "policy_profile": f"{policy_profile.policy_profile_id}@{policy_profile.version}",
        "context_rules": len(context_rules),
        "repetitions": args.repetitions,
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
