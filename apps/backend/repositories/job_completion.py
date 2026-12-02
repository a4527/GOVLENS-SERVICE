"""Queue task 하나가 성공하면 그 Job을 `COMPLETED`로 끝맺는다(V-19).

평가·조치 Job은 task 하나로 끝나는데, 예전에는 성공해도 아무도 Job을 바꾸지 않아 `QUEUED`로
남았다. 결과는 report·record로 보였지만 Job 상태만으로는 끝난 작업과 멈춘 작업을 구별할 수 없었다.

lifecycle은 `QUEUED → COMPLETED`를 허용하지 않으므로 `QUEUED → RUNNING → COMPLETED`를 메모리에서
검증하고, 마지막 상태를 조건부 쓰기 한 번으로 저장한다. 두 번 나눠 쓰면 그 사이에 죽었을 때 Job이
`RUNNING`으로 남고, 재배달된 task는 revision이 맞지 않아 아무것도 고치지 못한다.

실패 기록(`job_failure.py`)과 같은 규칙을 따른다. 이미 끝난 Job은 뒤집지 않고, revision이 task의
`expected_revision`과 다르면 오래된 task이므로 손대지 않는다.
"""

from __future__ import annotations

from apps.backend.jobs.lifecycle import transition_job
from apps.backend.repositories.dynamodb import (
    DynamoDbJobRepository,
    DynamoTable,
    _item_from_job,
    _provider_error_code,
)
from apps.backend.repositories.job_failure import customer_of_job
from apps.backend.repositories.ports import RepositoryError
from packages.contracts import JobStatus

_SETTLED = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})


class DynamoDbJobCompletionRecorder:
    def __init__(self, table: DynamoTable) -> None:
        if table is None:
            raise TypeError("table is required")
        self._table = table
        self._jobs = DynamoDbJobRepository(table)

    def complete(self, job_id: str, *, expected_revision: int) -> bool:
        """Job을 `COMPLETED`로 바꾼다. 찾지 못했거나, 이미 끝났거나, task가 오래됐으면 False다."""
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id must be a non-empty string")
        customer_id = customer_of_job(self._table, job_id)
        if customer_id is None:
            return False
        job = self._jobs.get_job(customer_id, job_id)
        if job is None or job.status in _SETTLED or job.revision != expected_revision:
            return False
        running = job
        if job.status is not JobStatus.RUNNING:
            running = transition_job(job, expected_revision=job.revision, status=JobStatus.RUNNING)
        completed = transition_job(
            running, expected_revision=running.revision, status=JobStatus.COMPLETED
        )
        try:
            self._table.put_item(
                Item=_item_from_job(completed),
                ConditionExpression="#revision = :expected_revision",
                ExpressionAttributeNames={"#revision": "revision"},
                ExpressionAttributeValues={":expected_revision": job.revision},
            )
        except Exception as error:
            if _provider_error_code(error) == "ConditionalCheckFailedException":
                return False  # 동시에 다른 쪽이 먼저 바꿨다. 그쪽 상태가 정본이다.
            raise RepositoryError("job completion write failed") from None
        return True
