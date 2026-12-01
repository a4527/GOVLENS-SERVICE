"""Compare Bedrock models for Policy Authoring through the production extractor (F-08).

운영 정책 추출(`BedrockPolicyCandidateExtractor`)을 그대로 쓴다: 같은 prompt, 같은 chunk 크기
(`UNITS_PER_CHUNK`, `CHUNK_OVERLAP_UNITS`), 같은 완결성 게이트, chunk당 같은 재시도 횟수. 문서는
로컬 `policies-local/`의 정책 원문을 운영 파서(`parse_xlsx`/`parse_docx`)로 정규화한 것이다.

원문은 저장소 밖에 있고 이 스크립트는 원문·응답·추출된 요구사항 문장을 출력하지 않는다. 남는 것은
chunk별 성공 여부, 시도 횟수, 후보 수와 분류 분포, 지연, 토큰뿐이다.

문서는 chunk가 **하나라도** 실패하면 실패한다. 그래서 chunk 성공률 p에서 n개 chunk 문서의 성공
확률 p^n을 함께 보고한다(측정한 표본으로 추정한 값이다).

실행
    python scripts/compare_authoring_models.py --source policies-local/isms-p-2023-10-31.xlsx \\
        --model amazon.nova-lite-v1:0 --sample 12 --repetitions 2
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import sys
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from compare_assessment_models import (  # noqa: E402
    RecordingClient,
    _percentile,
    _service_error,
    _slug,
)

from apps.backend.policy.authoring.artifact_reader import ExtractionUnit  # noqa: E402
from apps.backend.policy.authoring.bedrock_extractor import (  # noqa: E402
    CHUNK_OVERLAP_UNITS,
    PROMPT_VERSION,
    UNITS_PER_CHUNK,
    BedrockExtractionError,
    BedrockPolicyCandidateExtractor,
    _chunks,
)
from apps.backend.policy.control_catalog import MVP_CONTROL_CATALOG  # noqa: E402
from apps.backend.policy.ingestion.parsers.ooxml import parse_docx, parse_xlsx  # noqa: E402
from packages.contracts import DocumentUnitKind, ModelProfile, ModelProfileRole  # noqa: E402

DEFAULT_SOURCE = ROOT / "policies-local/isms-p-2023-10-31.xlsx"


def load_units(path: Path) -> tuple[ExtractionUnit, ...]:
    payload = path.read_bytes()
    parsed = parse_xlsx(payload) if path.suffix == ".xlsx" else parse_docx(payload)
    document = json.loads(parsed.normalized_payload.decode("utf-8"))
    return tuple(
        ExtractionUnit(
            locator=unit["locator"],
            kind=DocumentUnitKind(unit["kind"]),
            origin=unit["origin"],
            text=unit["text"],
            text_sha256=unit["text_sha256"],
        )
        for unit in document["units"]
    )


def sample_chunks(
    chunks: Sequence[tuple[ExtractionUnit, ...]], size: int
) -> list[tuple[int, tuple[ExtractionUnit, ...]]]:
    """Evenly spaced chunks so the sample covers the whole document, deterministically."""
    if size >= len(chunks):
        return list(enumerate(chunks))
    step = len(chunks) / size
    return [(int(i * step), chunks[int(i * step)]) for i in range(size)]


@dataclass(slots=True)
class Run:
    ok: bool
    attempts: int = 0
    requirements: int = 0
    classifications: dict[str, int] = field(default_factory=dict)
    mapped_controls: int = 0
    error: str | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(slots=True)
class ChunkResult:
    chunk_index: int
    units: int
    runs: list[Run] = field(default_factory=list)


class ModelUnavailableError(RuntimeError):
    pass


def measure_model(
    chunks: Sequence[tuple[int, tuple[ExtractionUnit, ...]]],
    *,
    profile: ModelProfile,
    client_factory: Callable[[], object],
    repetitions: int,
    compat: bool,
) -> list[ChunkResult]:
    results = []
    for position, (index, chunk) in enumerate(chunks):
        result = ChunkResult(chunk_index=index, units=len(chunk))
        for _ in range(repetitions):
            client = RecordingClient(client_factory(), compat=compat)
            extractor = BedrockPolicyCandidateExtractor(
                client=client,  # type: ignore[arg-type]
                model_profile=profile,
            )
            try:
                # 운영과 같은 chunk 경로(재시도·완결성 게이트 포함)를 직접 부른다.
                requirements = extractor._extract_chunk(chunk, MVP_CONTROL_CATALOG)
                run = Run(
                    ok=True,
                    requirements=len(requirements),
                    classifications=dict(
                        Counter(item.classification.value for item in requirements)
                    ),
                    mapped_controls=sum(1 for item in requirements if item.mapped_control_key),
                )
            except (BedrockExtractionError, ValueError, TypeError) as error:
                # 메시지에 정책 text가 섞일 수 있는 예외는 종류만 남긴다.
                run = Run(ok=False, error=type(error).__name__ + ": " + _safe(error))
            except Exception as error:
                code = _service_error(error)
                if code is None:
                    raise
                if position == 0 and not result.runs:
                    raise ModelUnavailableError(f"{code}: {error}"[:300]) from error
                run = Run(ok=False, error=f"service:{code}")
            run.attempts = len(client.calls)
            if client.calls:
                run.latency_ms = round(sum(call.latency_ms for call in client.calls), 1)
                inputs = [c.input_tokens for c in client.calls if c.input_tokens is not None]
                outputs = [c.output_tokens for c in client.calls if c.output_tokens is not None]
                run.input_tokens = sum(inputs) if inputs else None
                run.output_tokens = sum(outputs) if outputs else None
            result.runs.append(run)
        results.append(result)
    return results


def _safe(error: Exception) -> str:
    """Keep the gate's reason, drop anything that could quote policy text."""
    message = str(error)
    return message.split(":", 1)[0][:120] if len(message) > 120 else message


def summarize_model(
    model_id: str, results: Sequence[ChunkResult], total_chunks: int
) -> dict[str, object]:
    runs = [run for result in results for run in result.runs]
    ok = [run for run in runs if run.ok]
    rate = len(ok) / len(runs) if runs else 0.0
    classifications: Counter[str] = Counter()
    for run in ok:
        classifications.update(run.classifications)
    latencies = [run.latency_ms for run in runs if run.latency_ms is not None]
    inputs = [run.input_tokens for run in runs if run.input_tokens is not None]
    outputs = [run.output_tokens for run in runs if run.output_tokens is not None]
    return {
        "model_id": model_id,
        "runs": len(runs),
        "chunk_success_rate": round(rate, 4),
        "document_success_estimate": round(rate**total_chunks, 4),
        "first_attempt_success": sum(1 for run in ok if run.attempts == 1),
        "requirements_per_chunk_median": (
            statistics.median(run.requirements for run in ok) if ok else None
        ),
        "classification_totals": dict(classifications),
        "mapped_control_total": sum(run.mapped_controls for run in ok),
        "chunk_agreement_on_count": _count_agreement(results),
        "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p90": _percentile(latencies, 0.9),
        "input_tokens_median": statistics.median(inputs) if inputs else None,
        "output_tokens_median": statistics.median(outputs) if outputs else None,
        "error_kinds": dict(Counter(run.error for run in runs if run.error)),
    }


def _count_agreement(results: Sequence[ChunkResult]) -> float | None:
    """Share of chunks whose successful runs all proposed the same number of candidates."""
    eligible = [
        {run.requirements for run in result.runs if run.ok}
        for result in results
        if sum(1 for run in result.runs if run.ok) > 1
    ]
    if not eligible:
        return None
    return round(sum(1 for counts in eligible if len(counts) == 1) / len(eligible), 4)


def render_markdown(summary: Mapping[str, object]) -> str:
    lines = [
        "# Policy Authoring 모델 비교 (운영 추출기, chunk 표본)",
        "",
        f"- prompt_version: `{summary['prompt_version']}`",
        f"- 문서: unit {summary['units']}개, chunk {summary['chunks']}개 "
        f"(UNITS_PER_CHUNK={UNITS_PER_CHUNK}, overlap={CHUNK_OVERLAP_UNITS}), "
        f"표본 chunk {summary['sampled_chunks']}개 × {summary['repetitions']}회",
        "- 문서 성공 추정 = chunk 성공률^chunk 수 (chunk 하나라도 실패하면 문서 실패)",
        "",
        "| 모델 | chunk 성공 | 문서 성공 추정 | 첫 시도 성공 | 후보/chunk | 분류 | 매핑 Control "
        "| 후보 수 일치 | p50 ms | p90 ms | 입력 토큰 | 출력 토큰 |",
        "| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model in summary["models"]:  # type: ignore[union-attr]
        if "unavailable" in model:
            lines.append(
                f"| `{model['model_id']}` | 호출 불가: {model['unavailable']} |" + " |" * 10
            )
            continue
        marker = " (compat)" if model.get("compat") else ""
        kinds = ", ".join(f"{k} {v}" for k, v in sorted(model["classification_totals"].items()))
        lines.append(
            "| `{model_id}`{marker} | {chunk_success_rate} | {document_success_estimate} "
            "| {first_attempt_success} | {requirements_per_chunk_median} | {kinds} "
            "| {mapped_control_total} | {chunk_agreement_on_count} | {latency_ms_p50} "
            "| {latency_ms_p90} | {input_tokens_median} | {output_tokens_median} |".format(
                marker=marker, kinds=kinds or "-", **model
            )
        )
    lines.append("")
    for model in summary["models"]:  # type: ignore[union-attr]
        if model.get("error_kinds"):
            lines += [f"## `{model['model_id']}` 실패 종류", ""]
            lines += [f"- {kind}: {count}" for kind, count in model["error_kinds"].items()]
            lines.append("")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--model", action="append", required=True)
    parser.add_argument("--compat", action="append", default=[])
    parser.add_argument("--sample", type=int, default=12, help="chunks to measure")
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)

    units = load_units(args.source)
    chunks = list(_chunks(units, UNITS_PER_CHUNK, CHUNK_OVERLAP_UNITS))
    sampled = sample_chunks(chunks, args.sample)

    import boto3
    from botocore.config import Config

    shared = boto3.client(
        "bedrock-runtime",
        region_name=args.region,
        config=Config(retries={"max_attempts": 10, "mode": "adaptive"}, read_timeout=300),
    )
    models: list[dict[str, object]] = []
    for model_id in args.model:
        profile = ModelProfile(
            model_profile_id=f"policy-authoring-candidate-{_slug(model_id)}",
            role=ModelProfileRole.POLICY_AUTHORING,
            region=args.region,
            model_id=model_id,
            prompt_version=PROMPT_VERSION,
            rubric_version="policy-authoring-v1",
            golden_dataset_version="policy-authoring-v1",
        )
        print(f"[{model_id}] {len(sampled)} chunks x {args.repetitions}", file=sys.stderr)
        try:
            results = measure_model(
                sampled,
                profile=profile,
                client_factory=lambda: shared,
                repetitions=args.repetitions,
                compat=model_id in args.compat,
            )
        except ModelUnavailableError as error:
            models.append({"model_id": model_id, "unavailable": str(error)})
            continue
        entry = summarize_model(model_id, results, len(chunks))
        entry["compat"] = model_id in args.compat
        entry["chunks"] = [dataclasses.asdict(result) for result in results]
        models.append(entry)

    summary = {
        "prompt_version": PROMPT_VERSION,
        "units": len(units),
        "chunks": len(chunks),
        "sampled_chunks": len(sampled),
        "repetitions": args.repetitions,
        "models": models,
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
