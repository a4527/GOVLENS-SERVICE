"""Reasoning models get a request they accept and an answer the adapters can parse (F-08)."""

import json
import unittest

from agent.agents.parent_orchestrator import ParentOrchestrator
from packages.common.bedrock import inference_config, is_reasoning_model, without_reasoning
from packages.contracts import (
    ModelProfile,
    ModelProfileRole,
    OrchestrationIntent,
    OrchestrationRequest,
)


class RequestShapeTest(unittest.TestCase):
    def test_reasoning_models_are_recognised_with_or_without_a_region_prefix(self) -> None:
        for model_id in (
            "us.anthropic.claude-haiku-5-5",
            "global.anthropic.claude-sonnet-5-5",
            "anthropic.claude-opus-5-5",
            "openai.gpt-oss-120b-1:0",
        ):
            with self.subTest(model_id=model_id):
                self.assertTrue(is_reasoning_model(model_id))
        for model_id in (
            "amazon.nova-lite-v1:0",
            "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
            "mistral.devstral-2-123b",
        ):
            with self.subTest(model_id=model_id):
                self.assertFalse(is_reasoning_model(model_id))

    def test_other_models_keep_temperature_zero_and_their_budget(self) -> None:
        self.assertEqual(
            inference_config("amazon.nova-lite-v1:0", max_tokens=1024),
            {"temperature": 0, "maxTokens": 1024},
        )

    def test_reasoning_models_drop_temperature_and_get_room_to_think(self) -> None:
        self.assertEqual(
            inference_config("us.anthropic.claude-haiku-5-5", max_tokens=1024),
            {"maxTokens": 4096},
        )
        self.assertEqual(
            inference_config("us.anthropic.claude-haiku-5-5", max_tokens=8192),
            {"maxTokens": 8192},
        )

    def test_reasoning_blocks_are_dropped_and_the_answer_kept(self) -> None:
        response = {
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{"reasoningContent": {"text": "..."}}, {"text": "{}"}],
                }
            },
            "usage": {"inputTokens": 1},
        }
        cleaned = without_reasoning(response)
        self.assertEqual(cleaned["output"]["message"]["content"], [{"text": "{}"}])
        self.assertEqual(cleaned["output"]["message"]["role"], "assistant")
        self.assertEqual(cleaned["usage"], {"inputTokens": 1})


class ParentAdapterTest(unittest.TestCase):
    """The adapter, not the caller, shapes the request: a reasoning answer parses as-is."""

    def test_the_parent_router_accepts_a_reasoning_models_answer(self) -> None:
        seen: list[dict[str, object]] = []

        class Client:
            def converse(self, **kwargs):
                seen.append(kwargs)
                body = {"intent": "UNSUPPORTED", "rationale": "weather"}
                return {
                    "output": {
                        "message": {
                            "content": [
                                {"reasoningContent": {"reasoningText": {"text": "thinking"}}},
                                {"text": json.dumps(body)},
                            ]
                        }
                    }
                }

        profile = ModelProfile(
            model_profile_id="parent-claude-haiku-5-5-v1",
            role=ModelProfileRole.PARENT,
            region="us-east-1",
            model_id="us.anthropic.claude-haiku-5-5",
            prompt_version="parent-routing-v1",
            rubric_version="parent-routing-v1",
            golden_dataset_version="parent-routing-v1",
        )
        decision = ParentOrchestrator(client=Client()).route(
            OrchestrationRequest(message="오늘 날씨 어때?"), model_profile=profile
        )
        self.assertIs(decision.intent, OrchestrationIntent.UNSUPPORTED)
        self.assertNotIn("temperature", seen[0]["inferenceConfig"])


if __name__ == "__main__":
    unittest.main()
