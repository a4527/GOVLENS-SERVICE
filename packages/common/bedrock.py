"""One place that decides how a Converse request is shaped for the approved model (F-08).

모든 Bedrock 어댑터(Assessment·Parent·Remediation·Policy Authoring)는 `temperature: 0`과 역할별
`maxTokens`로 Converse를 부르고, 응답에서 text 블록 **하나**만 받는다. reasoning 모델(Claude 5.x,
gpt-oss)은 셋 다 어긋난다(2026-12-01 측정, `docs/evaluations/data/model-reselection-20261201.md`).

- `temperature`를 거부한다(`ValidationException: temperature is deprecated`).
- 응답에 `reasoningContent` 블록이 text 앞에 붙는다.
- reasoning이 출력 예산을 먼저 써서 1024 tokens에서는 JSON이 잘린다.

그래서 모델 ID로 그 계열을 가려 요청과 응답을 맞춘다. 판정·계약 검사는 바꾸지 않는다 —
reasoning 블록은 모델의 사고 과정이지 답이 아니므로 버리고, 남은 text 블록은 지금과 같은 검사를
받는다. 계열이 아닌 모델(Nova 등)의 요청은 그대로다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

#: reasoning 계열 model ID. 리전 접두사(`us.`, `global.` …)는 무시한다.
_REASONING_MODEL = re.compile(
    r"(^|\.)(anthropic\.claude-(haiku|sonnet|opus|fable)-5|openai\.gpt-oss)"
)

#: reasoning 모델의 최소 출력 예산. 측정에서 4096이면 Assessment·Parent JSON이 잘리지 않았다.
REASONING_MIN_MAX_TOKENS = 4096


def is_reasoning_model(model_id: str) -> bool:
    return bool(_REASONING_MODEL.search(model_id))


def inference_config(model_id: str, *, max_tokens: int) -> dict[str, object]:
    """`temperature: 0` and `max_tokens`, or — for a reasoning model — no temperature and at
    least `REASONING_MIN_MAX_TOKENS`."""
    if is_reasoning_model(model_id):
        return {"maxTokens": max(max_tokens, REASONING_MIN_MAX_TOKENS)}
    return {"temperature": 0, "maxTokens": max_tokens}


def without_reasoning(response: object) -> object:
    """Drop `reasoningContent` blocks so the adapter sees the answer's text block alone.

    모양이 예상과 다르면 손대지 않는다 — 어댑터의 기존 검사가 그대로 거부한다.
    """
    if not isinstance(response, Mapping):
        return response
    output = response.get("output")
    message = output.get("message") if isinstance(output, Mapping) else None
    content = message.get("content") if isinstance(message, Mapping) else None
    if not isinstance(content, list):
        return response
    kept = [
        block
        for block in content
        if not (isinstance(block, Mapping) and "reasoningContent" in block)
    ]
    if len(kept) == len(content):
        return response
    return {**response, "output": {**output, "message": {**message, "content": kept}}}


def converse(client: object, *, model_id: str, max_tokens: int, **request: object) -> object:
    """Call `client.converse` with the model-appropriate inference config and answer shape."""
    response = client.converse(  # type: ignore[attr-defined]
        modelId=model_id,
        inferenceConfig=inference_config(model_id, max_tokens=max_tokens),
        **request,
    )
    return without_reasoning(response)
