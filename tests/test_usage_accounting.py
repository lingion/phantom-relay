# tests/test_usage_accounting.py
"""回归:usage.prompt_tokens 必须统计输入提示词,而不是复制输出 token 数。

根因复现:text_to_openai_response 把 completion 文本同时当 prompt 与
completion 估算,build_browser_response_payload 又从不传入真实 full_prompt,
导致所有 /v1/chat/completions 响应的 prompt_tokens == completion_tokens,
长输入短输出时严重低估输入用量。
"""
import importlib.util
import pathlib

from server.protocol import estimate_tokens, text_to_openai_response

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_usage_accounting", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load_api_module()


def _route():
    return api._build_model_route(
        {
            "id": "recorded-model",
            "name": "Recorded Model",
            "owned_by": "user",
            "api": "browser",
            "capabilities": {},
        },
        domain="custom.example",
        url="https://custom.example/workspace/chat",
        selectors={},
    )


def test_prompt_text_drives_prompt_tokens_separately_from_completion():
    prompt = "这是一段很长的输入提示词。" * 40
    answer = "好"
    response = text_to_openai_response(answer, "m", prompt_text=prompt)
    assert response.usage["prompt_tokens"] == estimate_tokens(prompt)
    assert response.usage["completion_tokens"] == estimate_tokens(answer)
    assert response.usage["total_tokens"] == response.usage["prompt_tokens"] + response.usage["completion_tokens"]
    assert response.usage["prompt_tokens"] > response.usage["completion_tokens"]


def test_prompt_text_defaults_to_completion_estimate_for_legacy_callers():
    response = text_to_openai_response("1+1=2", "m")
    assert response.usage["prompt_tokens"] == estimate_tokens("1+1=2")
    assert response.usage["completion_tokens"] == estimate_tokens("1+1=2")


def test_build_browser_response_payload_uses_job_message_as_prompt():
    prompt = "用户输入的历史上下文与当前问题。" * 30
    job = {
        "message": prompt,
        "result": {"assistant": "短答案", "key": "k", "tool_call": None},
    }
    payload, _ = api.build_browser_response_payload(job, _route())
    assert payload["usage"]["prompt_tokens"] == estimate_tokens(prompt)
    assert payload["usage"]["completion_tokens"] == estimate_tokens("短答案")