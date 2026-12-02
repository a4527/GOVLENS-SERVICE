"""Worker가 마지막 시도의 실패와 시도 초과 배달을 `FAILED`로 끝맺는다.

예전에는 세 번째 배달까지 실패한 message가 DLQ로 가고 Job은 `QUEUED`/`RUNNING`으로 남아 화면이
"진행 중"을 영영 보였다. 성공한 task는 Job을 `COMPLETED`로 끝맺는다(V-19).
"""

import json
import unittest
import unittest.mock

from apps.backend.deployment.runtime import run_tasks as run_deployment_tasks
from apps.backend.deployment.worker import DeploymentWorker
from apps.backend.jobs import create_job, transition_job
from apps.backend.jobs.attempts import (
    MAX_ATTEMPTS,
    MAX_RECEIVE_COUNT,
    RETRIES_EXHAUSTED,
    WORKER_FAILED,
    AttemptsExhausted,
    completing,
    delivery_attempts,
    run_attempt,
)
from apps.backend.policy.authoring.runtime import run_requests
from apps.backend.remediation.failure import RemediationFailureRecorder
from apps.backend.remediation.runtime import run_tasks as run_remediation_tasks
from apps.backend.remediation.worker import RemediationWorker
from apps.backend.repositories.job_completion import DynamoDbJobCompletionRecorder
from apps.backend.repositories.job_failure import DynamoDbJobFailureRecorder
from packages.contracts import (
    AuthoringRunStatus,
    JobCurrentStep,
    JobStatus,
    PolicyAuthoringRequest,
    WorkflowCommand,
    WorkflowTask,
)
from tests.unit.test_authoring_result_persistence import FakeTable, _repository
from tests.unit.test_dynamodb_job_repository import InMemoryTable
from tests.unit.test_policy_candidate_api import CUSTOMER, RecordingQueue, _service, principal


def _event(body: dict[str, object], attempt: int | None) -> dict[str, object]:
    record: dict[str, object] = {"body": json.dumps(body)}
    if attempt is not None:
        record["attributes"] = {"ApproximateReceiveCount": str(attempt)}
    return {"Records": [record]}


def _task(command: WorkflowCommand = WorkflowCommand.RUN_DEPLOYMENT) -> WorkflowTask:
    return WorkflowTask(job_id="job-001", expected_revision=0, command=command)


class DeliveryAttemptsTest(unittest.TestCase):
    def test_receive_count_per_record_with_first_delivery_default(self) -> None:
        event = {
            "Records": [
                {"attributes": {"ApproximateReceiveCount": "3"}},
                {"attributes": {}},
                {"attributes": {"ApproximateReceiveCount": "x"}},
                {},
            ]
        }
        self.assertEqual(delivery_attempts(event), (3, 1, 1, 1))

    def test_queue_allows_one_delivery_beyond_the_work_attempts(self) -> None:
        self.assertEqual(MAX_RECEIVE_COUNT, MAX_ATTEMPTS + 1)


class RunAttemptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.recorded: list[BaseException] = []

    def _run(self, attempt: int, work: unittest.mock.Mock) -> None:
        run_attempt(attempt, work, record_failure=self.recorded.append, job_id="job-001")

    def test_earlier_attempts_raise_so_sqs_retries(self) -> None:
        for attempt in range(1, MAX_ATTEMPTS):
            with self.subTest(attempt=attempt), self.assertRaises(TimeoutError):
                self._run(attempt, unittest.mock.Mock(side_effect=TimeoutError()))
        self.assertEqual(self.recorded, [])

    def test_last_attempt_failure_is_recorded_and_consumed(self) -> None:
        error = TimeoutError("bedrock timed out")

        self._run(MAX_ATTEMPTS, unittest.mock.Mock(side_effect=error))

        self.assertEqual(self.recorded, [error])

    def test_delivery_beyond_the_attempts_records_without_working(self) -> None:
        work = unittest.mock.Mock()

        self._run(MAX_RECEIVE_COUNT, work)

        work.assert_not_called()
        (recorded,) = self.recorded
        self.assertIsInstance(recorded, AttemptsExhausted)

    def test_success_records_nothing(self) -> None:
        self._run(MAX_ATTEMPTS, unittest.mock.Mock())
        self.assertEqual(self.recorded, [])

    def test_recording_failure_is_raised_so_the_message_reaches_the_dlq(self) -> None:
        def broken(_: BaseException) -> None:
            raise RuntimeError("dynamodb unavailable")

        with self.assertRaises(RuntimeError):
            run_attempt(
                MAX_ATTEMPTS,
                unittest.mock.Mock(side_effect=ValueError()),
                record_failure=broken,
                job_id="j",
            )


class _JobTableCase(unittest.TestCase):
    def setUp(self) -> None:
        self.table = InMemoryTable()
        self.job = create_job(
            job_id="job-001",
            customer_id="cust-001",
            job_type="DEPLOYMENT",
            initial_step=JobCurrentStep.TERRAFORM_PLAN,
            requested_by="admin@example.com",
        )
        from apps.backend.repositories import DynamoDbJobRepository

        self.jobs = DynamoDbJobRepository(self.table)
        self.jobs.create_job(self.job)
        self.table.query = self._gsi1  # type: ignore[method-assign]
        self.recorder = DynamoDbJobFailureRecorder(self.table)

    def _gsi1(self, **kwargs: object) -> dict[str, object]:
        wanted = kwargs["ExpressionAttributeValues"][":job_id"]  # type: ignore[index]
        return {"Items": [i for i in self.table.items.values() if i.get("GSI1PK") == wanted]}


class JobFailureRecorderTest(_JobTableCase):
    def test_queued_job_becomes_failed_with_a_reason(self) -> None:
        self.assertTrue(
            self.recorder.fail("job-001", expected_revision=0, code=WORKER_FAILED, reason="X: y")
        )

        job = self.jobs.get_job("cust-001", "job-001")
        self.assertIs(job.status, JobStatus.FAILED)
        self.assertEqual((job.error.code, job.error.message), (WORKER_FAILED, "X: y"))

    def test_stale_task_does_not_fail_a_job_that_moved_on(self) -> None:
        self.assertFalse(
            self.recorder.fail("job-001", expected_revision=5, code=WORKER_FAILED, reason="x")
        )
        self.assertIs(self.jobs.get_job("cust-001", "job-001").status, JobStatus.QUEUED)

    def test_settled_or_unknown_job_is_left_alone(self) -> None:
        self.recorder.fail("job-001", expected_revision=0, code=WORKER_FAILED, reason="x")

        self.assertFalse(
            self.recorder.fail("job-001", expected_revision=1, code=RETRIES_EXHAUSTED, reason="x")
        )
        self.assertFalse(
            self.recorder.fail("job-404", expected_revision=0, code=WORKER_FAILED, reason="x")
        )
        self.assertEqual(self.jobs.get_job("cust-001", "job-001").error.code, WORKER_FAILED)


class JobCompletionRecorderTest(_JobTableCase):
    def setUp(self) -> None:
        super().setUp()
        self.completions = DynamoDbJobCompletionRecorder(self.table)

    def test_queued_job_becomes_completed_in_one_write(self) -> None:
        self.assertTrue(self.completions.complete("job-001", expected_revision=0))

        job = self.jobs.get_job("cust-001", "job-001")
        self.assertIs(job.status, JobStatus.COMPLETED)
        self.assertEqual(job.revision, 2)  # QUEUED → RUNNING → COMPLETED
        self.assertIsNone(job.error)

    def test_running_job_becomes_completed(self) -> None:
        running = transition_job(self.job, expected_revision=0, status=JobStatus.RUNNING)
        self.jobs.update_job(running, expected_revision=0)

        self.assertTrue(self.completions.complete("job-001", expected_revision=1))
        self.assertIs(self.jobs.get_job("cust-001", "job-001").status, JobStatus.COMPLETED)

    def test_stale_settled_or_unknown_job_is_left_alone(self) -> None:
        self.assertFalse(self.completions.complete("job-001", expected_revision=5))
        self.assertIs(self.jobs.get_job("cust-001", "job-001").status, JobStatus.QUEUED)

        self.recorder.fail("job-001", expected_revision=0, code=WORKER_FAILED, reason="x")
        self.assertFalse(self.completions.complete("job-001", expected_revision=1))
        self.assertIs(self.jobs.get_job("cust-001", "job-001").status, JobStatus.FAILED)
        self.assertFalse(self.completions.complete("job-404", expected_revision=0))

    def test_lost_race_is_not_an_error(self) -> None:
        conflict = Exception()
        conflict.response = {"Error": {"Code": "ConditionalCheckFailedException"}}  # type: ignore[attr-defined]
        self.table.put_item = unittest.mock.Mock(side_effect=conflict)  # type: ignore[method-assign]

        self.assertFalse(self.completions.complete("job-001", expected_revision=0))


class CompletingTest(unittest.TestCase):
    def test_success_completes_the_task_job(self) -> None:
        completions = unittest.mock.Mock()
        task = _task(WorkflowCommand.ASSESS_RESOURCE)

        completing(unittest.mock.Mock(), completions)(task)

        completions.complete.assert_called_once_with("job-001", expected_revision=0)

    def test_failure_does_not_complete(self) -> None:
        completions = unittest.mock.Mock()

        with self.assertRaises(ValueError):
            completing(unittest.mock.Mock(side_effect=ValueError()), completions)(_task())
        completions.complete.assert_not_called()


class DeploymentRunTasksTest(unittest.TestCase):
    def setUp(self) -> None:
        self.worker = unittest.mock.Mock(spec=DeploymentWorker)
        self.worker.handle.side_effect = ConnectionError("github unreachable")
        self.failures = unittest.mock.Mock()

    def test_last_attempt_fails_the_job(self) -> None:
        run_deployment_tasks(_event(_task().to_dict(), MAX_ATTEMPTS), self.worker, self.failures)

        self.failures.fail.assert_called_once_with(
            "job-001",
            expected_revision=0,
            code=WORKER_FAILED,
            reason="ConnectionError: github unreachable",
        )

    def test_exhausted_delivery_fails_without_running(self) -> None:
        run_deployment_tasks(
            _event(_task().to_dict(), MAX_RECEIVE_COUNT), self.worker, self.failures
        )

        self.worker.handle.assert_not_called()
        self.assertEqual(self.failures.fail.call_args.kwargs["code"], RETRIES_EXHAUSTED)

    def test_first_attempt_still_raises(self) -> None:
        with self.assertRaises(ConnectionError):
            run_deployment_tasks(_event(_task().to_dict(), 1), self.worker, self.failures)
        self.failures.fail.assert_not_called()


class RemediationRunTasksTest(unittest.TestCase):
    def test_retryable_error_on_last_attempt_is_recorded(self) -> None:
        worker = unittest.mock.Mock(spec=RemediationWorker)
        worker.handle.side_effect = ConnectionError("5xx")
        recorder = unittest.mock.Mock(spec=RemediationFailureRecorder)
        task = _task(WorkflowCommand.GENERATE_REMEDIATION)

        run_remediation_tasks(_event(task.to_dict(), MAX_ATTEMPTS), worker, recorder)

        recorder.record.assert_called_once()
        recorded_task, error = recorder.record.call_args.args
        self.assertEqual(recorded_task, task)
        self.assertIsInstance(error, ConnectionError)

    def test_success_completes_the_job(self) -> None:
        worker = unittest.mock.Mock(spec=RemediationWorker)
        completions = unittest.mock.Mock()
        task = _task(WorkflowCommand.GENERATE_REMEDIATION)

        run_remediation_tasks(
            _event(task.to_dict(), 1),
            worker,
            unittest.mock.Mock(spec=RemediationFailureRecorder),
            job_completions=completions,
        )

        completions.complete.assert_called_once_with("job-001", expected_revision=0)

    def test_recorded_failure_is_not_completed(self) -> None:
        worker = unittest.mock.Mock(spec=RemediationWorker)
        worker.handle.side_effect = ConnectionError("5xx")
        completions = unittest.mock.Mock()
        task = _task(WorkflowCommand.GENERATE_REMEDIATION)

        run_remediation_tasks(
            _event(task.to_dict(), MAX_ATTEMPTS),
            worker,
            unittest.mock.Mock(spec=RemediationFailureRecorder),
            job_completions=completions,
        )

        completions.complete.assert_not_called()

    def test_exhausted_delivery_is_recorded_as_retries_exhausted(self) -> None:
        recorded: list[tuple[str, str]] = []

        class Results:
            def put_failure_if_absent(self, *, work: object, code: str, reason: str) -> None:
                recorded.append((code, reason))

        work = unittest.mock.Mock(customer_id="cust-001", remediation_id="rem-001")
        recorder = RemediationFailureRecorder(
            work_repository=unittest.mock.Mock(get_work=unittest.mock.Mock(return_value=work)),
            result_store=Results(),
            jobs=unittest.mock.Mock(get_job=unittest.mock.Mock(return_value=None)),
        )
        worker = unittest.mock.Mock(spec=RemediationWorker)
        task = _task(WorkflowCommand.GENERATE_REMEDIATION)

        run_remediation_tasks(_event(task.to_dict(), MAX_RECEIVE_COUNT), worker, recorder)

        worker.handle.assert_not_called()
        self.assertEqual(recorded[0][0], RETRIES_EXHAUSTED)


class PolicyAuthoringFailureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.table = FakeTable()
        self.queue = RecordingQueue()
        self.service = _service(self.table, self.queue, run_ids=["authoring-run-1", "run-2"])
        accepted = self.service.request_extraction(
            principal(), source_id="src-001", source_version="v1"
        )
        (self.request,) = self.queue.sent
        self.assertEqual(accepted.status, AuthoringRunStatus.QUEUED)

    def _list(self) -> AuthoringRunStatus:
        return self.service.list_candidates(
            principal(), source_id="src-001", source_version="v1"
        ).status

    def _run(self, attempt: int) -> None:
        documents = unittest.mock.Mock()
        documents.get_document.side_effect = RuntimeError("normalized artifact unreadable")
        run_requests(
            _event(self.request.to_dict(), attempt),
            documents=documents,
            repository=_repository(self.table),
            extractor=unittest.mock.Mock(),
            artifact_reader=unittest.mock.Mock(),
            catalog=unittest.mock.Mock(),
        )

    def test_last_attempt_failure_shows_failed_candidates(self) -> None:
        self._run(MAX_ATTEMPTS)

        self.assertEqual(self._list(), AuthoringRunStatus.FAILED)

    def test_requesting_again_clears_the_failure_and_requeues_the_same_run(self) -> None:
        self._run(MAX_RECEIVE_COUNT)
        self.assertEqual(self._list(), AuthoringRunStatus.FAILED)

        self.service.request_extraction(principal(), source_id="src-001", source_version="v1")

        self.assertEqual(self._list(), AuthoringRunStatus.QUEUED)
        self.assertEqual(self.queue.sent[-1], self.request)

    def test_other_run_is_not_marked(self) -> None:
        other = PolicyAuthoringRequest(
            customer_id=CUSTOMER,
            source_id="src-001",
            source_version="v1",
            authoring_run_id="authoring-other",
            requested_at=self.request.requested_at,
        )
        self.assertFalse(
            _repository(self.table).record_authoring_failure(
                request=other, code=WORKER_FAILED, reason="x"
            )
        )
        self.assertEqual(self._list(), AuthoringRunStatus.QUEUED)


if __name__ == "__main__":
    unittest.main()
