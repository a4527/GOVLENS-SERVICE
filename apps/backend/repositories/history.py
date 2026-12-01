"""Rediscover existing records via customer-scoped base table queries."""

from collections.abc import Mapping

from apps.backend.api.history import HistoryEntry, HistoryKind, HistoryPage
from apps.backend.repositories.cursors import decode_cursor, encode_cursor
from apps.backend.repositories.dynamodb import DynamoTable
from apps.backend.repositories.errors import StoredDataError

_FIELDS = {
    HistoryKind.ASSESSMENT: (
        "assessment_id",
        "repository_id",
        "policy_profile_id",
        "phase",
        "source_assessment_id",
        "started_at",
    ),
    HistoryKind.REMEDIATION: ("remediation_id", "finding_id", "status", "decided_at"),
    HistoryKind.DEPLOYMENT: (
        "deployment_id",
        "repository_id",
        "remediation_id",
        "source_assessment_id",
        "verification_assessment_id",
        "created_at",
    ),
}


class DynamoDbHistoryRepository:
    def __init__(self, table: DynamoTable) -> None:
        self._table = table

    def list_history(
        self, *, customer_id: str, kind: HistoryKind, limit: int, cursor: str | None
    ) -> HistoryPage:
        prefix = f"{kind.value}#"
        partition = f"CUSTOMER#{customer_id}"
        fields = _FIELDS[kind]
        names = {
            f"#f{i}": field
            for i, field in enumerate(("PK", "SK", "customer_id", "job_id", *fields))
        }
        arguments: dict[str, object] = {
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :prefix)",
            "FilterExpression": "entity_type = :entity_type",
            "ExpressionAttributeValues": {
                ":pk": partition,
                ":prefix": prefix,
                ":entity_type": kind.value,
            },
            "ProjectionExpression": ", ".join(names),
            "ExpressionAttributeNames": names,
            "ConsistentRead": True,
        }
        if (start := decode_cursor(cursor, customer_id, prefix)) is not None:
            arguments["ExclusiveStartKey"] = start
        response = self._table.query(**arguments)
        if not isinstance(response, Mapping) or not isinstance(
            items := response.get("Items"), list
        ):
            raise StoredDataError("history page is invalid")
        summaries = []
        for item in items[:limit]:
            record_id = item.get(fields[0]) if isinstance(item, Mapping) else None
            if (
                not isinstance(record_id, str)
                or not record_id
                or item.get("PK") != partition
                or item.get("SK") != prefix + record_id
                or item.get("customer_id") != customer_id
            ):
                raise StoredDataError("history record is outside scope")
            job_id = item.get("job_id")
            if job_id is not None and (not isinstance(job_id, str) or not job_id):
                raise StoredDataError("history record has an invalid job_id")
            summaries.append(
                HistoryEntry(record_id, job_id, {field: item.get(field) for field in fields})
            )
        # DynamoDB applies Limit before filtering, so one Assessment's child
        # results can otherwise force many empty API pages. DynamoDB still caps
        # the query at 1 MB. Resume after the last returned record if we trim it.
        last_key = response.get("LastEvaluatedKey")
        if len(items) > limit:
            last_key = {"PK": partition, "SK": prefix + summaries[-1].record_id}
        return HistoryPage(tuple(summaries), encode_cursor(last_key, customer_id, prefix))

    def get_assessment_evaluation_time(self, *, customer_id: str, assessment_id: str) -> str | None:
        response = self._table.query(
            KeyConditionExpression="PK = :pk AND begins_with(SK, :prefix)",
            ExpressionAttributeValues={
                ":pk": f"CUSTOMER#{customer_id}",
                ":prefix": f"ASSESSMENT#{assessment_id}#RESULT#",
            },
            ProjectionExpression="evaluated_at",
            Limit=1,
        )
        items = response.get("Items")
        if not items:
            return None
        timestamp = items[0].get("evaluated_at")
        return timestamp if isinstance(timestamp, str) else None
