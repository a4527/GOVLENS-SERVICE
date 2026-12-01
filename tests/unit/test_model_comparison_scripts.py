"""The F-08 model comparison tools drive the production adapters and judge with code (offline)."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import compare_assessment_models as assessment  # noqa: E402
import compare_parent_models as parent  # noqa: E402
import compare_remediation_models as remediation  # noqa: E402

from apps.backend.policy.registry import load_rule_registry  # noqa: E402


def _rules():
    return {rule.rule_id: rule for rule in load_rule_registry(assessment.BASELINE_PATH).rules}


def _run(main, *argv: str) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "out.json"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            main(["--dry-run", "--repetitions", "1", "--output", str(output), *argv])
        return json.loads(output.read_text(encoding="utf-8"))


class AssessmentComparisonTest(unittest.TestCase):
    def test_every_automated_isms_p_rule_has_a_compliant_and_a_violation_case(self) -> None:
        rules = _rules()
        automated = {
            rule_id for rule_id, rule in rules.items() if rule.evaluation_type.value == "HYBRID"
        }
        cases = assessment.builtin_cases(rules)
        by_rule: dict[str, set[str]] = {}
        for case in cases:
            by_rule.setdefault(case.rule.rule_id, set()).add(case.expected_status.value)
        self.assertEqual(automated, set(assessment.RULE_FIXTURES))
        self.assertEqual(automated, set(by_rule))
        for statuses in by_rule.values():
            self.assertEqual({"PASS", "FAIL"}, statuses)

    def test_dry_run_scores_the_expected_answers_as_fully_correct(self) -> None:
        summary = _run(assessment.main)
        model = summary["models"][0]
        self.assertEqual(1.0, model["status_accuracy"])
        self.assertEqual(0, model["false_negative_runs"])
        self.assertEqual(summary["case_count"], summary["expected_pass"] + summary["expected_fail"])

    def test_compat_drops_temperature_and_reasoning_and_raises_max_tokens(self) -> None:
        seen = {}

        class Inner:
            def converse(self, **kwargs):
                seen.update(kwargs)
                return {
                    "output": {
                        "message": {
                            "content": [{"reasoningContent": {}}, {"text": "{}"}],
                        }
                    },
                    "usage": {"inputTokens": 3, "outputTokens": 2},
                }

        client = assessment.RecordingClient(Inner(), compat=True)
        response = client.converse(inferenceConfig={"temperature": 0, "maxTokens": 1024})
        self.assertNotIn("temperature", seen["inferenceConfig"])
        self.assertEqual(assessment.COMPAT_MIN_MAX_TOKENS, seen["inferenceConfig"]["maxTokens"])
        self.assertEqual([{"text": "{}"}], response["output"]["message"]["content"])
        self.assertEqual(3, client.calls[0].input_tokens)


class RemediationComparisonTest(unittest.TestCase):
    def test_predicates_hold_on_the_baseline_and_fail_only_the_violated_rule(self) -> None:
        for files in (assessment.repository(), assessment.repository(policy="document")):
            failing = [r for r, check in remediation.PREDICATES.items() if not check(files)]
            self.assertEqual([], failing)
        for case in remediation.builtin_cases(_rules()):
            failing = [r for r, check in remediation.PREDICATES.items() if not check(case.files)]
            self.assertEqual([case.rule.rule_id], failing, case.case_id)

    def test_dry_run_fixes_every_case_without_regressions(self) -> None:
        model = _run(remediation.main)["models"][0]
        self.assertEqual(1.0, model["resolved_rate"])
        self.assertEqual(0, model["regression_runs"])

    def test_a_patch_that_drops_a_resource_block_is_refused(self) -> None:
        case = next(c for c in remediation.builtin_cases(_rules()) if c.case_id == "alb_https_only")
        dropped = assessment.repository()["loadbalancer.tf"]  # 기준 저장소에는 http 리스너가 없다

        class Client:
            def converse(self, **kwargs):
                text = json.dumps({"changes": {"loadbalancer.tf": dropped}})
                return {"output": {"message": {"content": [{"text": text}]}}}

        result = remediation.measure_model(
            (case,),
            profile=remediation.load_profile(remediation.PROFILE_PATH),
            rules=_rules(),
            client_factory=Client,
            repetitions=1,
            compat=False,
            validator=None,
        )[0]
        self.assertFalse(result.runs[0].accepted)
        self.assertEqual(2, result.runs[0].model_calls)  # 빠진 블록을 알려 한 번 더 묻는다


class ParentComparisonTest(unittest.TestCase):
    def test_dry_run_is_fully_correct(self) -> None:
        model = _run(parent.main)["models"][0]
        self.assertEqual(1.0, model["fully_correct"])

    def test_selector_must_not_invent_values(self) -> None:
        case = next(c for c in parent.CASES if c.case_id == "assess-ko-plain")

        class Selector:
            repository_id = "made-up-repo"
            policy_profile_id = None
            finding_id = None
            remediation_id = None

        self.assertFalse(parent.selector_ok(case, Selector()))
        self.assertTrue(parent.selector_ok(case, None))


if __name__ == "__main__":
    unittest.main()
