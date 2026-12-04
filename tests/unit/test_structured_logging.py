"""구조화 로그: JSON 한 줄, 상관 키, 본문이 새지 않는 경계 (O-01)."""

import io
import json
import logging
import unittest

from packages.common.structured_logging import (
    MAX_MESSAGE_CHARS,
    JsonLogFormatter,
    _context,
    bind_log_context,
    current_log_context,
    lambda_request_id,
    log_context,
)


def _emit(*, message: str = "hello", extra: dict | None = None, exc: bool = False) -> dict:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter())
    logger = logging.getLogger("governance.test-structured")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    if exc:
        try:
            raise KeyError("secret-policy-text")
        except KeyError:
            logger.exception(message)
    else:
        logger.info(message, extra=extra)
    line = stream.getvalue().strip()
    return json.loads(line)


class StructuredLoggingTest(unittest.TestCase):
    def setUp(self) -> None:
        # 다른 테스트가 같은 thread에 남긴 상관 키가 이 테스트의 기대를 흐리지 않게 한다.
        bind_log_context()
        _context.set({})

    def test_line_is_json_with_fixed_fields(self) -> None:
        payload = _emit()

        self.assertEqual(payload["message"], "hello")
        self.assertEqual(payload["level"], "INFO")
        self.assertEqual(payload["logger"], "governance.test-structured")
        self.assertIn("ts", payload)

    def test_correlation_keys_are_attached_and_restored(self) -> None:
        with log_context(request_id="req-1", job_id="job-1"):
            with log_context(assessment_id="asm-1", rule_id="S3-001"):
                inner = _emit()
            outer = _emit()
        after = _emit()

        for key, value in (
            ("request_id", "req-1"),
            ("job_id", "job-1"),
            ("assessment_id", "asm-1"),
            ("rule_id", "S3-001"),
        ):
            self.assertEqual(inner[key], value)
        self.assertEqual(outer["request_id"], "req-1")
        self.assertNotIn("rule_id", outer)
        self.assertNotIn("request_id", after)

    def test_bind_log_context_adds_keys_until_outer_context_exits(self) -> None:
        with log_context(request_id="req-2"):
            bind_log_context(job_id="job-2")
            self.assertEqual(current_log_context()["job_id"], "job-2")
        self.assertEqual(dict(current_log_context()), {})

    def test_unknown_correlation_key_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            with log_context(prompt="x"):
                pass

    def test_blank_values_are_not_emitted(self) -> None:
        with log_context(request_id=None, job_id="  "):
            payload = _emit()

        self.assertNotIn("request_id", payload)
        self.assertNotIn("job_id", payload)

    def test_extra_fields_never_reach_the_log_line(self) -> None:
        payload = _emit(
            extra={
                "prompt": "PROMPT-BODY",
                "policy_text": "POLICY-BODY",
                "iac_document": "IAC-BODY",
            }
        )

        serialized = json.dumps(payload)
        for secret in ("PROMPT-BODY", "POLICY-BODY", "IAC-BODY"):
            self.assertNotIn(secret, serialized)
        self.assertEqual(
            set(payload),
            {"ts", "level", "logger", "message"},
        )

    def test_long_message_is_truncated(self) -> None:
        payload = _emit(message="x" * (MAX_MESSAGE_CHARS * 5))

        self.assertLess(len(payload["message"]), MAX_MESSAGE_CHARS + 50)
        self.assertTrue(payload["message"].endswith("[truncated]"))

    def test_exception_keeps_type_and_frames_but_not_its_message(self) -> None:
        payload = _emit(message="failed", exc=True)

        self.assertEqual(payload["error_type"], "KeyError")
        self.assertIn("test_structured_logging.py", payload["stack"])
        self.assertNotIn("secret-policy-text", json.dumps(payload))

    def test_lambda_request_id_reads_context_when_present(self) -> None:
        class Context:
            aws_request_id = "lambda-req"

        self.assertEqual(lambda_request_id(Context()), "lambda-req")
        self.assertIsNone(lambda_request_id(object()))


class ApiRequestLogTest(unittest.TestCase):
    """API Lambda가 요청마다 한 줄을 남기고, 만든 Job의 `job_id`로 Worker 로그와 이어진다."""

    def setUp(self) -> None:
        _context.set({})
        self.stream = io.StringIO()
        handler = logging.StreamHandler(self.stream)
        handler.setFormatter(JsonLogFormatter())
        logger = logging.getLogger("governance.api")
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.INFO)
        self.addCleanup(setattr, logger, "handlers", [])

    def _handle(self, response: dict) -> dict:
        from unittest import mock

        from apps.backend.api import runtime

        event = {
            "routeKey": "POST /assessments",
            "rawPath": "/assessments",
            "rawQueryString": "secret=1",
            "body": '{"repository_id": "repo-private"}',
            "requestContext": {"requestId": "api-req-1"},
        }
        handler = mock.Mock()
        handler.handle.return_value = response
        with (
            mock.patch.object(runtime, "configure_logging"),
            mock.patch.object(runtime, "_http_handler", return_value=handler),
            mock.patch.object(runtime, "_HTTP_HANDLER", None),
        ):
            self.assertIs(runtime.lambda_handler(event, None), response)
        return json.loads(self.stream.getvalue().strip())

    def test_created_job_is_logged_with_route_template_only(self) -> None:
        line = self._handle({"statusCode": 202, "body": '{"job_id": "job-1", "command": "X"}'})

        self.assertEqual(line["request_id"], "api-req-1")
        self.assertEqual(line["job_id"], "job-1")
        self.assertIn("route=POST /assessments status=202", line["message"])
        raw = json.dumps(line)
        for leaked in ("secret=1", "repo-private"):
            self.assertNotIn(leaked, raw)

    def test_response_without_job_has_no_job_id(self) -> None:
        line = self._handle({"statusCode": 403, "body": '{"error": {"code": "FORBIDDEN"}}'})

        self.assertNotIn("job_id", line)
        self.assertIn("status=403", line["message"])
