"""CloudWatch Embedded Metric Format(EMF) 지표 (O-03).

Lambda가 stdout에 쓴 EMF JSON 한 줄을 CloudWatch가 메트릭으로 바꾼다. PutMetricData API 호출도,
추가 IAM 권한도 필요 없다 — 로그 그룹 쓰기 권한이면 된다.

**무엇이 지표에 남는가는 이 모듈이 정한다.** 고객 데이터가 메트릭 차원으로 새지 않도록 두 가지를
지킨다.

1. 차원 이름은 `DIMENSION_NAMES`의 고정 목록뿐이다. 그 밖의 이름은 `ValueError`다.
2. 차원 값은 짧은 식별자 모양(`_SAFE_VALUE`)만 허용한다. 고객 ID·리소스 ID·Rule ID는 차원으로 쓰지
   않는다 — 카디널리티가 커져 비용이 늘고, 고객 단위 정보가 메트릭 이름 공간에 퍼진다. 상관이
   필요하면 같은 로그 그룹의 구조화 로그(`request_id`·`job_id`)로 따라간다.

기록은 Lambda 안에서만 stdout으로 나간다. 로컬 스크립트·테스트에서는 아무것도 쓰지 않는다 —
평가 도구의 출력에 EMF 줄이 섞이지 않게 하기 위해서다. 테스트는 `set_metrics_sink`로 수집기를 꽂는다.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from collections.abc import Callable, Mapping

NAMESPACE = "Govlens"

#: 지표에 붙일 수 있는 차원. 모두 값의 종류가 몇 개로 정해진 열거형이다.
DIMENSION_NAMES: tuple[str, ...] = (
    "Role",  # ModelProfileRole
    "Perspective",  # EvaluationPerspective
    "Status",  # EvaluationStatus
    "DecidedBy",  # DecisionSource
    "Worker",  # SQS 소비 Lambda 종류
    "ErrorType",  # 예외 클래스 이름
)

#: 단위는 CloudWatch가 받는 이름 중 이 모듈이 쓰는 것만 허용한다.
UNITS: tuple[str, ...] = ("Count", "Milliseconds")

_SAFE_VALUE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")

Sink = Callable[[str], None]


def _stdout_sink(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _default_sink() -> Sink | None:
    return _stdout_sink if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") else None


_sink: Sink | None = _default_sink()


def set_metrics_sink(sink: Sink | None) -> Sink | None:
    """기록 대상을 바꾸고 이전 대상을 돌려준다. `None`이면 기록하지 않는다."""
    global _sink
    previous = _sink
    _sink = sink
    return previous


def put_metrics(
    values: Mapping[str, tuple[float, str]],
    *,
    dimensions: Mapping[str, str] | None = None,
) -> None:
    """한 차원 묶음으로 지표 여러 개를 EMF 한 줄로 기록한다.

    `values`는 `{지표 이름: (값, 단위)}`다. 기록 실패는 업무 처리를 멈추지 않는다 — 지표는 관측
    수단이지 평가·조치의 일부가 아니다. 하지만 잘못된 이름·값은 호출부의 배선 오류이므로 기록 전에
    `ValueError`로 알린다.
    """
    dims = _checked_dimensions(dimensions or {})
    metrics = []
    for name, (value, unit) in values.items():
        if not _SAFE_VALUE.match(name):
            raise ValueError(f"metric name is invalid: {name!r}")
        if unit not in UNITS:
            raise ValueError(f"metric unit is unsupported: {unit!r}")
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"metric value must be a number: {name}")
        metrics.append((name, float(value), unit))
    if not metrics:
        raise ValueError("at least one metric is required")
    sink = _sink
    if sink is None:
        return
    payload: dict[str, object] = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": NAMESPACE,
                    "Dimensions": [sorted(dims)],
                    "Metrics": [{"Name": name, "Unit": unit} for name, _, unit in metrics],
                }
            ],
        },
        **dims,
        **{name: value for name, value, _ in metrics},
    }
    try:
        sink(json.dumps(payload, separators=(",", ":"), sort_keys=True))
    except Exception:  # noqa: BLE001 - 관측 실패가 업무 처리를 멈추지 않게 한다.
        pass


def count(name: str, value: float = 1, **dimensions: str) -> None:
    put_metrics({name: (value, "Count")}, dimensions=dimensions)


def _checked_dimensions(dimensions: Mapping[str, str]) -> dict[str, str]:
    unknown = set(dimensions) - set(DIMENSION_NAMES)
    if unknown:
        raise ValueError(f"unsupported metric dimensions: {', '.join(sorted(unknown))}")
    checked: dict[str, str] = {}
    for name, value in dimensions.items():
        if not isinstance(value, str) or not _SAFE_VALUE.match(value):
            raise ValueError(f"metric dimension value is invalid: {name}")
        checked[name] = value
    return checked


def record_sqs_deliveries(records: object, *, worker: str) -> None:
    """SQS 배치의 배달 수와 다시 배달된 수(`ApproximateReceiveCount` > 1)를 남긴다(O-03).

    Worker는 task 중간에 별도 checkpoint를 쓰지 않는다. 처리 도중 멈춘 task는 SQS 가시성 만료 뒤
    다시 배달되고, 저장이 멱등(`put_if_absent`)이라 이미 끝난 결과는 덮어쓰지 않은 채 이어서
    처리된다. 그래서 "중단 후 재개" 횟수는 재배달 수로 센다. 속성이 없거나 모양이 다르면 첫 배달로
    본다 — 지표가 업무 처리를 거부하지 않는다.
    """
    if not isinstance(records, list) or not records:
        return
    redelivered = 0
    for record in records:
        attributes = record.get("attributes") if isinstance(record, Mapping) else None
        raw = attributes.get("ApproximateReceiveCount") if isinstance(attributes, Mapping) else None
        try:
            if raw is not None and int(str(raw)) > 1:
                redelivered += 1
        except ValueError:
            continue
    put_metrics(
        {
            "TaskDeliveries": (len(records), "Count"),
            "TaskRedeliveries": (redelivered, "Count"),
        },
        dimensions={"Worker": worker},
    )
