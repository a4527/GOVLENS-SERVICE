"""Queue task 하나의 Job을 `FAILED`로 끝맺는다.

Queue payload에는 `job_id`만 있다. GSI1(`JOB#{job_id}` → `CUSTOMER#…`)로 customer를 찾고, 그
customer partition의 Job을 lifecycle 전이로 `FAILED`로 바꾼다. 이미 끝난 Job(`COMPLETED`·
`FAILED`·`CANCELLED`)은 뒤집지 않는다. Job revision이 task의 `expected_revision`과 다르면 task가
오래된 것이므로 손대지 않는다 — 다음 단계로 넘어간 Job을 지난 task의 실패로 끝내면 안 된다.
"""

from __future__ import annotations

from collections.abc import Mapping

from apps.backend.jobs.lifecycle import transition_job
from apps.backend.repositories.dynamodb import DynamoDbJobRepository, DynamoTable
from apps.backend.repositories.ports import RepositoryError
from packages.contracts import ApiError, JobStatus

_SETTLED = frozenset({JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED})


class DynamoDbJobFailureRecorder:
    def __init__(self, table: DynamoTable) -> None:
        if table is None:
            raise TypeError("table is required")
        self._table = table
        self._jobs = DynamoDbJobRepository(table)

    def fail(self, job_id: str, *, expected_revision: int, code: str, reason: str) -> bool:
        """Job을 `FAILED`로 바꾼다. 찾지 못했거나, 이미 끝났거나, task가 오래됐으면 False다."""
        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("job_id must be a non-empty string")
        customer_id = customer_of_job(self._table, job_id)
        if customer_id is None:
            return False
        job = self._jobs.get_job(customer_id, job_id)
        if job is None or job.status in _SETTLED or job.revision != expected_revision:
            return False
        failed = transition_job(
            job,
            expected_revision=job.revision,
            status=JobStatus.FAILED,
            error=ApiError(code=code, message=reason[:200] or code),
        )
        self._jobs.update_job(failed, expected_revision=job.revision)
        return True


def customer_of_job(table: DynamoTable, job_id: str) -> str | None:
    """GSI1(`JOB#{job_id}` → `CUSTOMER#…`)로 Job의 customer를 찾는다. 없거나 모호하면 None."""
    try:
        response = table.query(
            IndexName="GSI1",
            KeyConditionExpression="GSI1PK = :job_id",
            ExpressionAttributeValues={":job_id": f"JOB#{job_id}"},
            Limit=2,
        )
    except Exception:
        raise RepositoryError("job lookup failed") from None
    items = response.get("Items", [])
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], Mapping):
        return None
    customer_id = items[0].get("customer_id")
    if items[0].get("job_id") != job_id or not isinstance(customer_id, str) or not customer_id:
        return None
    return customer_id
