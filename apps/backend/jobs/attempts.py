"""SQS 배달 횟수로 Worker 실패를 끝맺는다.

Worker는 실패를 예외로 올려 SQS가 다시 배달하게 한다. 예전에는 세 번째 배달까지 실패하면
message가 DLQ로 가고 Job은 `QUEUED`/`RUNNING`으로 영영 남았다 — 화면은 "진행 중"을 계속 보였다.

이 모듈은 `ApproximateReceiveCount`로 몇 번째 배달인지 보고 두 가지를 한다.

- **마지막 시도(`MAX_ATTEMPTS`번째)에서 예외가 나면** 실패를 기록하고 message를 소비한다.
- **`MAX_ATTEMPTS`를 넘은 배달은** 일을 하지 않고 실패만 기록한다. 마지막 시도 도중 Lambda가
  시간 초과·메모리 부족으로 죽어 기록할 틈이 없었던 경우다.

그래서 큐의 `maxReceiveCount`는 `MAX_ATTEMPTS + 1`이다. DLQ에는 실패 기록조차 못 한 message
(저장소 장애, 깨진 payload)만 남고, DLQ 알람은 사람이 봐야 하는 경우에만 울린다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from typing import Protocol

from packages.common.structured_logging import log_context
from packages.contracts import WorkflowTask

#: Worker가 실제로 일을 하는 최대 횟수.
MAX_ATTEMPTS = 3

#: 큐 `RedrivePolicy.maxReceiveCount`. 실패 기록용 배달 한 번을 더한다.
MAX_RECEIVE_COUNT = MAX_ATTEMPTS + 1

WORKER_FAILED = "WORKER_FAILED"
RETRIES_EXHAUSTED = "RETRIES_EXHAUSTED"

_LOGGER = logging.getLogger("governance.jobs")


class AttemptsExhausted(RuntimeError):
    """마지막 시도가 실패 기록 없이 끝났다(Lambda 시간 초과·메모리 부족 등)."""

    def __init__(self) -> None:
        super().__init__(f"worker did not finish within {MAX_ATTEMPTS} attempts")


def failure_code(error: BaseException) -> str:
    return RETRIES_EXHAUSTED if isinstance(error, AttemptsExhausted) else WORKER_FAILED


def failure_reason(error: BaseException) -> str:
    """사람이 읽는 사유: 예외 종류와 고정 메시지, 길이 제한."""
    text = str(error).strip()
    return f"{type(error).__name__}: {text}"[:200] if text else type(error).__name__


def delivery_attempts(event: Mapping[str, object]) -> tuple[int, ...]:
    """SQS record마다 몇 번째 배달인지. 속성이 없거나 모양이 다르면 첫 배달로 본다."""
    records = event.get("Records")
    if not isinstance(records, list):
        return ()
    attempts: list[int] = []
    for record in records:
        attributes = record.get("attributes") if isinstance(record, Mapping) else None
        raw = attributes.get("ApproximateReceiveCount") if isinstance(attributes, Mapping) else None
        try:
            attempts.append(max(int(str(raw)), 1) if raw is not None else 1)
        except ValueError:
            attempts.append(1)
    return tuple(attempts)


def run_attempt(
    attempt: int,
    work: Callable[[], object],
    *,
    record_failure: Callable[[BaseException], object],
    job_id: str,
) -> None:
    """한 task를 시도 횟수에 맞게 실행한다.

    `record_failure`가 예외를 올리면(저장소 장애) 그대로 올린다 — SQS가 다시 배달하고, 끝내
    기록하지 못하면 DLQ로 간다.
    """
    if attempt > MAX_ATTEMPTS:
        exhausted = AttemptsExhausted()
        record_failure(exhausted)
        _LOGGER.error("task failed terminally: job=%s attempt=%d: %s", job_id, attempt, exhausted)
        return
    try:
        work()
    except Exception as error:
        if attempt < MAX_ATTEMPTS:
            raise
        record_failure(error)
        _LOGGER.error(
            "task failed terminally: job=%s attempt=%d: %s",
            job_id,
            attempt,
            failure_reason(error),
            exc_info=error,
        )


class JobFailures(Protocol):
    def fail(self, job_id: str, *, expected_revision: int, code: str, reason: str) -> bool: ...


def fail_job(failures: JobFailures) -> Callable[[WorkflowTask, BaseException], object]:
    """task의 Job을 `FAILED`로 기록하는 `record_failure`."""

    def record(task: WorkflowTask, error: BaseException) -> bool:
        return failures.fail(
            task.job_id,
            expected_revision=task.expected_revision,
            code=failure_code(error),
            reason=failure_reason(error),
        )

    return record


class JobCompletions(Protocol):
    def complete(self, job_id: str, *, expected_revision: int) -> bool: ...


def completing(
    handle: Callable[[WorkflowTask], object], completions: JobCompletions
) -> Callable[[WorkflowTask], None]:
    """`handle`이 예외 없이 끝나면 task의 Job을 `COMPLETED`로 기록한다(V-19).

    기록이 실패하면(저장소 장애) 예외를 올린다. SQS가 다시 배달하고, revision이 그대로이므로 다시
    한 일을 결과 저장소가 멱등하게 흡수한 뒤 완료를 다시 기록한다.
    """

    def run(task: WorkflowTask) -> None:
        handle(task)
        completions.complete(task.job_id, expected_revision=task.expected_revision)

    return run


def run_tasks_with_attempts(
    event: Mapping[str, object],
    tasks: Sequence[WorkflowTask],
    handle: Callable[[WorkflowTask], object],
    *,
    record_failure: Callable[[WorkflowTask, BaseException], object],
) -> None:
    """파싱한 task를 각 record의 배달 횟수에 맞춰 `run_attempt`로 실행한다."""
    attempts = delivery_attempts(event)
    if len(attempts) != len(tasks):
        raise ValueError("every SQS record must produce exactly one task")
    for task, attempt in zip(tasks, attempts, strict=True):
        with log_context(job_id=task.job_id):
            run_attempt(
                attempt,
                partial(handle, task),
                record_failure=partial(record_failure, task),
                job_id=task.job_id,
            )
