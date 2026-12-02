"""X-Ray 하위 구간(subsegment) (O-04).

Lambda의 Active tracing은 함수 구간까지만 그린다. 이 모듈은 그 안에서 나가는 호출 — Bedrock·
AWS Resource Tool·DynamoDB·SQS 같은 AWS API, GitHub 같은 HTTP 호출 — 을 하위 구간으로 남긴다.
X-Ray SDK 대신 두 곳만 감싼다.

- `botocore.client.BaseClient._make_api_call`: 모든 boto3 client 호출(Bedrock Converse 포함).
- `urllib.request.OpenerDirector.open`: `urlopen`·`build_opener`로 나가는 모든 HTTP 호출(GitHub).

하위 구간은 Lambda 안의 X-Ray daemon(`AWS_XRAY_DAEMON_ADDRESS`)에 UDP로 보낸다. 부모는 Lambda가
`_X_AMZN_TRACE_ID`의 `Parent`로 알려 주는 함수 구간이다. 표본(`Sampled=1`)이 아니면 아무것도 보내지
않는다.

**무엇이 추적에 남는가는 이 모듈이 정한다.** 고객 데이터가 추적으로 새지 않도록 다음만 남긴다.

1. AWS 호출: 서비스 이름, operation 이름, 리전, HTTP 상태. 요청 파라미터(테이블 이름·버킷 키·
   Prompt·IaC)와 응답 본문은 남기지 않는다.
2. HTTP 호출: 메서드, `scheme://host`, 상태. 경로·쿼리(저장소 이름·커밋·토큰)는 남기지 않는다.
3. 예외: 종류 이름만. 예외 메시지는 남기지 않는다.

API → Queue → Worker 연결: SQS로 보내는 쪽이 `sqs_trace_attributes()`로 현재 추적 헤더를 message
시스템 속성 `AWSTraceHeader`에 직접 싣는다. Worker Lambda는 SQS 소비자라 새 trace로 시작하고, X-Ray가
그 trace를 보낸 쪽 trace에 링크한다(trace map의 점선). 2026-12-02 라이브에서 botocore의 HTTP 헤더에만
맡겼을 때는 링크가 생기지 않았다.

기록 실패는 업무 처리를 멈추지 않는다. 테스트는 `set_trace_sink`로 수집기를 꽂는다.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import time
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

TRACE_HEADER_ENV = "_X_AMZN_TRACE_ID"
DAEMON_ADDRESS_ENV = "AWS_XRAY_DAEMON_ADDRESS"

_DAEMON_HEADER = '{"format": "json", "version": 1}'
_ROOT = re.compile(r"^1-[0-9a-f]{8}-[0-9a-f]{24}$")
_PARENT = re.compile(r"^[0-9a-f]{16}$")
_NAME_UNSAFE = re.compile(r"[^A-Za-z0-9 ._:/-]")
_MAX_NAME_CHARS = 200

Sink = Callable[[str], None]


@dataclass(frozen=True)
class TraceHeader:
    root: str
    parent: str
    sampled: bool


def current_trace_header() -> TraceHeader | None:
    """Lambda가 지금 호출에 준 추적 헤더. 없거나 모양이 다르면 `None`이다."""
    raw = os.environ.get(TRACE_HEADER_ENV, "")
    fields: dict[str, str] = {}
    for part in raw.split(";"):
        key, _, value = part.strip().partition("=")
        if key:
            fields[key] = value
    root = fields.get("Root", "")
    parent = fields.get("Parent", "")
    if not _ROOT.match(root) or not _PARENT.match(parent):
        return None
    return TraceHeader(root=root, parent=parent, sampled=fields.get("Sampled") == "1")


def sqs_trace_attributes() -> dict[str, dict[str, str]]:
    """SQS `MessageSystemAttributes`에 넣을 `AWSTraceHeader`. 추적 중이 아니면 빈 dict다."""
    header = current_trace_header()
    if header is None:
        return {}
    value = f"Root={header.root};Parent={header.parent};Sampled={1 if header.sampled else 0}"
    return {"AWSTraceHeader": {"DataType": "String", "StringValue": value}}


def current_trace_id() -> str | None:
    """로그에 함께 남길 X-Ray trace ID(`Root`)."""
    header = current_trace_header()
    return header.root if header else None


# --- 보내기 -------------------------------------------------------------------------------


def _daemon_endpoint(raw: str) -> tuple[str, int] | None:
    """`host:port` 또는 `tcp:host:port udp:host:port` 형식에서 UDP 주소를 고른다."""
    candidates = raw.split()
    chosen = next((c[4:] for c in candidates if c.startswith("udp:")), None)
    if chosen is None and len(candidates) == 1:
        chosen = candidates[0]
    if not chosen:
        return None
    host, _, port = chosen.rpartition(":")
    if not host or not port.isdigit():
        return None
    return host, int(port)


class _UdpSink:
    def __init__(self, endpoint: tuple[str, int]) -> None:
        self._endpoint = endpoint
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def __call__(self, document: str) -> None:
        self._socket.sendto(f"{_DAEMON_HEADER}\n{document}".encode(), self._endpoint)


def _default_sink() -> Sink | None:
    if not os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        return None
    endpoint = _daemon_endpoint(os.environ.get(DAEMON_ADDRESS_ENV, ""))
    return _UdpSink(endpoint) if endpoint else None


_UNSET: object = object()
_sink: Sink | None | object = _UNSET


def set_trace_sink(sink: Sink | None) -> Sink | None:
    """보낼 곳을 바꾸고 이전 대상을 돌려준다. `None`이면 보내지 않는다."""
    global _sink
    previous = _active_sink()
    _sink = sink
    return previous


def _active_sink() -> Sink | None:
    global _sink
    if _sink is _UNSET:
        _sink = _default_sink()
    return _sink  # type: ignore[return-value]


def _recording_header() -> TraceHeader | None:
    if _active_sink() is None:
        return None
    header = current_trace_header()
    return header if header is not None and header.sampled else None


def _safe_name(name: str) -> str:
    cleaned = _NAME_UNSAFE.sub("_", name).strip() or "unknown"
    return cleaned[:_MAX_NAME_CHARS]


def _emit(
    header: TraceHeader,
    *,
    name: str,
    namespace: str,
    started: float,
    ended: float,
    status: int | None,
    error_type: str | None,
    details: Mapping[str, object],
) -> None:
    document: dict[str, object] = {
        "type": "subsegment",
        "id": secrets.token_hex(8),
        "trace_id": header.root,
        "parent_id": header.parent,
        "name": _safe_name(name),
        "namespace": namespace,
        "start_time": started,
        "end_time": max(ended, started),
        **details,
    }
    if status == 429:
        document["throttle"] = True
        document["error"] = True
    elif status is not None and 400 <= status < 500:
        document["error"] = True
    elif (status is not None and status >= 500) or (status is None and error_type):
        document["fault"] = True
    if error_type:
        document["cause"] = {
            "exceptions": [{"id": secrets.token_hex(8), "type": _safe_name(error_type)}]
        }
    sink = _active_sink()
    if sink is None:
        return
    try:
        sink(json.dumps(document, separators=(",", ":")))
    except Exception:  # noqa: BLE001 - 추적 실패가 업무 처리를 멈추지 않게 한다.
        pass


# --- botocore -----------------------------------------------------------------------------


def _client_error_status(error: BaseException) -> int | None:
    response = getattr(error, "response", None)
    metadata = response.get("ResponseMetadata") if isinstance(response, Mapping) else None
    status = metadata.get("HTTPStatusCode") if isinstance(metadata, Mapping) else None
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def _client_error_type(error: BaseException) -> str:
    response = getattr(error, "response", None)
    detail = response.get("Error") if isinstance(response, Mapping) else None
    code = detail.get("Code") if isinstance(detail, Mapping) else None
    return code if isinstance(code, str) and code else type(error).__name__


def _traced_api_call(original: Callable[..., object]) -> Callable[..., object]:
    def call(self: object, operation_name: str, api_params: object) -> object:
        header = _recording_header()
        if header is None:
            return original(self, operation_name, api_params)
        meta = getattr(self, "meta", None)
        service = getattr(getattr(meta, "service_model", None), "service_id", None) or "AWS"
        region = getattr(meta, "region_name", None)
        aws: dict[str, object] = {"operation": str(operation_name)}
        if isinstance(region, str) and region:
            aws["region"] = region
        started = time.time()
        try:
            result = original(self, operation_name, api_params)
        except Exception as error:
            _emit(
                header,
                name=str(service),
                namespace="aws",
                started=started,
                ended=time.time(),
                status=_client_error_status(error),
                error_type=_client_error_type(error),
                details={"aws": aws},
            )
            raise
        status = _client_error_status_from_result(result)
        _emit(
            header,
            name=str(service),
            namespace="aws",
            started=started,
            ended=time.time(),
            status=status,
            error_type=None,
            details={"aws": aws, "http": {"response": {"status": status}}}
            if status
            else {"aws": aws},
        )
        return result

    call.__govlens_traced__ = True  # type: ignore[attr-defined]
    return call


def _client_error_status_from_result(result: object) -> int | None:
    metadata = result.get("ResponseMetadata") if isinstance(result, Mapping) else None
    status = metadata.get("HTTPStatusCode") if isinstance(metadata, Mapping) else None
    return status if isinstance(status, int) and not isinstance(status, bool) else None


# --- urllib -------------------------------------------------------------------------------


def _http_target(fullurl: object) -> tuple[str, str]:
    if isinstance(fullurl, urllib.request.Request):
        url, method = fullurl.full_url, fullurl.get_method()
    else:
        url, method = str(fullurl), "GET"
    parts = urlsplit(url)
    host = parts.hostname or "unknown"
    return method, f"{parts.scheme or 'https'}://{host}"


def _traced_open(original: Callable[..., object]) -> Callable[..., object]:
    def open_(self: object, fullurl: object, *args: object, **kwargs: object) -> object:
        header = _recording_header()
        if header is None:
            return original(self, fullurl, *args, **kwargs)
        method, origin = _http_target(fullurl)
        http_request = {"method": method, "url": origin}
        started = time.time()
        try:
            response = original(self, fullurl, *args, **kwargs)
        except Exception as error:
            status = getattr(error, "code", None)
            status = status if isinstance(status, int) and not isinstance(status, bool) else None
            details: dict[str, object] = {"http": {"request": http_request}}
            if status is not None:
                details["http"] = {"request": http_request, "response": {"status": status}}
            _emit(
                header,
                name=urlsplit(origin).hostname or "unknown",
                namespace="remote",
                started=started,
                ended=time.time(),
                status=status,
                error_type=type(error).__name__,
                details=details,
            )
            raise
        status = getattr(response, "status", None)
        status = status if isinstance(status, int) and not isinstance(status, bool) else None
        http: dict[str, object] = {"request": http_request}
        if status is not None:
            http["response"] = {"status": status}
        _emit(
            header,
            name=urlsplit(origin).hostname or "unknown",
            namespace="remote",
            started=started,
            ended=time.time(),
            status=status,
            error_type=None,
            details={"http": http},
        )
        return response

    open_.__govlens_traced__ = True  # type: ignore[attr-defined]
    return open_


def install_tracing() -> None:
    """botocore·urllib 호출을 하위 구간으로 남기도록 감싼다. 여러 번 불러도 한 번만 감싼다.

    표본이 아니거나 daemon이 없으면(로컬·테스트) 원래 호출을 그대로 부른다.
    """
    opener = urllib.request.OpenerDirector
    if not getattr(opener.open, "__govlens_traced__", False):
        opener.open = _traced_open(opener.open)  # type: ignore[method-assign]
    try:
        from botocore.client import BaseClient
    except ImportError:  # pragma: no cover - Lambda Python 런타임에는 botocore가 있다.
        return
    if not getattr(BaseClient._make_api_call, "__govlens_traced__", False):
        BaseClient._make_api_call = _traced_api_call(BaseClient._make_api_call)  # type: ignore[method-assign]
