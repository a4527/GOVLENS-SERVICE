"""Extract Rule candidates from a local policy original through the production path (V-09).

업로드 후 서버가 하는 일을 S3·DynamoDB·승인 없이 로컬에서 그대로 밟는다.

1. `normalize_upload` — 운영 파서로 정규화한다. `READY`가 아니면 멈춘다.
2. `NormalizedArtifactReader.read` — 정규화 artifact를 메모리 객체 저장소에 두고 운영 reader로
   다시 읽는다. digest·unit 순서 대조가 운영과 같다.
3. `BedrockPolicyCandidateExtractor.extract` — 배포된 Policy Authoring profile로 문서 전체를
   추출한다. chunk 하나라도 실패하면 문서 전체가 실패한다(운영과 같다).

출력은 둘로 나뉜다.

- `--local-output`: 후보 전체(요구사항 문장 포함). 원문에서 나온 문장이므로 `policies-local/`
  아래에만 쓴다(ADR-0004).
- `--summary`/`--markdown`: 저장소에 남길 수 있는 값만 담는다. 후보 수, 분류·Control 분포,
  인용 위치(체크리스트 항목 번호 또는 unit 번호), 지연, 토큰, 그리고 사람이 만든 seed Rule과의
  비교. 원문·응답 문장은 담지 않는다.

실행
    python scripts/extract_policy_candidates.py \\
        --source policies-local/cloud-security-checklist.md \\
        --local-output policies-local/checklist-candidates.json \\
        --summary docs/evaluations/data/checklist-candidates-YYYYMMDD.json \\
        --markdown docs/evaluations/data/checklist-candidates-YYYYMMDD.md
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import io
import json
import re
import statistics
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from compare_assessment_models import RecordingClient, _percentile  # noqa: E402

from apps.backend.policy.authoring.artifact_reader import (  # noqa: E402
    ExtractionUnit,
    NormalizedArtifactReader,
)
from apps.backend.policy.authoring.bedrock_extractor import (  # noqa: E402
    CHUNK_OVERLAP_UNITS,
    UNITS_PER_CHUNK,
    BedrockExtractionError,
    BedrockPolicyCandidateExtractor,
    _chunks,
)
from apps.backend.policy.control_catalog import (  # noqa: E402
    LEGACY_RULE_CONTROL_KEYS,
    MANUAL_CONTROL_KEY,
    MVP_CONTROL_CATALOG,
    NOT_YET_SUPPORTED_CONTROL_KEY,
)
from apps.backend.policy.ingestion.pipeline import (  # noqa: E402
    UploadedPolicyOriginal,
    normalize_upload,
)
from apps.backend.policy.ingestion.storage_keys import normalized_object_key  # noqa: E402
from packages.contracts import (  # noqa: E402
    FORMAT_MEDIA_TYPES,
    ExtractedRequirement,
    IngestionStatus,
    ModelProfile,
    ModelProfileRole,
    PolicySourceFormat,
)

DEFAULT_PROFILE = ROOT / "fixtures/model-profiles/policy_authoring_model_profile.json"
SEED_RULE_FILES = sorted((ROOT / "fixtures/rules").glob("rules.*.json"))
CHECKLIST_SOURCE_ID = "internal-cloud-security-checklist"
LOCAL_ONLY_DIR = ROOT / "policies-local"
LOCAL_CUSTOMER = "local-v09"

SUFFIX_FORMATS = {
    ".md": PolicySourceFormat.MARKDOWN,
    ".markdown": PolicySourceFormat.MARKDOWN,
    ".txt": PolicySourceFormat.PLAIN_TEXT,
    ".csv": PolicySourceFormat.CSV,
    ".xlsx": PolicySourceFormat.XLSX,
    ".docx": PolicySourceFormat.DOCX,
}

#: 체크리스트 항목 줄: `- [ ] **4.2-A.** ...`. 항목 번호는 Part 사이에서 겹칠 수 있다.
_ITEM = re.compile(r"^- \[[ xX]\] \*\*(?P<item>\d+(?:\.\d+)?-[A-Z])\.\*\*")
_PART = re.compile(r"^heading/part-(?P<part>\d+)-")


class _MemoryObjects:
    """`get_object`만 있는 메모리 저장소. 운영 reader가 S3 대신 읽는다."""

    def __init__(self, objects: Mapping[str, bytes]) -> None:
        self._objects = dict(objects)

    def get_object(self, **kwargs: object) -> Mapping[str, object]:
        return {"Body": io.BytesIO(self._objects[str(kwargs["Key"])])}


def load_profile(path: Path) -> ModelProfile:
    values = json.loads(path.read_text(encoding="utf-8"))
    profile = ModelProfile(**{**values, "role": ModelProfileRole(values["role"])})
    if profile.role is not ModelProfileRole.POLICY_AUTHORING:
        raise SystemExit("profile is not a POLICY_AUTHORING profile")
    return profile


def read_units(source: Path, source_id: str) -> tuple[object, tuple[ExtractionUnit, ...]]:
    """Normalize with the production parser and read back with the production reader."""
    payload = source.read_bytes()
    source_format = SUFFIX_FORMATS.get(source.suffix.lower())
    if source_format is None:
        raise SystemExit(f"unsupported source suffix {source.suffix!r}")
    digest = hashlib.sha256(payload).hexdigest()
    original = UploadedPolicyOriginal(
        source_id=source_id,
        source_version=digest[:12],
        artifact_id=f"art-local-{source_id}",
        s3_version_id="local",
        content_sha256=digest,
        filename=source.name,
        declared_media_type=FORMAT_MEDIA_TYPES[source_format],
        byte_size=len(payload),
    )
    outcome = normalize_upload(original, payload)
    document = outcome.document
    if document.status is not IngestionStatus.READY or outcome.normalized_payload is None:
        raise SystemExit(f"normalization did not reach READY: {document.status.value}")
    key = normalized_object_key(
        customer_id=LOCAL_CUSTOMER,
        source_id=document.source_id,
        source_version=document.source_version,
    )
    reader = NormalizedArtifactReader(
        reader=_MemoryObjects({key: outcome.normalized_payload}), bucket="local"
    )
    return document, reader.read(customer_id=LOCAL_CUSTOMER, document=document)


def checklist_item_ids(units: Sequence[ExtractionUnit]) -> dict[str, str]:
    """Map unit locators to `part{N}/{item}` — the locator form the seed Rules cite."""
    mapping: dict[str, str] = {}
    for unit in units:
        part = _PART.match(unit.locator)
        item = _ITEM.match(unit.text)
        if part and item:
            mapping[unit.locator] = f"part{part['part']}/{item['item']}"
    return mapping


def public_locator(locator: str, item_ids: Mapping[str, str], index: Mapping[str, int]) -> str:
    """A citation that carries no heading text: an item number, or the unit's position."""
    return item_ids.get(locator) or f"unit/{index[locator]}"


def seed_rules() -> list[dict[str, object]]:
    seeds = []
    for path in SEED_RULE_FILES:
        for rule in json.loads(path.read_text(encoding="utf-8")):
            if "control_key" in rule:
                # 업로드 경로 이전의 seed(legacy)만 비교한다. 새 형식 Rule은 후보에서 온 것이다.
                continue
            cited = [
                ref["locator"]
                for ref in rule.get("source_references", [])
                if ref.get("source_id") == CHECKLIST_SOURCE_ID
            ]
            seeds.append(
                {
                    "rule_id": rule["rule_id"],
                    "control_key": LEGACY_RULE_CONTROL_KEYS.get(rule["rule_id"]),
                    "checklist_items": cited,
                }
            )
    return seeds


def compare_with_seeds(
    candidates: Sequence[Mapping[str, object]], seeds: Sequence[Mapping[str, object]]
) -> dict[str, object]:
    """Seed Rule별로 같은 항목·같은 Control을 낸 후보가 있는지 본다."""
    rows = []
    for seed in seeds:
        items = set(seed["checklist_items"])  # type: ignore[arg-type]
        citing = [c for c in candidates if items & set(c["checklist_items"])]  # type: ignore[arg-type]
        same_control = [c for c in citing if c["mapped_control_key"] == seed["control_key"]]
        any_item_same_control = [
            c for c in candidates if c["mapped_control_key"] == seed["control_key"]
        ]
        if not items:
            verdict = "NO_CHECKLIST_SOURCE"
        elif same_control:
            verdict = "MATCH"
        elif citing:
            verdict = "SAME_ITEM_OTHER_CONTROL"
        elif any_item_same_control:
            verdict = "SAME_CONTROL_OTHER_ITEM"
        else:
            verdict = "MISSING"
        rows.append(
            {
                **seed,
                "verdict": verdict,
                "candidates_citing_item": [c["candidate_index"] for c in citing],
                "controls_from_item": sorted({str(c["mapped_control_key"]) for c in citing}),
                "candidates_same_control_elsewhere": [
                    c["candidate_index"] for c in any_item_same_control if c not in citing
                ],
            }
        )
    seed_controls = {seed["control_key"] for seed in seeds}
    automatable_keys = {
        c["mapped_control_key"]
        for c in candidates
        if c["mapped_control_key"] not in (None, MANUAL_CONTROL_KEY, NOT_YET_SUPPORTED_CONTROL_KEY)
    }
    return {
        "rows": rows,
        "verdicts": dict(Counter(row["verdict"] for row in rows)),
        "candidate_controls_without_seed": sorted(automatable_keys - seed_controls),  # type: ignore[operator]
        "seed_controls_without_candidate": sorted(
            str(key) for key in seed_controls - automatable_keys
        ),
    }


def describe(
    requirement: ExtractedRequirement,
    position: int,
    item_ids: Mapping[str, str],
    index: Mapping[str, int],
) -> dict[str, object]:
    """저장소에 남겨도 되는 후보 정보. 문장 필드는 넣지 않는다."""
    return {
        "candidate_index": position,
        "classification": requirement.classification.value,
        "mapped_control_key": requirement.mapped_control_key,
        "evaluation_type": (
            requirement.evaluation_type.value if requirement.evaluation_type else None
        ),
        "resource_types": list(requirement.resource_types),
        "checklist_items": [
            item_ids[loc] for loc in requirement.source_locators if loc in item_ids
        ],
        "source_locators": [
            public_locator(loc, item_ids, index) for loc in requirement.source_locators
        ],
    }


def call_metrics(client: RecordingClient, chunk_count: int) -> dict[str, object]:
    latencies = [call.latency_ms for call in client.calls]
    inputs = [call.input_tokens for call in client.calls if call.input_tokens is not None]
    outputs = [call.output_tokens for call in client.calls if call.output_tokens is not None]
    return {
        "chunks": chunk_count,
        "model_calls": len(client.calls),
        "retried_calls": max(0, len(client.calls) - chunk_count),
        "latency_ms_total": round(sum(latencies), 1),
        "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p90": _percentile(latencies, 0.9),
        "input_tokens_total": sum(inputs) if inputs else None,
        "output_tokens_total": sum(outputs) if outputs else None,
        "input_tokens_median": statistics.median(inputs) if inputs else None,
        "output_tokens_median": statistics.median(outputs) if outputs else None,
    }


def render_markdown(summary: Mapping[str, object]) -> str:
    metrics = summary["metrics"]  # type: ignore[index]
    lines = [
        "# 정책 원문 후보 추출 (운영 경로, 로컬)",
        "",
        f"- 원문 sha256: `{summary['source_sha256']}` ({summary['source_bytes']} bytes)",
        f"- 정규화: `{summary['parser']}`, unit {summary['units']}개, "
        f"chunk {metrics['chunks']}개 (UNITS_PER_CHUNK={UNITS_PER_CHUNK}, "
        f"overlap={CHUNK_OVERLAP_UNITS})",
        f"- 모델: `{summary['model_profile_id']}` / prompt `{summary['prompt_version']}`",
        f"- 결과: **{summary['outcome']}**"
        + (f" ({summary['error']})" if summary.get("error") else ""),
        f"- 호출 {metrics['model_calls']}회(재시도 {metrics['retried_calls']}), "
        f"총 지연 {metrics['latency_ms_total']} ms, p50 {metrics['latency_ms_p50']} ms, "
        f"p90 {metrics['latency_ms_p90']} ms, 경과 {summary['wall_seconds']} s",
        f"- 토큰: 입력 {metrics['input_tokens_total']}, 출력 {metrics['output_tokens_total']}",
        "",
    ]
    if summary["outcome"] != "OK":
        return "\n".join(lines) + "\n"
    lines += [
        f"## 후보 {summary['candidate_count']}개",
        "",
        "| 분류 | 개수 |",
        "| --- | ---: |",
    ]
    lines += [f"| {k} | {v} |" for k, v in sorted(summary["classifications"].items())]  # type: ignore[union-attr]
    lines += ["", "| Control | 개수 |", "| --- | ---: |"]
    lines += [f"| `{k}` | {v} |" for k, v in sorted(summary["controls"].items())]  # type: ignore[union-attr]
    comparison = summary["seed_comparison"]  # type: ignore[index]
    lines += [
        "",
        "## 사람이 만든 seed Rule과 비교",
        "",
        "판정: MATCH = 같은 체크리스트 항목에서 같은 Control 후보가 나옴, "
        "SAME_ITEM_OTHER_CONTROL = 같은 항목이지만 다른 Control, "
        "SAME_CONTROL_OTHER_ITEM = 같은 Control이 다른 항목에서만 나옴, MISSING = 둘 다 없음, "
        "NO_CHECKLIST_SOURCE = seed가 체크리스트를 인용하지 않음.",
        "",
        "| Rule | Control | 체크리스트 항목 | 판정 | 그 항목에서 나온 Control |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in comparison["rows"]:
        lines.append(
            f"| `{row['rule_id']}` | `{row['control_key']}` | "
            f"{', '.join(row['checklist_items']) or '-'} | {row['verdict']} | "
            f"{', '.join(f'`{c}`' for c in row['controls_from_item']) or '-'} |"
        )
    lines += [
        "",
        f"- 판정 분포: {comparison['verdicts']}",
        "- seed에 없는 자동 판정 Control 후보: "
        + (", ".join(f"`{k}`" for k in comparison["candidate_controls_without_seed"]) or "없음"),
        "- 후보가 없는 seed Control: "
        + (", ".join(f"`{k}`" for k in comparison["seed_controls_without_candidate"]) or "없음"),
        "",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-id", default=CHECKLIST_SOURCE_ID)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--local-output", type=Path, default=None)
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", help="normalize and chunk only")
    args = parser.parse_args(argv)

    if args.local_output is not None:
        resolved = args.local_output.resolve()
        if LOCAL_ONLY_DIR.resolve() not in resolved.parents:
            raise SystemExit("--local-output must be under policies-local/ (ADR-0004)")

    profile = load_profile(args.profile)
    document, units = read_units(args.source, args.source_id)
    item_ids = checklist_item_ids(units)
    index = {unit.locator: position for position, unit in enumerate(units)}
    chunk_count = len(list(_chunks(units, UNITS_PER_CHUNK, CHUNK_OVERLAP_UNITS)))
    payload = args.source.read_bytes()
    print(
        f"READY: {len(units)} units, {chunk_count} chunks, {len(item_ids)} checklist items",
        file=sys.stderr,
    )
    if args.dry_run:
        return 0

    import boto3
    from botocore.config import Config

    client = RecordingClient(
        boto3.client(
            "bedrock-runtime",
            region_name=profile.region,
            config=Config(retries={"max_attempts": 10, "mode": "adaptive"}, read_timeout=300),
        )
    )
    extractor = BedrockPolicyCandidateExtractor(client=client, model_profile=profile)  # type: ignore[arg-type]
    started = time.perf_counter()
    error: str | None = None
    requirements: tuple[ExtractedRequirement, ...] = ()
    try:
        requirements = extractor.extract(
            document=document, units=units, catalog=MVP_CONTROL_CATALOG
        )
    except BedrockExtractionError as failure:
        # 메시지에 정책 문장이 섞일 수 있으므로 종류만 남긴다.
        error = type(failure).__name__
    wall = round(time.perf_counter() - started, 1)

    candidates = [describe(req, pos, item_ids, index) for pos, req in enumerate(requirements)]
    summary: dict[str, object] = {
        "source_sha256": hashlib.sha256(payload).hexdigest(),
        "source_bytes": len(payload),
        "parser": f"{document.parser_id} {document.parser_version}",
        "units": len(units),
        "checklist_items": len(item_ids),
        "model_profile_id": profile.model_profile_id,
        "model_id": profile.model_id,
        "prompt_version": profile.prompt_version,
        "outcome": "OK" if error is None else "FAILED",
        "error": error,
        "wall_seconds": wall,
        "metrics": call_metrics(client, chunk_count),
    }
    if error is None:
        summary |= {
            "candidate_count": len(candidates),
            "classifications": dict(Counter(c["classification"] for c in candidates)),
            "controls": dict(Counter(str(c["mapped_control_key"]) for c in candidates)),
            "seed_comparison": compare_with_seeds(candidates, seed_rules()),
            "candidates": candidates,
        }

    if args.local_output is not None and error is None:
        full = [
            {
                **describe(req, pos, item_ids, index),
                "requirement": dataclasses.asdict(req),
            }
            for pos, req in enumerate(requirements)
        ]
        args.local_output.write_text(
            json.dumps({"summary": summary, "candidates": full}, indent=2, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
    if args.summary is not None:
        args.summary.write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    markdown = render_markdown(summary)
    if args.markdown is not None:
        args.markdown.write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0 if error is None else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
