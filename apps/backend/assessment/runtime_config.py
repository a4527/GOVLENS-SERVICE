"""Fail-closed, customer-scoped configuration for the live assessment worker path.

This deployment JSON maps an approved customer/repository pair to one Git revision — a
pinned `commit_sha`, or a `branch` whose HEAD is read when each Assessment starts (ADR-0027) —
the AWS resources that may be evaluated, and secret *references*. Secret values are read only by
the Worker; callers cannot supply them through the public API.

**Policy Profile은 여기 없다.** 두 경계는 다른 질문에 답한다.

    Runtime configuration — 이 고객이 어떤 Repository와 AWS Resource를 읽을 수 있는가
    DynamoDB Policy Catalog — 이 고객이 어떤 게시된 Policy Profile을 쓸 수 있는가

Profile을 배포 JSON key에 넣으면, 고객이 정책을 승인·게시할 때마다 인프라 배포가 필요해진다 —
"업로드한 정책이 승인 직후 평가에 쓰인다"는 목표와 정면으로 충돌한다. 사용 가능한 Profile은
Catalog가 정하고, 어떤 판본을 쓸지는 Assessment 생성 시점에 고정한다.

The evaluated resources are an approved list, not a customer-supplied selector. An
Assessment may name which of them it is about, but it can never introduce a resource the
deployment was not configured for.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass

from agent.runtime.assume_role_account_resource_tool import ACCOUNT_RESOURCE_TYPE
from agent.runtime.github_tool import (
    require_git_branch_name,
    require_github_repository_full_name,
)
from apps.backend.assessment.actual import SUPPORTED_ACTUAL_RESOURCE_TYPES

#: The legacy single-S3 field. A deployment configured before the resource expansion keeps
#: working: the bucket becomes the one approved `AWS::S3::Bucket` resource.
_LEGACY_S3_FIELD = "s3_bucket_id"
_S3_RESOURCE_TYPE = "AWS::S3::Bucket"


class AssessmentRuntimeConfigurationError(ValueError):
    """Live assessment configuration is absent, malformed, or outside approved scope."""


@dataclass(frozen=True, slots=True, kw_only=True)
class AssessmentResource:
    """One AWS resource this deployment is approved to read and evaluate."""

    resource_type: str
    resource_id: str
    terraform_address: str | None = None

    def __post_init__(self) -> None:
        for name in ("resource_type", "resource_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.terraform_address is not None and (
            not isinstance(self.terraform_address, str)
            or re.fullmatch(r"aws_[a-z0-9_]+\.[A-Za-z_][A-Za-z0-9_-]*", self.terraform_address)
            is None
        ):
            raise ValueError("terraform_address must be a root-module managed AWS resource address")
        if self.resource_type not in SUPPORTED_ACTUAL_RESOURCE_TYPES:
            # Configuring a type with no read adapter would produce an Assessment that
            # cannot read its own subject, which is not the same as a compliant resource.
            raise ValueError(f"resource_type {self.resource_type!r} has no Actual read adapter")


@dataclass(frozen=True, slots=True, kw_only=True)
class AssessmentTarget:
    customer_id: str
    repository_id: str
    #: 정확히 하나만 설정한다. `commit_sha`는 평가 대상 commit을 배포 시점에 고정하고, `branch`는
    #: Assessment를 시작할 때마다 그 branch의 HEAD를 읽는다(ADR-0027). 고정 commit은 코드가
    #: 고쳐져 main이 나아가도 옛 commit을 계속 읽어 같은 FAIL을 반복했다(2026-09-05 sandbox).
    commit_sha: str | None = None
    branch: str | None = None
    github_repository: str
    github_token_secret_id: str
    aws_account_id: str
    aws_read_role_arn: str
    resources: tuple[AssessmentResource, ...]

    def __post_init__(self) -> None:
        for name in (
            "customer_id",
            "repository_id",
            "github_repository",
            "github_token_secret_id",
            "aws_account_id",
            "aws_read_role_arn",
        ):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if (self.commit_sha is None) == (self.branch is None):
            raise ValueError("exactly one of commit_sha or branch must be set")
        if self.commit_sha is not None and (
            not isinstance(self.commit_sha, str)
            or re.fullmatch(r"[0-9a-f]{40}", self.commit_sha) is None
        ):
            raise ValueError("commit_sha must be a lowercase 40-character Git SHA")
        if self.branch is not None:
            require_git_branch_name(self.branch)
        require_github_repository_full_name(self.github_repository)
        if not self.resources or not all(
            isinstance(resource, AssessmentResource) for resource in self.resources
        ):
            raise ValueError("resources must contain AssessmentResource values")
        coordinates = {
            (resource.resource_type, resource.resource_id) for resource in self.resources
        }
        if len(coordinates) != len(self.resources):
            raise ValueError("approved resources must be unique")
        addresses = [
            resource.terraform_address
            for resource in self.resources
            if resource.terraform_address is not None
        ]
        if len(addresses) != len(set(addresses)):
            raise ValueError("approved Terraform addresses must be unique")
        if any(resource.resource_type == ACCOUNT_RESOURCE_TYPE for resource in self.resources):
            # 계정 좌표는 `aws_account_id`에서 만든다. 설정에도 적을 수 있으면 "어느 계정을
            # 읽는가"에 답이 둘이 되고, 다른 계정 ID를 적으면 Role 밖의 계정을 가리킨다.
            raise ValueError(f"{ACCOUNT_RESOURCE_TYPE} is derived from aws_account_id")

    @property
    def account_resource(self) -> AssessmentResource:
        """The account-level coordinate every target carries (F-09).

        계정 단위 기술 통제(root MFA, CloudTrail, GuardDuty…)는 리소스가 아니라 계정의 사실이다.
        배포 설정에 리소스로 적게 하면 빠뜨린 target에서 그 Rule들이 좌표 없이 조용히 사라진다 —
        trail이 없는 계정이 "평가할 것이 없음"으로 보인다. 그래서 모든 target이 자기 계정 좌표
        하나를 갖는다. Profile에 계정 Rule이 없으면 계획에서 빠질 뿐이다.
        """
        return AssessmentResource(
            resource_type=ACCOUNT_RESOURCE_TYPE, resource_id=self.aws_account_id
        )

    @property
    def assessed_resources(self) -> tuple[AssessmentResource, ...]:
        """The configured resources plus the account coordinate."""
        return (*self.resources, self.account_resource)

    @property
    def resource_types(self) -> tuple[str, ...]:
        """The resource types this target needs read adapters for, without duplicates."""
        ordered: list[str] = []
        for resource in self.assessed_resources:
            if resource.resource_type not in ordered:
                ordered.append(resource.resource_type)
        return tuple(ordered)

    def resolve_resource(self, selector: AssessmentResource | None = None) -> AssessmentResource:
        """Return the approved resource an Assessment names, or the only one if it names none.

        A selector that is outside the approved list is refused rather than read. The
        Assessment record is server-written, but it is not the approval boundary — this
        configuration is, and it is the only place the two coordinates are cross-checked.
        """
        if selector is None:
            if len(self.resources) != 1:
                raise AssessmentRuntimeConfigurationError(
                    "assessment must name the evaluated resource when several are approved"
                )
            return self.resources[0]
        if not isinstance(selector, AssessmentResource):
            raise TypeError("selector must be an AssessmentResource or None")
        for resource in self.resources:
            if (selector.resource_type, selector.resource_id) == (
                resource.resource_type,
                resource.resource_id,
            ):
                return resource
        raise AssessmentRuntimeConfigurationError("assessment resource is outside runtime scope")


class AssessmentRuntimeConfiguration:
    """Resolve one server-approved target without fallback defaults."""

    def __init__(self, targets: tuple[AssessmentTarget, ...]) -> None:
        if not targets or not all(isinstance(target, AssessmentTarget) for target in targets):
            raise ValueError("targets must contain AssessmentTarget values")
        self._targets = {(target.customer_id, target.repository_id): target for target in targets}
        if len(self._targets) != len(targets):
            raise ValueError("assessment target scope must be unique")

    @classmethod
    def from_json(cls, raw: object) -> AssessmentRuntimeConfiguration:
        if not isinstance(raw, str) or not raw.strip():
            raise AssessmentRuntimeConfigurationError(
                "assessment runtime configuration is required"
            )
        try:
            values = json.loads(raw)
        except json.JSONDecodeError as error:
            raise AssessmentRuntimeConfigurationError(
                "assessment runtime configuration is invalid JSON"
            ) from error
        if not isinstance(values, list):
            raise AssessmentRuntimeConfigurationError(
                "assessment runtime configuration must be a list"
            )
        try:
            return cls(tuple(_target(value) for value in values))
        except (TypeError, ValueError) as error:
            raise AssessmentRuntimeConfigurationError(
                "assessment runtime configuration is invalid"
            ) from error

    def resolve(self, *, customer_id: str, repository_id: str) -> AssessmentTarget:
        try:
            return self._targets[(customer_id, repository_id)]
        except KeyError:
            raise AssessmentRuntimeConfigurationError(
                "assessment selectors are outside runtime scope"
            ) from None


#: 평가 대상 revision을 정하는 두 필드. 정확히 하나만 온다 — 둘 다면 "어느 commit을 읽는가"에
#: 답이 두 개고, 둘 다 없으면 답이 없다.
_REVISION_FIELDS = frozenset({"commit_sha", "branch"})
_COMMON_FIELDS = frozenset(
    {
        "customer_id",
        "repository_id",
        "github_repository",
        "github_token_secret_id",
        "aws_account_id",
        "aws_read_role_arn",
    }
)


def _target(value: object) -> AssessmentTarget:
    if not isinstance(value, Mapping):
        raise TypeError("assessment target must be an object")
    provided = set(value)
    revision = provided & _REVISION_FIELDS
    if len(revision) != 1:
        raise ValueError("assessment target must declare exactly one of commit_sha or branch")
    rest = provided - revision
    # Exactly one of the two resource declarations, never both: a target that carries the
    # legacy bucket *and* a resource list has two answers to "what may be evaluated?".
    if rest == _COMMON_FIELDS | {_LEGACY_S3_FIELD}:
        resources = (
            AssessmentResource(
                resource_type=_S3_RESOURCE_TYPE, resource_id=value[_LEGACY_S3_FIELD]
            ),
        )
    elif rest == _COMMON_FIELDS | {"resources"}:
        resources = tuple(
            assessment_resource_from_mapping(entry)
            for entry in _resource_entries(value["resources"])
        )
    else:
        raise ValueError("assessment target fields are invalid")
    common = {name: value[name] for name in _COMMON_FIELDS | revision}
    return AssessmentTarget(**common, resources=resources)


def _resource_entries(value: object) -> list[object]:
    if not isinstance(value, list) or not value:
        raise ValueError("resources must be a non-empty list")
    return value


def assessment_resource_from_mapping(value: object) -> AssessmentResource:
    if (
        not isinstance(value, Mapping)
        or set(value) - {"resource_type", "resource_id", "terraform_address"}
        or not {"resource_type", "resource_id"} <= set(value)
    ):
        raise ValueError("assessment resource fields are invalid")
    return AssessmentResource(**dict(value))
