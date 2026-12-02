"""Lambda 구조화 로그(JSON)와 상관 키.

CloudWatch Logs Insights가 `request_id`·`job_id`·`assessment_id`·`rule_id`로 한 요청의 경로를
따라갈 수 있게, 한 줄에 JSON 하나를 쓴다.

**무엇이 로그에 남는가는 이 모듈이 정한다.** 고객 정책 원문·Prompt·IaC 전체가 로그로 새지 않도록
formatter는 두 가지를 지킨다.

1. `logging`의 `extra=`로 넘긴 임의 필드를 **출력하지 않는다.** 출력되는 필드는 고정 목록
   (`ts`, `level`, `logger`, `message`, 상관 키 네 개, X-Ray `trace_id`, 예외 종류·스택)뿐이다.
2. `message`는 `MAX_MESSAGE_CHARS`에서 자른다. 호출부가 실수로 문서 본문을 메시지에 넣어도 한 줄이
   본문 전체가 되지 않는다.

예외는 종류와 스택 프레임(파일·줄·함수, 소스 줄은 제외)만 남긴다. 예외 메시지는 호출부가 필요하면 `message`에
직접 쓴다 — 그 문자열이 어떤 값을 담는지는 호출부 책임이고, 위 길이 제한이 최소 방어선이다.
"""

from __future__ import annotations

import json
import logging
import os
import traceback
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

from packages.common.tracing import current_trace_id, install_tracing

#: 로그 한 줄에 실을 수 있는 상관 키. 이 밖의 키는 `ValueError`다.
CONTEXT_KEYS: tuple[str, ...] = ("request_id", "job_id", "assessment_id", "rule_id")

MAX_MESSAGE_CHARS = 1000
MAX_STACK_CHARS = 2000

_EMPTY: Mapping[str, str] = {}
_context: ContextVar[Mapping[str, str]] = ContextVar("govlens_log_context", default=_EMPTY)

#: 이 logger들은 요청·응답 본문을 DEBUG로 남길 수 있어 항상 WARNING 이상만 허용한다.
_QUIET_LOGGERS = ("boto3", "botocore", "urllib3", "s3transfer")


def _merged(fields: Mapping[str, object]) -> dict[str, str]:
    unknown = set(fields) - set(CONTEXT_KEYS)
    if unknown:
        raise ValueError(f"unsupported log context keys: {', '.join(sorted(unknown))}")
    merged = dict(_context.get())
    for key, value in fields.items():
        if value is None:
            continue
        text = str(value).strip()
        if text:
            merged[key] = text
    return merged


@contextmanager
def log_context(**fields: object) -> Iterator[None]:
    """블록 안의 모든 로그에 상관 키를 붙이고, 나올 때 이전 값으로 되돌린다."""
    token = _context.set(_merged(fields))
    try:
        yield
    finally:
        _context.reset(token)


def bind_log_context(**fields: object) -> None:
    """현재 컨텍스트에 상관 키를 더한다. 되돌리지 않으므로 바깥 `log_context`가 정리한다.

    SQS 배치처럼 반복문 안에서 task마다 `job_id`를 바꿔 붙일 때 쓴다. 들여쓰기를 바꾸지 않고
    붙이기 위한 것이며, 호출 Lambda 한 번이 끝나면 바깥 `log_context`가 원래대로 돌린다.
    """
    _context.set(_merged(fields))


def current_log_context() -> Mapping[str, str]:
    return dict(_context.get())


class JsonLogFormatter(logging.Formatter):
    """한 레코드를 고정 필드의 JSON 한 줄로 만든다. `extra=` 필드는 버린다."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": _truncate(record.getMessage(), MAX_MESSAGE_CHARS),
        }
        payload.update(_context.get())
        trace_id = current_trace_id()
        if trace_id:
            payload["trace_id"] = trace_id
        if record.exc_info and record.exc_info[0] is not None:
            payload["error_type"] = record.exc_info[0].__name__
            frames = " <- ".join(
                f"{frame.filename}:{frame.lineno} {frame.name}"
                for frame in reversed(traceback.extract_tb(record.exc_info[2]))
            )
            payload["stack"] = _truncate(frames, MAX_STACK_CHARS)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "...[truncated]"


def configure_logging() -> None:
    """root logger를 JSON formatter로 맞춘다. 여러 번 불러도 안전하다.

    Lambda 런타임은 root logger에 handler를 미리 붙여 두므로, 새 handler를 더하지 않고 그
    handler의 formatter만 바꾼다. 없으면(로컬·테스트) 하나 만든다.
    """
    root = logging.getLogger()
    formatter = JsonLogFormatter()
    if not root.handlers:
        root.addHandler(logging.StreamHandler())
    for handler in root.handlers:
        handler.setFormatter(formatter)
    root.setLevel(_level_from_env())
    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    # 모든 Lambda 진입점이 부르는 한 곳이라 X-Ray 하위 구간도 여기서 켠다(O-04).
    install_tracing()


def _level_from_env() -> int:
    name = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = logging.getLevelName(name)
    return level if isinstance(level, int) else logging.INFO


def lambda_request_id(context: object) -> str | None:
    """Lambda `context.aws_request_id`. 로컬 호출처럼 없으면 `None`이다."""
    value = getattr(context, "aws_request_id", None)
    return value if isinstance(value, str) and value else None
