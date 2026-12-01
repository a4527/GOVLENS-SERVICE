"""Project explicit Terraform literals for known, root-module resource identities."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

import hcl2
from hcl2.utils import SerializationOptions
from lark import Tree
from lark.exceptions import LarkError

from agent.runtime.github_tool import IaCDocument
from apps.backend.assessment.deterministic import (
    DeterministicAbstention,
    aws_bindings,
    observe,
    result_from_verdict,
    verdict_from_observations,
)
from apps.backend.assessment.runner import Evaluator
from apps.backend.policy import PolicyContext
from apps.backend.policy.control_catalog import MVP_CONTROL_CATALOG, control_for_rule
from apps.backend.policy.evidence_paths import document_path_present, document_path_values
from packages.contracts import (
    AssessmentPhase,
    EvaluationPerspective,
    EvaluationResult,
    EvidenceExpectation,
    ModelProfile,
    PolicyRule,
)

_ROOT_TYPES = {
    "AWS::S3::Bucket": {"aws_s3_bucket": "bucket"},
    "AWS::RDS::DBInstance": {"aws_db_instance": "identifier"},
    "AWS::ElasticLoadBalancingV2::LoadBalancer": {"aws_lb": "name", "aws_alb": "name"},
}
_S3_COMPANIONS = frozenset(
    {
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_ownership_controls",
    }
)
_UNRESOLVED = object()
_NON_STATIC_BLOCK_KEYS = {"count", "for_each", "dynamic", "provider", "connection", "provisioner"}


@dataclass(frozen=True, slots=True)
class TerraformBlock:
    kind: str
    name: str
    path: str
    body: Mapping[str, object]

    @property
    def address(self) -> str:
        return f"{self.kind}.{self.name}"

    @property
    def is_static(self) -> bool:
        return not (_NON_STATIC_BLOCK_KEYS & self.body.keys()) and not _contains_dynamic(self.body)


@dataclass(frozen=True, slots=True)
class InitialTerraformFacts:
    blocks: tuple[TerraformBlock, ...] = ()

    @classmethod
    def from_document(cls, document: IaCDocument) -> "InitialTerraformFacts":
        if not document.complete_hcl:
            return cls()
        blocks = []
        for path, content in document.files:
            if PurePosixPath(path).parent != PurePosixPath("."):
                continue
            if path == "override.tf" or path.endswith("_override.tf") or not path.endswith(".tf"):
                return cls()
            try:
                tree = hcl2.parses_to_tree(content)
                if _has_duplicate_attributes(tree):
                    return cls()
                parsed = hcl2.serialize(
                    hcl2.transform(tree),
                    serialization_options=SerializationOptions(with_comments=False),
                )
            except (LarkError, ValueError, RecursionError):
                return cls()
            if "module" in parsed:
                # The snapshot does not establish what an external or child module manages.
                return cls()
            for entry in parsed.get("resource", []):
                for kind, names in entry.items():
                    for name, body in names.items():
                        blocks.append(TerraformBlock(kind.strip('"'), name.strip('"'), path, body))
        if len({block.address for block in blocks}) != len(blocks):
            return cls()
        return cls(tuple(blocks))

    def relevant_blocks(
        self, *, resource_type: str, resource_id: str, terraform_address: str | None
    ) -> tuple[TerraformBlock, ...]:
        kinds = _ROOT_TYPES.get(resource_type, {})
        expected = resource_id
        if resource_type == "AWS::ElasticLoadBalancingV2::LoadBalancer":
            # The full ARN is computed by the provider. An operator binding is required.
            if terraform_address is None:
                return ()
            match = re.fullmatch(
                r"arn:[^:]+:elasticloadbalancing:[^:]+:\d{12}:loadbalancer/app/([^/]+)/[^/]+",
                resource_id,
            )
            if match is None:
                return ()
            expected = match[1]
        roots = [
            block
            for block in self.blocks
            if block.kind in kinds
            and (
                block.address == terraform_address
                or _literal(block.body.get(kinds[block.kind])) == expected
            )
        ]
        if len(roots) != 1:
            return ()
        root = roots[0]
        declared = _literal(root.body.get(kinds[root.kind]))
        if (
            not root.is_static
            or (terraform_address and terraform_address != root.address)
            or (declared is not _UNRESOLVED and declared != expected)
        ):
            return ()
        if resource_type != "AWS::S3::Bucket":
            return (root,)
        return (root, *self._bucket_companions(root, expected))

    def _bucket_companions(self, root: TerraformBlock, bucket: str) -> tuple[TerraformBlock, ...]:
        by_kind: dict[str, list[TerraformBlock]] = {}
        uncertain: set[str] = set()
        root_reference = f"${{{root.address}."
        for block in self.blocks:
            if block.kind not in _S3_COMPANIONS:
                continue
            value = block.body.get("bucket")
            identifier = _literal(value)
            if identifier == bucket or value in (
                root_reference + "id}",
                root_reference + "bucket}",
            ):
                by_kind.setdefault(block.kind, []).append(block)
            elif identifier is _UNRESOLVED and not self._different_static_bucket(value, root):
                uncertain.add(block.kind)
        return tuple(
            entries[0]
            for kind, entries in by_kind.items()
            if kind not in uncertain and len(entries) == 1 and entries[0].is_static
        )

    def _different_static_bucket(self, value: object, root: TerraformBlock) -> bool:
        return any(
            block != root
            and block.kind == "aws_s3_bucket"
            and block.is_static
            and isinstance(_literal(block.body.get("bucket")), str)
            and value in (f"${{{block.address}.id}}", f"${{{block.address}.bucket}}")
            for block in self.blocks
        )


class InitialIaCEvaluator:
    perspective = EvaluationPerspective.IAC

    def __init__(
        self,
        model: Evaluator,
        facts: InitialTerraformFacts,
        *,
        terraform_address: str | None = None,
    ) -> None:
        self._model = model
        self._facts = facts
        self._terraform_address = terraform_address

    def evaluate(
        self,
        *,
        resource_id: str,
        rule: PolicyRule,
        context: PolicyContext,
        model_profile: ModelProfile,
    ) -> EvaluationResult:
        result = self._evaluate_literals(resource_id, rule, context, model_profile)
        if result is not None:
            return result
        return self._model.evaluate(
            resource_id=resource_id, rule=rule, context=context, model_profile=model_profile
        )

    def _evaluate_literals(
        self,
        resource_id: str,
        rule: PolicyRule,
        context: PolicyContext,
        model_profile: ModelProfile,
    ) -> EvaluationResult | None:
        if context.phase is not AssessmentPhase.INITIAL:
            return None
        resolved = control_for_rule(rule, MVP_CONTROL_CATALOG)
        if resolved is None:
            return None
        control, required = resolved
        if not required:
            return None
        blocks = self._facts.relevant_blocks(
            resource_type=context.resource_type,
            resource_id=resource_id,
            terraform_address=self._terraform_address,
        )
        bindings = aws_bindings(control, resource_type=context.resource_type)
        observations = []
        locators = []
        for capability in required:
            binding = bindings.get(capability)
            if binding is None or not binding.is_decidable:
                return None
            paths = [
                (block, entry.path)
                for block in blocks
                for entry in binding.plan_paths
                if block.kind == entry.terraform_resource_type
            ]
            if not paths:
                return None
            for block, path in paths:
                if not document_path_present(block.body, path):
                    return None
                for raw in document_path_values(block.body, path):
                    value = _literal(raw)
                    if not _compatible_type(value, binding.expectation):
                        return None
                    try:
                        observations.append(observe(binding, f"{block.address}.{path}", value))
                    except DeterministicAbstention:
                        return None
                locators.append(f"terraform:{block.path}#{block.address}")
        return result_from_verdict(
            verdict_from_observations(observations),
            resource_id=resource_id,
            rule=rule,
            evidence_references=tuple(locators),
            model_profile=model_profile,
            perspective=self.perspective,
        )


def _contains_dynamic(value: object) -> bool:
    if isinstance(value, Mapping):
        return "dynamic" in value or any(_contains_dynamic(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_dynamic(item) for item in value)
    return False


def _literal(value: object) -> object:
    if type(value) in (bool, int, float):
        return value
    if isinstance(value, str) and re.fullmatch(r'"[A-Za-z0-9_.:/-]+"', value):
        return value[1:-1]
    if isinstance(value, list):
        items = [_literal(item) for item in value]
        if all(item is not _UNRESOLVED for item in items):
            return items
    return _UNRESOLVED


def _compatible_type(value: object, expectation: EvidenceExpectation | None) -> bool:
    if expectation in (EvidenceExpectation.ALL_TRUE, EvidenceExpectation.ALL_FALSE):
        return type(value) is bool
    if expectation in (EvidenceExpectation.AT_LEAST, EvidenceExpectation.AT_MOST):
        return type(value) in (int, float)
    if expectation is EvidenceExpectation.NON_EMPTY:
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    return isinstance(value, (bool, str))


def _has_duplicate_attributes(tree: Tree) -> bool:
    for body in tree.find_data("body"):
        names = [
            str(attribute.children[0].children[0])
            for attribute in body.children
            if isinstance(attribute, Tree) and attribute.data == "attribute"
        ]
        if len(set(names)) != len(names):
            return True
    return False
