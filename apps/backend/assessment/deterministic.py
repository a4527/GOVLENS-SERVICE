"""Settle the Actual perspective from declared evidence when the criterion is a fact, not a judgment.

**왜.** 이 서비스는 ISMS-P 준비도 평가의 비용과 시간을 줄이기 위해 존재한다. 그런데 "네 플래그가
모두 켜져 있는가", "HTTP 리스너가 있는가" 같은 물음은 판단이 아니라 사실이다. 사실을 모델에게
물으면 세 가지를 한꺼번에 잃는다.

- **정확도.** 라이브 측정에서 status 오류 3건이 전부 이 부류였고, 셋 다 위반을 PASS로 본 false
  negative였다(부분 준수 Case 4건 중 2건 오답). 준법 제품에서 false negative는 "준비됐다"고 말해
  놓고 준비되지 않은 상태이므로 가장 나쁜 실패다.
- **점수.** 모델은 등급을 매기지 않았다 — 72회 평가에서 score는 0과 100뿐이었다. 반면 "선언된 네
  경로 중 둘이 충족" 같은 비율은 계산이므로 그대로 연속 점수가 된다.
- **비용과 지연.** 판정 하나가 Bedrock 왕복 하나다.

**무엇을 대체하지 않는가.** 이것은 두 번째 평가 엔진이 아니다. 같은 `AssessmentRunner` 뒤에서
같은 `EvaluationResult`를 만들고, 같은 Catalog·같은 Rule·같은 근거 문서를 쓴다. 술어가 선언되지
않은 capability는 지금처럼 모델이 판단한다(`ActualBedrockEvaluator`가 그대로 위임한다). 해석이
필요한 통제 — 조직 통제, "적절한 범위로 제한" 같은 문언 — 는 여전히 모델과 사람의 몫이다.

**점수 규칙.** status는 Rule 문언 그대로다: 선언된 술어를 **모두** 충족해야 PASS다. score는
status가 정한다(`score_for_status`, PASS 100 / FAIL 0). 충족한 관측치의 비율은 버리지 않고
`observed_satisfied`/`observed_total`로 결과에 싣는다 — 그것이 리포트와 조치가 실제로 쓰는
정보("네 플래그 중 `RestrictPublicBuckets` 하나가 꺼져 있다")다. 비율을 score로 쓰지 않는
이유는 분모가 리소스 개수이기 때문이다: 미암호화 볼륨 하나라는 같은 위험이 볼륨을 더 붙일수록
(1+1 → 50, 19+1 → 95) 준비도를 올렸고, 모델 FAIL(0)과 같은 평균에 들어가 같은 위반이 어느
엔진을 지나갔느냐에 따라 75점 차이로 기여했다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from apps.backend.policy.control_catalog import control_for_rule
from apps.backend.policy.evidence_paths import document_path_values
from packages.contracts import (
    DecisionSource,
    EvaluationPerspective,
    EvaluationResult,
    EvaluationStatus,
    EvidenceCapabilityBinding,
    EvidenceExpectation,
    GovernanceControl,
    GovernanceControlCatalog,
    ModelProfile,
    PolicyRule,
    ScoringMode,
    score_for_status,
)


class DeterministicAbstention(Exception):
    """The predicate cannot settle this value with certainty; the model must judge it.

    버킷 정책처럼 대부분의 모양은 사실로 답이 정해지지만 일부(조건이 붙은 와일드카드 Allow)는 해석이
    필요한 경우에 쓴다. 보류는 오류가 아니다 — 호출자는 이 좌표를 모델 경로로 보낸다.
    """


class DeterministicEvaluationError(ValueError):
    """Raised when a declared predicate cannot be applied to the document it names."""


@dataclass(frozen=True, slots=True, kw_only=True)
class _Observation:
    """One value the predicate judged, and whether it satisfied the criterion."""

    path: str
    satisfied: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class DeterministicVerdict:
    """The decided outcome, carrying enough to explain itself to a reviewer."""

    status: EvaluationStatus
    rationale: str
    #: 선언된 관측치 중 충족한 수와 전체 수. 부분 충족의 상세이지 점수가 아니다.
    observed_satisfied: int
    observed_total: int

    @property
    def is_pass(self) -> bool:
        return self.status is EvaluationStatus.PASS

    @property
    def score(self) -> float:
        """status가 정한 점수. 관측 비율이 아니다."""
        return score_for_status(self.status)


def decidable_bindings(
    catalog: GovernanceControlCatalog, rule: PolicyRule, *, resource_type: str
) -> tuple[EvidenceCapabilityBinding, ...]:
    """The AWS bindings that can settle this Rule, or `()` when any of them cannot.

    authored Rule은 자기 `required_evidence`로, legacy Rule은 Catalog 매핑의
    `baseline_required_evidence`로 같은 질문을 받는다(`control_for_rule`).
    """
    resolved = control_for_rule(rule, catalog)
    if resolved is None:
        return ()
    control, required = resolved
    return decidable_bindings_for(control, required, resource_type=resource_type)


def decidable_bindings_for(
    control: GovernanceControl, required: tuple[str, ...], *, resource_type: str
) -> tuple[EvidenceCapabilityBinding, ...]:
    """The AWS bindings for `required` on this resource type, or `()` if any is undecidable.

    요구된 capability 중 **하나라도** 술어가 없으면 결정적으로 답할 수 없다. 일부만 코드가
    판정하고 나머지를 모델이 판정하면 하나의 결과가 두 근거 체계를 섞게 되므로, 그 경우는 통째로
    모델에 맡긴다.
    """
    if not required:
        return ()
    bindings = aws_bindings(control, resource_type=resource_type)
    selected: list[EvidenceCapabilityBinding] = []
    for capability_key in required:
        binding = bindings.get(capability_key)
        if binding is None or not binding.is_decidable:
            return ()
        selected.append(binding)
    return tuple(selected)


def aws_bindings(
    control: GovernanceControl, *, resource_type: str
) -> dict[str, EvidenceCapabilityBinding]:
    """The control's AWS_ACTUAL bindings for one resource type, by capability key."""
    return {
        binding.capability_key: binding
        for binding in control.available_evidence_capabilities
        if binding.perspective is EvaluationPerspective.AWS_ACTUAL
        and binding.resource_type == resource_type
    }


def decide(
    bindings: tuple[EvidenceCapabilityBinding, ...], document: Mapping[str, object]
) -> DeterministicVerdict:
    """Apply every declared predicate to the document and report the combined outcome."""
    if not bindings:
        raise DeterministicEvaluationError("a deterministic verdict requires at least one binding")
    observations: list[_Observation] = []
    abstained = False
    for binding in bindings:
        for path in binding.judged_paths:
            values = document_path_values(document, path)
            if not values:
                # pre-flight가 경로의 존재를 보장한 뒤에 호출되므로 여기서 비면 문서 모양이
                # 선언과 어긋난 것이다. 조용히 통과시키지 않는다.
                raise DeterministicEvaluationError(
                    f"declared evidence path carries no value: {path}"
                )
            for value in values:
                try:
                    satisfied = _satisfies(binding, value)
                except DeterministicAbstention:
                    abstained = True
                    continue
                observations.append(_Observation(path=path, satisfied=satisfied))
    # 확정된 위반이 하나라도 있으면 보류된 관측이 무엇이든 결과는 FAIL이다. 위반이 없는데 보류가
    # 있으면 PASS라고 말할 수 없으므로 모델에 넘긴다.
    if abstained and all(observation.satisfied for observation in observations):
        raise DeterministicAbstention("a declared predicate deferred to the model")
    return verdict_from_observations(observations)


def observe(binding: EvidenceCapabilityBinding, path: str, value: object) -> _Observation:
    """One judged value, for callers that resolve values themselves (the plan evaluator)."""
    return _Observation(path=path, satisfied=_satisfies(binding, value))


def verdict_from_observations(observations: list[_Observation]) -> DeterministicVerdict:
    """Combine judged observations into the outcome, whatever document they came from."""
    if not observations:
        raise DeterministicEvaluationError("a deterministic verdict requires observations")
    satisfied = [observation for observation in observations if observation.satisfied]
    unsatisfied = [observation for observation in observations if not observation.satisfied]
    if not unsatisfied:
        return DeterministicVerdict(
            status=EvaluationStatus.PASS,
            rationale=(
                "Every declared evidence path satisfies the control criterion: "
                + ", ".join(sorted({observation.path for observation in observations}))
                + "."
            ),
            observed_satisfied=len(satisfied),
            observed_total=len(observations),
        )
    failing = sorted({observation.path for observation in unsatisfied})
    return DeterministicVerdict(
        status=EvaluationStatus.FAIL,
        rationale=(
            f"{len(satisfied)} of {len(observations)} declared evidence observations satisfy the "
            "control criterion. These do not: " + ", ".join(failing) + "."
        ),
        observed_satisfied=len(satisfied),
        observed_total=len(observations),
    )


def _satisfies(binding: EvidenceCapabilityBinding, value: object) -> bool:
    """Whether one observed value meets the binding's declared expectation.

    비교는 좁게 한다. `ALL_TRUE`는 참으로 **평가되는** 값이 아니라 boolean `True`만 받는다 —
    `"vol-0abc"`가 참으로 취급되면 식별자가 통제를 통과시킨다. 문자열 비교는 AWS attribute가
    `"true"`/`"false"` 문자열로 오는 경우를 위해 대소문자를 무시한다.
    """
    expectation = binding.expectation
    if expectation is EvidenceExpectation.ALL_TRUE:
        return value is True
    if expectation is EvidenceExpectation.ALL_FALSE:
        return value is False
    if expectation is EvidenceExpectation.NON_EMPTY:
        if isinstance(value, (str, bytes, list, tuple, dict, set)):
            return len(value) > 0
        return value is not None
    if expectation in (EvidenceExpectation.ALL_EQUAL, EvidenceExpectation.NONE_EQUAL):
        # AWS attribute API는 `"true"`/`"false"` 문자열을, terraform plan은 boolean을 준다. 둘은
        # 같은 사실이다. 그 외의 타입(숫자, 식별자)은 여전히 문자열과 같지 않다.
        text = _bool_text(value) if isinstance(value, bool) else value
        matches = (
            isinstance(text, str) and text.casefold() == (binding.expected_value or "").casefold()
        )
        return matches if expectation is EvidenceExpectation.ALL_EQUAL else not matches
    if expectation is EvidenceExpectation.ALL_IN:
        allowed = {entry.casefold() for entry in binding.expected_values}
        return isinstance(value, str) and value.casefold() in allowed
    if expectation is EvidenceExpectation.NO_PUBLIC_INGRESS:
        return _no_public_ingress(value)
    if expectation is EvidenceExpectation.NO_BROAD_POLICY_ALLOW:
        return _no_broad_policy_allow(value)
    if expectation is EvidenceExpectation.DENIES_INSECURE_TRANSPORT:
        return _denies_insecure_transport(value)
    if expectation in (EvidenceExpectation.AT_LEAST, EvidenceExpectation.AT_MOST):
        # bool은 int의 하위 타입이지만 개수·일수가 아니다. `True >= 1`이 통과하면 플래그가
        # 기준값을 충족한다고 말하게 된다. 숫자가 아닌 값은 문서 모양이 선언과 어긋난 것이다.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise DeterministicEvaluationError(f"{expectation.value} expects a number")
        threshold = float(binding.expected_value or "")
        return (
            value >= threshold
            if expectation is EvidenceExpectation.AT_LEAST
            else value <= threshold
        )
    raise DeterministicEvaluationError(f"unsupported expectation {expectation!r}")


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


#: 인터넷 전체를 뜻하는 CIDR. 이보다 좁은 범위("/8이 넓은가")는 판단이며 여기서 정하지 않는다.
_UNRESTRICTED_CIDRS = frozenset({"0.0.0.0/0", "::/0"})


def _no_public_ingress(group: object) -> bool:
    """Whether one security-group object opens nothing to the whole internet.

    ingress 규칙이 하나도 없는 그룹은 충족이다. 규칙이 있되 CIDR 대신 다른 그룹을 출처로 삼는
    것도 충족이다 — 공개 여부를 묻는 술어이지 출처의 적절성을 묻는 것이 아니다. 문서 모양이
    security group이 아니면 조용히 통과시키지 않는다.
    """
    if not isinstance(group, Mapping):
        raise DeterministicEvaluationError("NO_PUBLIC_INGRESS expects a security group object")
    permissions = group.get("IpPermissions", [])
    if not isinstance(permissions, list):
        raise DeterministicEvaluationError("security group IpPermissions must be a list")
    for permission in permissions:
        if not isinstance(permission, Mapping):
            raise DeterministicEvaluationError("security group permission must be an object")
        for ranges_key, cidr_key in (("IpRanges", "CidrIp"), ("Ipv6Ranges", "CidrIpv6")):
            ranges = permission.get(ranges_key, [])
            if not isinstance(ranges, list):
                raise DeterministicEvaluationError(f"security group {ranges_key} must be a list")
            for entry in ranges:
                cidr = entry.get(cidr_key) if isinstance(entry, Mapping) else None
                if isinstance(cidr, str) and cidr.strip() in _UNRESTRICTED_CIDRS:
                    return False
    return True


def result_from_verdict(
    verdict: DeterministicVerdict,
    *,
    resource_id: str,
    rule: PolicyRule,
    evidence_references: tuple[str, ...],
    model_profile: ModelProfile,
    perspective: EvaluationPerspective = EvaluationPerspective.AWS_ACTUAL,
) -> EvaluationResult:
    """Build the Assessment result for a deterministic coordinate.

    `model_profile_id`와 `rubric_version`은 그대로 싣는다 — 모델을 부르지 않았더라도 이 결과가
    어떤 승인된 평가 구성에서 나왔는지는 같은 방식으로 복원돼야 하고, 배포 전후 비교가 그 두 값의
    일치를 요구한다(`ManualReviewEvaluator`도 같은 규약을 따른다).
    """
    return EvaluationResult(
        resource_id=resource_id,
        rule_id=rule.rule_id,
        perspective=perspective,
        status=verdict.status,
        severity=rule.severity.value,
        score=verdict.score,
        rationale=verdict.rationale,
        # 관측 위치와 해당 Rule이 인용한 정책 판본을 함께 남긴다.
        evidence_references=tuple(
            dict.fromkeys(
                (
                    *evidence_references,
                    *(reference.evidence_reference for reference in rule.source_references),
                )
            )
        ),
        rule_version=rule.version,
        rubric_version=model_profile.rubric_version,
        model_profile_id=model_profile.model_profile_id,
        scoring_mode=ScoringMode.CONTINUOUS,
        decided_by=DecisionSource.CODE,
        observed_satisfied=verdict.observed_satisfied,
        observed_total=verdict.observed_total,
    )


def _policy_statements(policy: object) -> list[Mapping[str, object]] | None:
    """The statements of a projected `{present, document}` bucket policy, `None` if absent."""
    if not isinstance(policy, Mapping) or not isinstance(policy.get("present"), bool):
        raise DeterministicEvaluationError("bucket policy predicates expect {present, document}")
    if not policy["present"]:
        return None
    document = policy.get("document")
    if not isinstance(document, Mapping):
        raise DeterministicEvaluationError("a present bucket policy must carry its document")
    statements = document.get("Statement")
    if isinstance(statements, Mapping):
        statements = [statements]
    if not isinstance(statements, list) or not all(
        isinstance(statement, Mapping) for statement in statements
    ):
        raise DeterministicEvaluationError("bucket policy Statement must be an object or a list")
    return statements


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else [value]


def _is_everyone(principal: object) -> bool:
    """`"*"` or `{"AWS": "*"}` (a list containing `"*"` counts too)."""
    if principal == "*":
        return True
    if isinstance(principal, Mapping):
        return "*" in _as_list(principal.get("AWS"))
    return False


def _names_accounts_only(principal: object) -> bool:
    """A principal made only of AWS account/role/user identities or canonical users.

    서비스 주체(`cloudfront.amazonaws.com`)는 조건 없이 쓰면 다른 계정의 같은 서비스도 접근할 수
    있어(confused deputy) 사실만으로 좁다고 말할 수 없다 — 판정을 보류한다.
    """
    if not isinstance(principal, Mapping) or not principal:
        return False
    if set(principal) - {"AWS", "CanonicalUser"}:
        return False
    return all(
        isinstance(entry, str) and entry and entry != "*"
        for values in principal.values()
        for entry in _as_list(values)
    )


def _no_broad_policy_allow(policy: object) -> bool:
    statements = _policy_statements(policy)
    if statements is None:
        # 정책이 없으면 정책이 넓게 허용하는 것도 없다. 접근은 IAM과 public access block이 정한다.
        return True
    undecided = False
    for statement in statements:
        if statement.get("Effect") != "Allow":
            continue
        if "NotPrincipal" in statement:
            undecided = True
            continue
        principal = statement.get("Principal")
        if _is_everyone(principal):
            if not statement.get("Condition"):
                return False
            undecided = True
        elif not _names_accounts_only(principal):
            undecided = True
    if undecided:
        raise DeterministicAbstention("a bucket policy Allow statement needs interpretation")
    return True


_SECURE_TRANSPORT_KEY = "aws:securetransport"


def _secure_transport_false(condition: object) -> bool:
    if not isinstance(condition, Mapping):
        return False
    for operator, clauses in condition.items():
        if not isinstance(operator, str) or operator.lower() != "bool":
            continue
        if not isinstance(clauses, Mapping):
            continue
        for key, value in clauses.items():
            if isinstance(key, str) and key.lower() == _SECURE_TRANSPORT_KEY:
                return any(entry in (False, "false", "False") for entry in _as_list(value))
    return False


def _covers_every_object(resources: object) -> bool:
    return any(
        isinstance(entry, str) and (entry == "*" or entry.endswith("/*"))
        for entry in _as_list(resources)
    )


def _covers_every_s3_action(actions: object) -> bool:
    return any(entry in ("*", "s3:*") for entry in _as_list(actions))


def _denies_insecure_transport(policy: object) -> bool:
    statements = _policy_statements(policy)
    if statements is None:
        return False
    mentions_transport = False
    for statement in statements:
        text = repr(statement).lower()
        if "securetransport" in text or "tlsversion" in text:
            mentions_transport = True
        if (
            statement.get("Effect") == "Deny"
            and _is_everyone(statement.get("Principal"))
            and _covers_every_s3_action(statement.get("Action"))
            and _covers_every_object(statement.get("Resource"))
            and _secure_transport_false(statement.get("Condition"))
        ):
            return True
    if mentions_transport:
        # 전송 조건을 다른 모양(일부 동작만, TLS 버전 조건)으로 쓴 정책은 해석이 필요하다.
        raise DeterministicAbstention("a bucket policy transport condition needs interpretation")
    return False
