"""X-Ray 하위 구간: 헤더 해석, AWS·HTTP 호출 기록, 남기지 않는 값 (O-04)."""

import io
import json
import logging
import os
import socket
import unittest
import unittest.mock
import urllib.request
from urllib.error import HTTPError

from packages.common import tracing
from packages.common.structured_logging import JsonLogFormatter
from packages.common.tracing import (
    _daemon_endpoint,
    _traced_api_call,
    _traced_open,
    _UdpSink,
    current_trace_header,
    install_tracing,
    set_trace_sink,
)

ROOT = "1-5759e988-bd862e3fe1be46a994272793"
PARENT = "53995c3f42cd8ad8"
SAMPLED = f"Root={ROOT};Parent={PARENT};Sampled=1;Lineage=a87bd80c:0"


class _Recorder:
    def __init__(self) -> None:
        self.documents: list[dict[str, object]] = []

    def __call__(self, document: str) -> None:
        self.documents.append(json.loads(document))


class ClientError(Exception):
    """botocore `ClientError`와 같은 모양(`response`). CI에는 botocore가 없다."""

    def __init__(self, response: dict[str, object], operation_name: str) -> None:
        super().__init__(f"{operation_name} failed")
        self.response = response


class _ServiceModel:
    service_id = "Bedrock Runtime"


class _Meta:
    service_model = _ServiceModel()
    region_name = "us-east-1"


class _Client:
    meta = _Meta()


class TracingTestCase(unittest.TestCase):
    trace_header = SAMPLED

    def setUp(self) -> None:
        self.recorder = _Recorder()
        self._previous = set_trace_sink(self.recorder)
        patcher = unittest.mock.patch.dict(os.environ, {"_X_AMZN_TRACE_ID": self.trace_header})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self) -> None:
        set_trace_sink(self._previous)


class TraceHeaderTest(unittest.TestCase):
    def _header(self, value: str):
        with unittest.mock.patch.dict(os.environ, {"_X_AMZN_TRACE_ID": value}):
            return current_trace_header()

    def test_lambda_header_is_parsed(self) -> None:
        header = self._header(SAMPLED)
        self.assertEqual((header.root, header.parent, header.sampled), (ROOT, PARENT, True))

    def test_unsampled_header_is_not_sampled(self) -> None:
        self.assertFalse(self._header(f"Root={ROOT};Parent={PARENT};Sampled=0").sampled)

    def test_malformed_or_missing_header_is_none(self) -> None:
        for value in ("", "Root=abc;Parent=def;Sampled=1", f"Root={ROOT};Sampled=1"):
            with self.subTest(value=value):
                self.assertIsNone(self._header(value))

    def test_daemon_address_formats(self) -> None:
        self.assertEqual(_daemon_endpoint("169.254.79.129:2000"), ("169.254.79.129", 2000))
        self.assertEqual(
            _daemon_endpoint("tcp:127.0.0.1:2000 udp:127.0.0.2:2001"), ("127.0.0.2", 2001)
        )
        self.assertIsNone(_daemon_endpoint(""))
        self.assertIsNone(_daemon_endpoint("no-port"))


class AwsCallTest(TracingTestCase):
    def test_success_records_service_operation_region_only(self) -> None:
        original = unittest.mock.Mock(
            return_value={"ResponseMetadata": {"HTTPStatusCode": 200}, "output": "ANSWER"}
        )
        call = _traced_api_call(original)

        result = call(_Client(), "Converse", {"messages": "PROMPT-BODY", "modelId": "m"})

        self.assertEqual(result["output"], "ANSWER")
        (document,) = self.recorder.documents
        self.assertEqual(document["type"], "subsegment")
        self.assertEqual(document["trace_id"], ROOT)
        self.assertEqual(document["parent_id"], PARENT)
        self.assertEqual(document["name"], "Bedrock Runtime")
        self.assertEqual(document["namespace"], "aws")
        self.assertEqual(document["aws"], {"operation": "Converse", "region": "us-east-1"})
        self.assertNotIn("fault", document)
        self.assertGreaterEqual(document["end_time"], document["start_time"])
        serialized = json.dumps(document)
        self.assertNotIn("PROMPT-BODY", serialized)
        self.assertNotIn("ANSWER", serialized)

    def test_throttle_and_server_error_are_flagged_without_message(self) -> None:
        cases = ((429, "ThrottlingException", "throttle"), (500, "InternalFailure", "fault"))
        for status, code, flag in cases:
            with self.subTest(code=code):
                self.recorder.documents.clear()
                error = ClientError(
                    {
                        "Error": {"Code": code, "Message": "SECRET-DETAIL"},
                        "ResponseMetadata": {"HTTPStatusCode": status},
                    },
                    "Converse",
                )
                call = _traced_api_call(unittest.mock.Mock(side_effect=error))

                with self.assertRaises(ClientError):
                    call(_Client(), "Converse", {})

                (document,) = self.recorder.documents
                self.assertTrue(document[flag])
                self.assertEqual(document["cause"]["exceptions"][0]["type"], code)
                self.assertNotIn("SECRET-DETAIL", json.dumps(document))

    def test_client_side_exception_is_a_fault(self) -> None:
        call = _traced_api_call(unittest.mock.Mock(side_effect=TimeoutError("SECRET")))

        with self.assertRaises(TimeoutError):
            call(_Client(), "GetItem", {})

        (document,) = self.recorder.documents
        self.assertTrue(document["fault"])
        self.assertEqual(document["cause"]["exceptions"][0]["type"], "TimeoutError")

    def test_sink_failure_does_not_break_the_call(self) -> None:
        set_trace_sink(unittest.mock.Mock(side_effect=OSError("udp down")))
        call = _traced_api_call(unittest.mock.Mock(return_value={"ok": True}))

        self.assertEqual(call(_Client(), "PutItem", {}), {"ok": True})


class UnsampledTest(TracingTestCase):
    trace_header = f"Root={ROOT};Parent={PARENT};Sampled=0"

    def test_unsampled_invocation_records_nothing(self) -> None:
        _traced_api_call(unittest.mock.Mock(return_value={}))(_Client(), "GetItem", {})
        _traced_open(unittest.mock.Mock(return_value=object()))(None, "https://api.github.com/x")

        self.assertEqual(self.recorder.documents, [])


class HttpCallTest(TracingTestCase):
    def test_only_method_and_origin_are_recorded(self) -> None:
        response = unittest.mock.Mock(status=204)
        request = urllib.request.Request(
            "https://api.github.com/repos/acme/private-repo/actions/workflows/x/dispatches?token=T",
            data=b"{}",
            method="POST",
        )

        result = _traced_open(unittest.mock.Mock(return_value=response))(None, request, timeout=10)

        self.assertIs(result, response)
        (document,) = self.recorder.documents
        self.assertEqual(document["name"], "api.github.com")
        self.assertEqual(document["namespace"], "remote")
        self.assertEqual(
            document["http"],
            {
                "request": {"method": "POST", "url": "https://api.github.com"},
                "response": {"status": 204},
            },
        )
        serialized = json.dumps(document)
        for secret in ("acme", "private-repo", "token", "dispatches"):
            self.assertNotIn(secret, serialized)

    def test_http_error_status_is_recorded(self) -> None:
        error = HTTPError("https://api.github.com/repos/acme/r", 404, "Not Found", {}, None)
        opener = _traced_open(unittest.mock.Mock(side_effect=error))

        with self.assertRaises(HTTPError):
            opener(None, "https://api.github.com/repos/acme/r")

        (document,) = self.recorder.documents
        self.assertTrue(document["error"])
        self.assertEqual(document["http"]["response"], {"status": 404})
        self.assertEqual(document["cause"]["exceptions"][0]["type"], "HTTPError")


class InstallTest(unittest.TestCase):
    def test_install_wraps_once(self) -> None:
        install_tracing()
        open_ = urllib.request.OpenerDirector.open
        install_tracing()

        self.assertIs(urllib.request.OpenerDirector.open, open_)
        self.assertTrue(getattr(open_, "__govlens_traced__", False))

    def test_install_wraps_botocore_once_when_present(self) -> None:
        try:
            from botocore.client import BaseClient
        except ImportError:
            self.skipTest("botocore is not installed")
        install_tracing()
        api_call = BaseClient._make_api_call
        install_tracing()

        self.assertIs(BaseClient._make_api_call, api_call)
        self.assertTrue(getattr(api_call, "__govlens_traced__", False))

    def test_no_sink_outside_lambda(self) -> None:
        with unittest.mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(tracing._default_sink())


class UdpSinkTest(unittest.TestCase):
    def test_document_is_sent_with_daemon_header(self) -> None:
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(receiver.close)
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(2)

        sink = _UdpSink(receiver.getsockname())
        self.addCleanup(sink._socket.close)
        sink('{"type":"subsegment"}')

        header, body = receiver.recv(4096).decode().split("\n", 1)
        self.assertEqual(json.loads(header), {"format": "json", "version": 1})
        self.assertEqual(json.loads(body), {"type": "subsegment"})


class LogTraceIdTest(unittest.TestCase):
    def test_log_line_carries_trace_id(self) -> None:
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonLogFormatter())
        logger = logging.getLogger("governance.test-tracing")
        logger.handlers = [handler]
        logger.propagate = False

        with unittest.mock.patch.dict(os.environ, {"_X_AMZN_TRACE_ID": SAMPLED}):
            logger.warning("hello")

        self.assertEqual(json.loads(stream.getvalue())["trace_id"], ROOT)


if __name__ == "__main__":
    unittest.main()


class SqsTraceAttributesTest(unittest.TestCase):
    """큐로 보내는 message에 현재 추적을 실어 Worker trace가 링크된다(O-04)."""

    def test_current_trace_becomes_the_aws_trace_header(self) -> None:
        header = "Root=1-6b0f90c7-41d76b4705fb82e2396b7020;Parent=3b1d9479e3c8bda5;Sampled=1"
        with unittest.mock.patch.dict(os.environ, {tracing.TRACE_HEADER_ENV: header}):
            attributes = tracing.sqs_trace_attributes()

        self.assertEqual(
            attributes, {"AWSTraceHeader": {"DataType": "String", "StringValue": header}}
        )

    def test_nothing_outside_a_trace(self) -> None:
        with unittest.mock.patch.dict(os.environ, {tracing.TRACE_HEADER_ENV: ""}):
            self.assertEqual(tracing.sqs_trace_attributes(), {})
