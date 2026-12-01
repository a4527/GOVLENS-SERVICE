"""Code-only, read-only account-level implementation of the AWS Resource Tool port (F-09).

ISMS-P의 기술 통제 일부는 리소스가 아니라 **계정**에 대한 사실이다 — root MFA, 비밀번호 정책,
CloudTrail, GuardDuty, Inspector, 고객 관리 KMS 키의 교체. 리소스 유형별 adapter로는 이것을 말할
수 없다: trail이 하나도 없는 계정은 평가할 trail 좌표가 없어 "아무 문제 없음"처럼 보인다. 그래서
계정 하나를 좌표 하나(`resource_id` = AWS 계정 ID)로 읽고, 부재를 **값**으로 투영한다 —
`multi_region_logging_trail_count: 0`은 근거 부족이 아니라 위반의 근거다.

**부분 실패는 그 절만 비운다.** 이 adapter는 다섯 서비스를 읽는다. 읽기 Role이 이 adapter보다
먼저 만들어진 고객은 새 권한이 없어 `AccessDenied`를 받는다. 그때 절 하나 때문에 계정 전체를
`EXECUTION_ERROR`로 만들면 읽을 수 있었던 사실까지 잃는다. 권한 거부(와 리전에서 지원하지 않는
서비스)는 그 절을 문서에서 빼고, Runtime의 근거 게이트가 그 절을 인용하는 Rule만
`INSUFFICIENT_EVIDENCE`로 남긴다. 그 밖의 오류는 지금처럼 읽기 실패다.

**리전.** GuardDuty·Inspector·KMS는 리전 단위다. 다른 adapter와 같이 Worker의 기본 리전 client를
쓰므로, 이 문서는 그 리전의 사실이다. CloudTrail은 다중 리전 trail만 세므로 리전과 무관하다.

필드는 allow-list다. 사용자 이름, 키 정책, trail의 S3 목적지는 근거가 아니므로 싣지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from time import time
from typing import Protocol

from agent.runtime.assume_role_session import AssumeRoleReadSession, error_code, paginate
from agent.runtime.aws_resource_tool import (
    AwsResourceNotFoundError,
    AwsResourceTool,
    AwsResourceToolError,
    AwsResourceView,
    require_read_operation,
    require_scope,
)
from packages.contracts import AwsResourceOperation, AwsResourceQuery

#: 계정 단위 기술 통제의 좌표 유형. AWS가 정의한 CloudFormation 유형이 아니다 — 이 제품이
#: 계정 하나의 보안 설정 묶음을 부르는 이름이며, `resource_id`는 AWS 계정 ID다.
ACCOUNT_RESOURCE_TYPE = "AWS::Account::SecurityPosture"

#: 권한이 없거나 그 리전에서 서비스를 쓸 수 없다는 뜻의 오류. 그 절만 비운다.
_SECTION_UNAVAILABLE_CODES = frozenset(
    {
        "AccessDenied",
        "AccessDeniedException",
        "UnauthorizedOperation",
        "UnrecognizedClientException",
        "SubscriptionRequiredException",
        "OptInRequired",
    }
)

#: `GetAccountSummary`의 `SummaryMap` 중 root 계정에 대한 두 값만.
_SUMMARY_FIELDS = ("AccountMFAEnabled", "AccountAccessKeysPresent")

#: 비밀번호 정책 필드와 정책이 없을 때의 값. 정책이 없으면 IAM은 길이 8 이상만 강제하고 복잡도는
#: 요구하지 않는다 — 그러나 "정책이 없다"는 사실이 정책을 수립하지 않았다는 근거이므로, 부재를
#: 강제값으로 바꾸지 않고 0/false로 투영해 기준을 충족하지 않는 값으로 남긴다.
_PASSWORD_POLICY_DEFAULTS: dict[str, object] = {
    "MinimumPasswordLength": 0,
    "RequireUppercaseCharacters": False,
    "RequireLowercaseCharacters": False,
    "RequireNumbers": False,
    "RequireSymbols": False,
}


class IamClient(Protocol):
    def get_account_summary(self, **kwargs: object) -> Mapping[str, object]: ...

    def get_account_password_policy(self, **kwargs: object) -> Mapping[str, object]: ...


class CloudTrailClient(Protocol):
    def describe_trails(self, **kwargs: object) -> Mapping[str, object]: ...

    def get_trail_status(self, **kwargs: object) -> Mapping[str, object]: ...


class GuardDutyClient(Protocol):
    def list_detectors(self, **kwargs: object) -> Mapping[str, object]: ...

    def get_detector(self, **kwargs: object) -> Mapping[str, object]: ...


class Inspector2Client(Protocol):
    def batch_get_account_status(self, **kwargs: object) -> Mapping[str, object]: ...


class KmsClient(Protocol):
    def list_keys(self, **kwargs: object) -> Mapping[str, object]: ...

    def describe_key(self, **kwargs: object) -> Mapping[str, object]: ...

    def get_key_rotation_status(self, **kwargs: object) -> Mapping[str, object]: ...


class _SectionUnavailable(Exception):
    """내부 신호: 이 절은 권한·지원 범위 밖이라 문서에서 뺀다."""


class AssumeRoleAccountResourceTool(AwsResourceTool):
    """Read one account's security posture through one approved Role ARN; no mutation API."""

    def __init__(
        self,
        *,
        customer_id: str,
        aws_account_id: str,
        role_arn: str,
        sts: object,
        iam_client_factory: Callable[[Mapping[str, str]], IamClient],
        cloudtrail_client_factory: Callable[[Mapping[str, str]], CloudTrailClient],
        guardduty_client_factory: Callable[[Mapping[str, str]], GuardDutyClient],
        inspector2_client_factory: Callable[[Mapping[str, str]], Inspector2Client],
        kms_client_factory: Callable[[Mapping[str, str]], KmsClient],
        clock: Callable[[], float] = time,
    ) -> None:
        for name, value in (("customer_id", customer_id), ("aws_account_id", aws_account_id)):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        factories = (
            iam_client_factory,
            cloudtrail_client_factory,
            guardduty_client_factory,
            inspector2_client_factory,
            kms_client_factory,
        )
        if not all(callable(factory) for factory in factories):
            raise TypeError("every account client factory is required")
        self._customer_id, self._aws_account_id = customer_id, aws_account_id
        self._iam_client_factory = iam_client_factory
        self._cloudtrail_client_factory = cloudtrail_client_factory
        self._guardduty_client_factory = guardduty_client_factory
        self._inspector2_client_factory = inspector2_client_factory
        self._kms_client_factory = kms_client_factory
        self._session = AssumeRoleReadSession(role_arn=role_arn, sts=sts, clock=clock)

    def read_resource(self, query: AwsResourceQuery) -> AwsResourceView:
        query = require_read_operation(query, AwsResourceOperation.READ_RESOURCE)
        require_scope(query, customer_id=self._customer_id, aws_account_id=self._aws_account_id)
        _require_account(query)
        if query.resource_id != self._aws_account_id:
            # 좌표는 이 Role이 속한 계정 하나뿐이다. 다른 계정 ID는 읽을 수 없는 대상이다.
            raise AwsResourceNotFoundError("account posture is readable only for the role account")
        return self._view(query.resource_type)

    def list_resources(self, query: AwsResourceQuery) -> Sequence[AwsResourceView]:
        query = require_read_operation(query, AwsResourceOperation.LIST_RESOURCES)
        require_scope(query, customer_id=self._customer_id, aws_account_id=self._aws_account_id)
        _require_account(query)
        return (self._view(query.resource_type),)

    def _view(self, resource_type: str) -> AwsResourceView:
        credentials = self._session.credentials()
        attributes: dict[str, object] = {}
        for name, read in (
            ("iam", lambda: _iam(self._iam_client_factory(credentials))),
            ("cloudtrail", lambda: _cloudtrail(self._cloudtrail_client_factory(credentials))),
            ("guardduty", lambda: _guardduty(self._guardduty_client_factory(credentials))),
            ("inspector", lambda: _inspector(self._inspector2_client_factory(credentials))),
            ("kms", lambda: _kms(self._kms_client_factory(credentials))),
        ):
            try:
                attributes[name] = read()
            except _SectionUnavailable:
                continue
        return AwsResourceView(
            aws_account_id=self._aws_account_id,
            resource_type=resource_type,
            resource_id=self._aws_account_id,
            attributes=attributes,
        )


def _call(label: str, call: Callable[[], Mapping[str, object]]) -> Mapping[str, object]:
    """Run one read; a permission/availability refusal empties the section, anything else
    is a read failure. 고객 값은 오류 메시지에 싣지 않는다."""
    try:
        response = call()
    except AwsResourceToolError:
        raise
    except Exception as error:
        if error_code(error) in _SECTION_UNAVAILABLE_CODES:
            raise _SectionUnavailable from None
        raise AwsResourceToolError(f"account {label} read failed") from None
    if not isinstance(response, Mapping):
        raise AwsResourceToolError(f"account {label} response is invalid")
    return response


def _iam(iam: IamClient) -> dict[str, object]:
    summary_map = _call("IAM summary", iam.get_account_summary).get("SummaryMap")
    if not isinstance(summary_map, Mapping):
        raise AwsResourceToolError("account IAM summary response is invalid")
    summary: dict[str, object] = {}
    for field in _SUMMARY_FIELDS:
        value = summary_map.get(field)
        if isinstance(value, bool) or not isinstance(value, int):
            raise AwsResourceToolError("account IAM summary response is invalid")
        summary[field] = value
    return {"summary": summary, "password_policy": _password_policy(iam)}


def _password_policy(iam: IamClient) -> dict[str, object]:
    try:
        response = iam.get_account_password_policy()
    except Exception as error:
        code = error_code(error)
        if code == "NoSuchEntity":
            return {"present": False, **_PASSWORD_POLICY_DEFAULTS}
        if code in _SECTION_UNAVAILABLE_CODES:
            raise _SectionUnavailable from None
        raise AwsResourceToolError("account IAM password policy read failed") from None
    policy = response.get("PasswordPolicy") if isinstance(response, Mapping) else None
    if not isinstance(policy, Mapping):
        raise AwsResourceToolError("account IAM password policy response is invalid")
    projected: dict[str, object] = {"present": True}
    for field, absent in _PASSWORD_POLICY_DEFAULTS.items():
        value = policy.get(field, absent)
        if type(value) is not type(absent):
            raise AwsResourceToolError("account IAM password policy response is invalid")
        projected[field] = value
    return projected


def _cloudtrail(cloudtrail: CloudTrailClient) -> dict[str, object]:
    """Count multi-region trails that are logging, and those that also validate log files.

    shadow trail(다른 리전에 홈이 있는 다중 리전 trail)도 이 계정의 기록을 남기므로 센다. 상태를
    읽을 수 없는 trail이 있으면 그 trail이 기준을 충족하는지 모르므로, 충족 trail을 하나도 찾지
    못한 경우에는 절 전체를 비운다 — 0을 적으면 모르는 것을 위반이라고 말하게 된다.
    """
    trails = _call(
        "CloudTrail trails", lambda: cloudtrail.describe_trails(includeShadowTrails=True)
    ).get("trailList")
    if not isinstance(trails, list):
        raise AwsResourceToolError("account CloudTrail trails response is invalid")
    logging_count = 0
    validated_count = 0
    unknown = 0
    for trail in trails:
        if not isinstance(trail, Mapping) or trail.get("IsMultiRegionTrail") is not True:
            continue
        arn = trail.get("TrailARN")
        if not isinstance(arn, str) or not arn:
            raise AwsResourceToolError("account CloudTrail trails response is invalid")
        try:
            status = _call(
                "CloudTrail status", lambda arn=arn: cloudtrail.get_trail_status(Name=arn)
            )
        except (_SectionUnavailable, AwsResourceToolError):
            unknown += 1
            continue
        if status.get("IsLogging") is not True:
            continue
        logging_count += 1
        if trail.get("LogFileValidationEnabled") is True:
            validated_count += 1
    if unknown and validated_count == 0:
        raise _SectionUnavailable
    return {
        "multi_region_logging_trail_count": logging_count,
        "validated_multi_region_logging_trail_count": validated_count,
    }


def _guardduty(guardduty: GuardDutyClient) -> dict[str, object]:
    detector_ids = _list("GuardDuty detectors", guardduty.list_detectors, items_key="DetectorIds")
    enabled = 0
    for detector_id in detector_ids:
        if not isinstance(detector_id, str) or not detector_id:
            raise AwsResourceToolError("account GuardDuty detectors response is invalid")
        detector = _call(
            "GuardDuty detector",
            lambda detector_id=detector_id: guardduty.get_detector(DetectorId=detector_id),
        )
        if detector.get("Status") == "ENABLED":
            enabled += 1
    return {"enabled_detector_count": enabled}


def _inspector(inspector: Inspector2Client) -> dict[str, object]:
    accounts = _call("Inspector status", inspector.batch_get_account_status).get("accounts")
    if not isinstance(accounts, list) or len(accounts) != 1:
        raise AwsResourceToolError("account Inspector status response is invalid")
    state = accounts[0].get("state") if isinstance(accounts[0], Mapping) else None
    status = state.get("status") if isinstance(state, Mapping) else None
    if not isinstance(status, str) or not status:
        raise AwsResourceToolError("account Inspector status response is invalid")
    return {"status": status}


def _kms(kms: KmsClient) -> dict[str, object]:
    """Count enabled, symmetric, customer-managed keys and those without automatic rotation.

    AWS 관리 키는 AWS가 교체하므로 세지 않는다. 자동 교체는 KMS가 만든 대칭 키에만 있으므로
    비대칭·HMAC·외부(BYOK)·CloudHSM 키도 세지 않는다 — 그 키에 "교체 꺼짐"을 묻는 것은 다른
    물음이다. 키 정책이 이 Role의 읽기를 막은 키가 하나라도 있으면 그 키의 상태를 모르므로 절 전체를
    비운다.
    """
    try:
        keys = paginate(kms.list_keys, items_key="Keys", token_argument="Marker")
    except AwsResourceToolError:
        raise
    except Exception as error:
        if error_code(error) in _SECTION_UNAVAILABLE_CODES:
            raise _SectionUnavailable from None
        raise AwsResourceToolError("account KMS key list read failed") from None
    customer_keys = 0
    without_rotation = 0
    for key in keys:
        key_id = key.get("KeyId")
        if not isinstance(key_id, str) or not key_id:
            raise AwsResourceToolError("account KMS key list response is invalid")
        metadata = _call("KMS key", lambda key_id=key_id: kms.describe_key(KeyId=key_id)).get(
            "KeyMetadata"
        )
        if not isinstance(metadata, Mapping):
            raise AwsResourceToolError("account KMS key response is invalid")
        if not (
            metadata.get("KeyManager") == "CUSTOMER"
            and metadata.get("KeyState") == "Enabled"
            and metadata.get("KeySpec", "SYMMETRIC_DEFAULT") == "SYMMETRIC_DEFAULT"
            and metadata.get("Origin", "AWS_KMS") == "AWS_KMS"
        ):
            continue
        customer_keys += 1
        rotation = _call(
            "KMS rotation", lambda key_id=key_id: kms.get_key_rotation_status(KeyId=key_id)
        ).get("KeyRotationEnabled")
        if not isinstance(rotation, bool):
            raise AwsResourceToolError("account KMS rotation response is invalid")
        if not rotation:
            without_rotation += 1
    return {
        "customer_key_count": customer_keys,
        "customer_keys_without_rotation_count": without_rotation,
    }


def _list(label: str, call: Callable[..., Mapping[str, object]], *, items_key: str) -> list[object]:
    """Follow `NextToken` for a list API whose items are plain strings."""
    items: list[object] = []
    token: str | None = None
    for _ in range(200):
        response = _call(label, (lambda token=token: call(NextToken=token)) if token else call)
        page = response.get(items_key)
        if not isinstance(page, list):
            raise AwsResourceToolError(f"account {label} response is invalid")
        items.extend(page)
        next_token = response.get("NextToken")
        if not isinstance(next_token, str) or not next_token:
            return items
        token = next_token
    raise AwsResourceToolError(f"account {label} exceeded the maximum number of pages")


def _require_account(query: AwsResourceQuery) -> None:
    if query.resource_type != ACCOUNT_RESOURCE_TYPE:
        raise AwsResourceToolError(f"account adapter supports only {ACCOUNT_RESOURCE_TYPE}")
