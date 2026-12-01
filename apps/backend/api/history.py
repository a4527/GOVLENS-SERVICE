"""Customer-scoped Assessment, Remediation, and Deployment history."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from apps.backend.api.pagination import page_cursor, page_limit
from apps.backend.auth import Action, AuthorizationDenied, Principal, authorize
from apps.backend.jobs.access import authorize_job_read
from apps.backend.jobs.errors import RequestValidationError
from apps.backend.repositories.ports import JobRepository


class HistoryKind(StrEnum):
    ASSESSMENT = "ASSESSMENT"
    REMEDIATION = "REMEDIATION"
    DEPLOYMENT = "DEPLOYMENT"


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    record_id: str
    job_id: str | None
    summary: dict[str, object]


@dataclass(frozen=True, slots=True)
class HistoryPage:
    entries: tuple[HistoryEntry, ...]
    next_cursor: str | None


class HistoryReader(Protocol):
    def list_history(
        self,
        *,
        customer_id: str,
        kind: HistoryKind,
        limit: int,
        cursor: str | None,
    ) -> HistoryPage: ...

    def get_assessment_evaluation_time(
        self, *, customer_id: str, assessment_id: str
    ) -> str | None: ...


class HistoryApiService:
    def __init__(self, reader: HistoryReader, *, jobs: JobRepository) -> None:
        self._reader = reader
        self._jobs = jobs

    def list_history(
        self, principal: Principal, kind: HistoryKind, query: object
    ) -> dict[str, object]:
        authorize(principal, Action.READ_JOB)
        if query is None:
            query = {}
        if not isinstance(query, Mapping) or set(query) - {"limit", "cursor"}:
            raise RequestValidationError("history query is invalid")
        page = self._reader.list_history(
            customer_id=principal.customer_id,
            kind=kind,
            limit=page_limit(query.get("limit")),
            cursor=page_cursor(query.get("cursor")),
        )

        items = []
        for entry in page.entries:
            if not self._can_read(principal, kind, entry):
                continue
            summary = entry.summary
            if kind is HistoryKind.ASSESSMENT and summary.get("started_at") is None:
                summary = {
                    **summary,
                    "evaluated_at": self._reader.get_assessment_evaluation_time(
                        customer_id=principal.customer_id, assessment_id=entry.record_id
                    ),
                }
            items.append(summary)
        return {"items": items, "next_cursor": page.next_cursor}

    def _can_read(self, principal: Principal, kind: HistoryKind, entry: HistoryEntry) -> bool:
        # Match each existing detail route: Deployments and jobless Remediations
        # are customer-scoped, while other records also check Job ownership.
        if kind is HistoryKind.DEPLOYMENT:
            return True
        if entry.job_id is None:
            return kind is HistoryKind.REMEDIATION
        job = self._jobs.get_job(principal.customer_id, entry.job_id)
        if job is None or getattr(job, f"{kind.value.lower()}_id") != entry.record_id:
            return False
        try:
            authorize_job_read(principal, job)
        except AuthorizationDenied:
            return False
        return True
