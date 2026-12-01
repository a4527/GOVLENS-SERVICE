"""The account-level read adapter projects absence as a value and empties only refused sections.

F-09가 고정하는 것:

1. **부재는 위반의 근거다.** trail·detector·비밀번호 정책이 없으면 0/false 값이 실린다 — 근거
   부족이 아니라 FAIL이다. 그렇지 않으면 아무것도 켜지 않은 계정이 "판정 불가"로 남는다.
2. **권한 거부는 그 절만 비운다.** 이전 onboarding 스택의 Role에는 새 권한이 없다. 절 하나 때문에
   계정 전체를 실패로 만들면 읽을 수 있었던 사실까지 잃는다.
3. **모르는 것을 0으로 쓰지 않는다.** 상태를 읽을 수 없는 trail·키가 있으면 그 절을 비운다.
"""

import unittest

from agent.runtime import (
    ACCOUNT_RESOURCE_TYPE,
    AssumeRoleAccountResourceTool,
    AwsResourceNotFoundError,
    AwsResourceToolError,
)
from apps.backend.assessment.deterministic import decidable_bindings_for, decide
from apps.backend.policy.control_catalog import MVP_CONTROL_CATALOG
from packages.contracts import AwsResourceOperation, AwsResourceQuery, EvaluationStatus

CUSTOMER = "cust-001"
ACCOUNT = "123456789012"


class ClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class Sts:
    def assume_role(self, **_kwargs):
        return {
            "Credentials": {
                "AccessKeyId": "a",
                "SecretAccessKey": "s",
                "SessionToken": "t",
                "Expiration": 4_102_444_800,
            }
        }


class Iam:
    def __init__(self, *, mfa=1, keys=0, policy=None, policy_error=None, summary_error=None):
        self.mfa, self.keys, self.policy = mfa, keys, policy
        self.policy_error, self.summary_error = policy_error, summary_error

    def get_account_summary(self, **_kwargs):
        if self.summary_error:
            raise ClientError(self.summary_error)
        return {
            "SummaryMap": {"AccountMFAEnabled": self.mfa, "AccountAccessKeysPresent": self.keys}
        }

    def get_account_password_policy(self, **_kwargs):
        if self.policy_error:
            raise ClientError(self.policy_error)
        return {"PasswordPolicy": self.policy if self.policy is not None else STRONG_POLICY}


class CloudTrail:
    def __init__(self, trails=(), statuses=None):
        self.trails, self.statuses = list(trails), statuses or {}

    def describe_trails(self, **_kwargs):
        return {"trailList": self.trails}

    def get_trail_status(self, *, Name):
        status = self.statuses.get(Name)
        if isinstance(status, str):
            raise ClientError(status)
        return {"IsLogging": bool(status)}


class GuardDuty:
    def __init__(self, detectors=None, error=None):
        self.detectors, self.error = detectors or {}, error

    def list_detectors(self, **_kwargs):
        if self.error:
            raise ClientError(self.error)
        return {"DetectorIds": list(self.detectors)}

    def get_detector(self, *, DetectorId):
        return {"Status": self.detectors[DetectorId]}


class Inspector:
    def __init__(self, status="ENABLED"):
        self.status = status

    def batch_get_account_status(self, **_kwargs):
        return {"accounts": [{"accountId": ACCOUNT, "state": {"status": self.status}}]}


class Kms:
    def __init__(self, keys=None, rotation=None, denied=()):
        self.keys, self.rotation, self.denied = keys or {}, rotation or {}, set(denied)

    def list_keys(self, **_kwargs):
        return {"Keys": [{"KeyId": key} for key in self.keys]}

    def describe_key(self, *, KeyId):
        if KeyId in self.denied:
            raise ClientError("AccessDeniedException")
        return {"KeyMetadata": self.keys[KeyId]}

    def get_key_rotation_status(self, *, KeyId):
        return {"KeyRotationEnabled": self.rotation.get(KeyId, False)}


def _tool(*, iam=None, cloudtrail=None, guardduty=None, inspector=None, kms=None):
    return AssumeRoleAccountResourceTool(
        customer_id=CUSTOMER,
        aws_account_id=ACCOUNT,
        role_arn=f"arn:aws:iam::{ACCOUNT}:role/read",
        sts=Sts(),
        iam_client_factory=lambda _c: iam or Iam(),
        cloudtrail_client_factory=lambda _c: cloudtrail or CloudTrail(),
        guardduty_client_factory=lambda _c: guardduty or GuardDuty(),
        inspector2_client_factory=lambda _c: inspector or Inspector(),
        kms_client_factory=lambda _c: kms or Kms(),
    )


def _read(tool, resource_id=ACCOUNT):
    return tool.read_resource(
        AwsResourceQuery(
            customer_id=CUSTOMER,
            aws_account_id=ACCOUNT,
            operation=AwsResourceOperation.READ_RESOURCE,
            resource_type=ACCOUNT_RESOURCE_TYPE,
            resource_id=resource_id,
        )
    ).attributes


def _status(control_key: str, attributes) -> EvaluationStatus:
    control = MVP_CONTROL_CATALOG.control(control_key)
    assert control is not None
    bindings = decidable_bindings_for(
        control, control.baseline_required_evidence, resource_type=ACCOUNT_RESOURCE_TYPE
    )
    return decide(bindings, {"attributes": attributes}).status


TRAIL = "arn:aws:cloudtrail:us-east-1:123456789012:trail/main"
STRONG_POLICY = {
    "MinimumPasswordLength": 12,
    "RequireUppercaseCharacters": True,
    "RequireLowercaseCharacters": True,
    "RequireNumbers": True,
    "RequireSymbols": True,
}


class AbsenceIsAValueTest(unittest.TestCase):
    def test_an_account_with_nothing_turned_on_fails_every_control(self) -> None:
        attributes = _read(
            _tool(
                iam=Iam(mfa=0, keys=1, policy_error="NoSuchEntity"),
                inspector=Inspector("DISABLED"),
            )
        )
        self.assertFalse(attributes["iam"]["password_policy"]["present"])
        self.assertEqual(attributes["cloudtrail"]["multi_region_logging_trail_count"], 0)
        self.assertEqual(attributes["guardduty"]["enabled_detector_count"], 0)
        for control in (
            "IAM_ROOT_MFA",
            "IAM_ROOT_NO_ACCESS_KEYS",
            "IAM_PASSWORD_POLICY",
            "CLOUDTRAIL_ENABLED",
            "GUARDDUTY_ENABLED",
            "INSPECTOR_ENABLED",
        ):
            with self.subTest(control=control):
                self.assertIs(_status(control, attributes), EvaluationStatus.FAIL)
        # 고객 관리 키가 없으면 교체할 키도 없다.
        self.assertIs(_status("KMS_CMK_ROTATION", attributes), EvaluationStatus.PASS)

    def test_a_configured_account_passes_every_control(self) -> None:
        attributes = _read(
            _tool(
                iam=Iam(policy=STRONG_POLICY),
                cloudtrail=CloudTrail(
                    [
                        {
                            "TrailARN": TRAIL,
                            "IsMultiRegionTrail": True,
                            "LogFileValidationEnabled": True,
                        }
                    ],
                    {TRAIL: True},
                ),
                guardduty=GuardDuty({"d1": "ENABLED"}),
                kms=Kms({"k1": {"KeyManager": "CUSTOMER", "KeyState": "Enabled"}}, {"k1": True}),
            )
        )
        for control in (
            "IAM_ROOT_MFA",
            "IAM_ROOT_NO_ACCESS_KEYS",
            "IAM_PASSWORD_POLICY",
            "CLOUDTRAIL_ENABLED",
            "GUARDDUTY_ENABLED",
            "INSPECTOR_ENABLED",
            "KMS_CMK_ROTATION",
        ):
            with self.subTest(control=control):
                self.assertIs(_status(control, attributes), EvaluationStatus.PASS)

    def test_a_short_or_simple_password_policy_fails(self) -> None:
        for change in ({"MinimumPasswordLength": 7}, {"RequireSymbols": False}):
            with self.subTest(change=change):
                attributes = _read(_tool(iam=Iam(policy={**STRONG_POLICY, **change})))
                self.assertIs(_status("IAM_PASSWORD_POLICY", attributes), EvaluationStatus.FAIL)

    def test_a_single_region_or_stopped_or_unvalidated_trail_does_not_count(self) -> None:
        single = {"TrailARN": TRAIL, "IsMultiRegionTrail": False, "LogFileValidationEnabled": True}
        unvalidated = {**single, "IsMultiRegionTrail": True, "LogFileValidationEnabled": False}
        for trails, statuses in (([single], {TRAIL: True}), ([unvalidated], {TRAIL: True})):
            with self.subTest(trail=trails[0]):
                attributes = _read(_tool(cloudtrail=CloudTrail(trails, statuses)))
                self.assertIs(_status("CLOUDTRAIL_ENABLED", attributes), EvaluationStatus.FAIL)
        stopped = {**unvalidated, "LogFileValidationEnabled": True}
        attributes = _read(_tool(cloudtrail=CloudTrail([stopped], {TRAIL: False})))
        self.assertEqual(attributes["cloudtrail"]["multi_region_logging_trail_count"], 0)

    def test_only_enabled_symmetric_customer_keys_are_asked_about_rotation(self) -> None:
        keys = {
            "aws": {"KeyManager": "AWS", "KeyState": "Enabled"},
            "off": {"KeyManager": "CUSTOMER", "KeyState": "Disabled"},
            "rsa": {"KeyManager": "CUSTOMER", "KeyState": "Enabled", "KeySpec": "RSA_2048"},
            "byok": {"KeyManager": "CUSTOMER", "KeyState": "Enabled", "Origin": "EXTERNAL"},
            "cmk": {"KeyManager": "CUSTOMER", "KeyState": "Enabled"},
        }
        attributes = _read(_tool(kms=Kms(keys, {"cmk": False})))
        self.assertEqual(
            attributes["kms"],
            {"customer_key_count": 1, "customer_keys_without_rotation_count": 1},
        )
        self.assertIs(_status("KMS_CMK_ROTATION", attributes), EvaluationStatus.FAIL)


class RefusedSectionsTest(unittest.TestCase):
    def test_a_refused_service_empties_only_its_section(self) -> None:
        attributes = _read(
            _tool(
                iam=Iam(summary_error="AccessDenied"),
                guardduty=GuardDuty(error="AccessDeniedException"),
            )
        )
        self.assertNotIn("iam", attributes)
        self.assertNotIn("guardduty", attributes)
        self.assertIn("cloudtrail", attributes)
        self.assertIn("inspector", attributes)

    def test_an_unreadable_trail_is_not_written_down_as_no_trail(self) -> None:
        trail = {"TrailARN": TRAIL, "IsMultiRegionTrail": True, "LogFileValidationEnabled": True}
        attributes = _read(_tool(cloudtrail=CloudTrail([trail], {TRAIL: "AccessDeniedException"})))
        self.assertNotIn("cloudtrail", attributes)

    def test_a_key_whose_policy_refuses_the_read_empties_the_kms_section(self) -> None:
        keys = {"cmk": {"KeyManager": "CUSTOMER", "KeyState": "Enabled"}, "locked": {}}
        attributes = _read(_tool(kms=Kms(keys, {"cmk": True}, denied={"locked"})))
        self.assertNotIn("kms", attributes)

    def test_any_other_error_is_a_read_failure(self) -> None:
        with self.assertRaisesRegex(AwsResourceToolError, "IAM summary read failed"):
            _read(_tool(iam=Iam(summary_error="ServiceFailure")))


class ScopeTest(unittest.TestCase):
    def test_only_the_role_account_is_a_coordinate(self) -> None:
        with self.assertRaises(AwsResourceNotFoundError):
            _read(_tool(), resource_id="999999999999")

    def test_listing_returns_the_one_account_view(self) -> None:
        views = _tool().list_resources(
            AwsResourceQuery(
                customer_id=CUSTOMER,
                aws_account_id=ACCOUNT,
                operation=AwsResourceOperation.LIST_RESOURCES,
                resource_type=ACCOUNT_RESOURCE_TYPE,
            )
        )
        self.assertEqual([view.resource_id for view in views], [ACCOUNT])


class AuroraMultiAzTest(unittest.TestCase):
    def test_aurora_instances_do_not_carry_multi_az(self) -> None:
        """Aurora 인스턴스의 `MultiAZ`는 항상 false다. 실으면 다중 AZ 클러스터가 FAIL이 된다."""
        from agent.runtime.assume_role_rds_resource_tool import _attributes

        aurora = _attributes(
            {"DBInstanceIdentifier": "a", "Engine": "aurora-mysql", "MultiAZ": False}, {}
        )
        mysql = _attributes({"DBInstanceIdentifier": "m", "Engine": "mysql", "MultiAZ": False}, {})
        self.assertNotIn("MultiAZ", aurora["db_instance"])
        self.assertIs(mysql["db_instance"]["MultiAZ"], False)


if __name__ == "__main__":
    unittest.main()
