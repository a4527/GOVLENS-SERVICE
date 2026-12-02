"""The committed Policy Authoring profile is the one the deployment allows (F-08)."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from apps.backend.policy.authoring.bedrock_extractor import PROMPT_VERSION
from apps.backend.policy.authoring.runtime import _model_profile

REPO = Path(__file__).resolve().parents[2]
PROFILE = REPO / "fixtures" / "model-profiles" / "policy_authoring_model_profile.json"
TEMPLATE = REPO / "infrastructure" / "cloudformation" / "platform-foundation.yaml"


class PolicyAuthoringProfileTest(unittest.TestCase):
    def test_the_profile_is_accepted_by_the_runtime_and_matches_the_prompt(self) -> None:
        raw = PROFILE.read_text(encoding="utf-8")
        with mock.patch.dict(os.environ, {"POLICY_AUTHORING_MODEL_PROFILE_JSON": raw}):
            profile = _model_profile()
        self.assertEqual(profile.prompt_version, PROMPT_VERSION)

    def test_the_foundation_template_allows_exactly_this_model(self) -> None:
        model_id = json.loads(PROFILE.read_text(encoding="utf-8"))["model_id"]
        template = TEMPLATE.read_text(encoding="utf-8")
        block = template.split("PolicyName: PolicyAuthoringApprovedModel", 1)[1].split(
            "AWS::NoValue", 1
        )[0]
        self.assertIn(f"inference-profile/{model_id}", block)


if __name__ == "__main__":
    unittest.main()
