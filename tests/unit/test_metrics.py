"""EMF 지표: 역할별 Bedrock 호출·판정 분포·재배달 수 (O-03)."""

import json
import unittest
import unittest.mock

from packages.common import metrics
from packages.common.bedrock import converse
from packages.common.metrics import (
    count,
    put_metrics,
    record_sqs_deliveries,
    set_metrics_sink,
)
from packages.contracts import EvaluationStatus
from tests.unit import test_assessment_worker as worker_tests


class Recorder:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, line: str) -> None:
        self.lines.append(line)

    @property
    def records(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.lines]


class SinkTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.recorder = Recorder()
        self._previous = set_metrics_sink(self.recorder)

    def tearDown(self) -> None:
        set_metrics_sink(self._previous)


class EmfFormatTest(SinkTestCase):
    def test_writes_one_emf_line_with_namespace_dimensions_and_values(self) -> None:
        put_metrics(
            {"BedrockInvocations": (1, "Count"), "BedrockLatency": (12.5, "Milliseconds")},
            dimensions={"Role": "ASSESSMENT"},
        )
        (record,) = self.recorder.records
        directive = record["_aws"]["CloudWatchMetrics"][0]
        self.assertEqual(directive["Namespace"], "Govlens")
        self.assertEqual(directive["Dimensions"], [["Role"]])
        self.assertEqual(
            directive["Metrics"],
            [
                {"Name": "BedrockInvocations", "Unit": "Count"},
                {"Name": "BedrockLatency", "Unit": "Milliseconds"},
            ],
        )
        self.assertIsInstance(record["_aws"]["Timestamp"], int)
        self.assertEqual(record["Role"], "ASSESSMENT")
        self.assertEqual(record["BedrockLatency"], 12.5)

    def test_rejects_dimensions_outside_the_fixed_list(self) -> None:
        # 고객·리소스·Rule 식별자는 차원이 될 수 없다 — 카디널리티와 고객 정보 확산 때문이다.
        for name in ("customer_id", "CustomerId", "RuleId", "ResourceId"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                count("EvaluationResults", **{name: "x"})
        self.assertEqual(self.recorder.lines, [])

    def test_rejects_dimension_values_that_are_not_short_identifiers(self) -> None:
        for value in (
            "arn:aws:s3:::customer-bucket",
            "모든 S3 버킷에서 공개 접근을 차단한다",
            "a" * 65,
            "",
            "123456789012",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                count("EvaluationResults", Role=value)
        self.assertEqual(self.recorder.lines, [])

    def test_rejects_unknown_units_and_non_numeric_values(self) -> None:
        with self.assertRaises(ValueError):
            put_metrics({"X": (1, "Bytes")})
        with self.assertRaises(ValueError):
            put_metrics({"X": (True, "Count")})
        with self.assertRaises(ValueError):
            put_metrics({"X": ("1", "Count")})  # type: ignore[dict-item]

    def test_a_failing_sink_does_not_stop_the_caller(self) -> None:
        def broken(line: str) -> None:
            raise OSError("stdout closed")

        set_metrics_sink(broken)
        count("TaskDeliveries", Worker="Assessment")  # 예외가 없어야 한다.

    def test_nothing_is_written_outside_lambda(self) -> None:
        set_metrics_sink(None)
        count("TaskDeliveries", Worker="Assessment")
        self.assertEqual(self.recorder.lines, [])

    def test_default_sink_is_stdout_only_inside_lambda(self) -> None:
        with unittest.mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(metrics._default_sink())
        with unittest.mock.patch.dict("os.environ", {"AWS_LAMBDA_FUNCTION_NAME": "worker"}):
            self.assertIs(metrics._default_sink(), metrics._stdout_sink)


class BedrockInvocationMetricsTest(SinkTestCase):
    def test_records_role_latency_and_tokens_without_request_content(self) -> None:
        class Client:
            def converse(self, **kwargs):
                return {
                    "output": {"message": {"content": [{"text": "{}"}]}},
                    "usage": {"inputTokens": 1200, "outputTokens": 80},
                }

        converse(
            Client(),
            role="POLICY_AUTHORING",
            model_id="amazon.nova-lite-v1:0",
            max_tokens=1024,
            messages=[{"role": "user", "content": [{"text": "SECRET-POLICY-BODY"}]}],
        )

        (record,) = self.recorder.records
        self.assertEqual(record["Role"], "POLICY_AUTHORING")
        self.assertEqual(record["BedrockInvocations"], 1)
        self.assertEqual(record["BedrockInputTokens"], 1200)
        self.assertEqual(record["BedrockOutputTokens"], 80)
        self.assertGreaterEqual(record["BedrockLatency"], 0)
        self.assertNotIn("SECRET-POLICY-BODY", self.recorder.lines[0])
        self.assertNotIn("nova", self.recorder.lines[0])

    def test_missing_usage_still_counts_the_call(self) -> None:
        class Client:
            def converse(self, **kwargs):
                return {"output": {"message": {"content": [{"text": "{}"}]}}}

        converse(Client(), role="PARENT", model_id="amazon.nova-lite-v1:0", max_tokens=10)
        (record,) = self.recorder.records
        self.assertEqual(record["BedrockInvocations"], 1)
        self.assertNotIn("BedrockInputTokens", record)

    def test_a_failed_call_is_counted_by_error_type_and_re_raised(self) -> None:
        class ThrottlingException(Exception):
            pass

        class Client:
            def converse(self, **kwargs):
                raise ThrottlingException("rate exceeded for customer-123")

        with self.assertRaises(ThrottlingException):
            converse(Client(), role="ASSESSMENT", model_id="amazon.nova-lite-v1:0", max_tokens=10)
        (record,) = self.recorder.records
        self.assertEqual(record["BedrockErrors"], 1)
        self.assertEqual(record["ErrorType"], "ThrottlingException")
        self.assertNotIn("customer-123", self.recorder.lines[0])


class DecisionMetricsTest(SinkTestCase):
    def test_worker_counts_results_by_perspective_status_and_decider(self) -> None:
        builder = worker_tests.InitialAssessmentPerspectiveTest()
        worker, _, _ = builder.build_worker(
            iac_status=EvaluationStatus.PASS, actual_status=EvaluationStatus.FAIL
        )

        worker.handle(builder.task())

        counted = {
            (r["Perspective"], r["Status"], r["DecidedBy"]): r["EvaluationResults"]
            for r in self.recorder.records
            if "EvaluationResults" in r
        }
        self.assertEqual(
            counted,
            {
                ("IAC", "PASS", "MODEL"): 1,
                ("AWS_ACTUAL", "FAIL", "MODEL"): 1,
                ("DRIFT", "FAIL", "CODE"): 1,
            },
        )
        self.assertFalse(any("EvaluationExecutionErrors" in r for r in self.recorder.records))
        for line in self.recorder.lines:
            self.assertNotIn("resource", line.lower())
            self.assertNotIn("rule", line.lower())

    def test_execution_errors_are_counted_per_perspective(self) -> None:
        builder = worker_tests.InitialAssessmentPerspectiveTest()
        worker, _, _ = builder.build_worker(
            iac_status=EvaluationStatus.EXECUTION_ERROR,
            actual_status=EvaluationStatus.PASS,
            derive_drift=False,
        )

        worker.handle(builder.task())

        errors = {
            r["Perspective"]: r["EvaluationExecutionErrors"]
            for r in self.recorder.records
            if "EvaluationExecutionErrors" in r
        }
        self.assertEqual(errors, {"IAC": 1})


class SqsDeliveryMetricsTest(SinkTestCase):
    def test_counts_deliveries_and_redeliveries_per_worker(self) -> None:
        record_sqs_deliveries(
            [
                {"body": "{}", "attributes": {"ApproximateReceiveCount": "1"}},
                {"body": "{}", "attributes": {"ApproximateReceiveCount": "3"}},
                {"body": "{}"},
                {"body": "{}", "attributes": {"ApproximateReceiveCount": "x"}},
            ],
            worker="Remediation",
        )
        (record,) = self.recorder.records
        self.assertEqual(record["Worker"], "Remediation")
        self.assertEqual(record["TaskDeliveries"], 4)
        self.assertEqual(record["TaskRedeliveries"], 1)

    def test_empty_or_malformed_batches_record_nothing(self) -> None:
        record_sqs_deliveries([], worker="Assessment")
        record_sqs_deliveries(None, worker="Assessment")
        self.assertEqual(self.recorder.lines, [])


if __name__ == "__main__":
    unittest.main()
