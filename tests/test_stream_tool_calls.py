# tests/test_stream_tool_calls.py
"""回归:流式 SSE 终局必须按 OpenAI 协议发 tool_calls delta 与 finish_reason。

根因复现:iter_live_browser_sse 完成分支把最终文本一律当 content delta 发出,
再用 build_browser_response_payload 算 finish_reason。当结果是工具调用时,
客户端收到的是原始 tool_json 文本 content + finish_reason=tool_calls, 但整个
流里没有任何 delta.tool_calls, OpenAI SDK 无法还原工具调用。
"""
import importlib.util
import json
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_stream_tool_calls", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load_api_module()


def _make_route(tool_calling=True):
    return api._build_model_route(
        {
            "id": "recorded-model",
            "name": "Recorded Model",
            "owned_by": "user",
            "api": "browser",
            "capabilities": {"supports_streaming": True, "supports_tool_calling": tool_calling},
        },
        domain="custom.example",
        url="https://custom.example/workspace/chat",
        selectors={},
    )


def _make_completed_job(result, conversation_id):
    api.BROWSER_JOBS.clear()
    api.BROWSER_QUEUE.clear()
    api.BROWSER_EVENTS.clear()
    api.BROWSER_DELTAS.clear()
    route = _make_route()
    job = api.new_browser_job(
        "call the tool",
        domain=route.domain,
        model=route.id,
        conversation_id=conversation_id,
        request_meta={"tools": [{"type": "function", "function": {"name": "get_weather", "parameters": {}}}]},
    )
    job.update(
        status="claimed",
        tab_id=7,
        client_id="client-stream-tools",
        claim_token="token-stream-tools",
        lease_expires_at=time.time() + 60,
    )
    api.finish_browser_job(job["id"], "completed", result=result)
    return route, job


def _collect_chunks(route, job):
    stream = api.iter_live_browser_sse(
        job, route, request_key="", full_prompt=job["message"],
        tool_choice="auto", timeout_sec=2,
    )
    chunks = []
    for raw in stream:
        if raw.startswith("data: ") and "[DONE]" not in raw:
            chunks.append(json.loads(raw[len("data: "):]))
    return chunks


def test_structured_tool_result_streams_tool_calls_delta():
    route, job = _make_completed_job(
        {"assistant": "", "key": "resp-1",
         "tool_call": {"tool": "get_weather", "parameters": {"city": "北京"}}},
        "stream-structured-tool",
    )
    chunks = _collect_chunks(route, job)
    tool_deltas = [
        call
        for chunk in chunks
        for call in (chunk["choices"][0]["delta"].get("tool_calls") or [])
    ]
    assert tool_deltas, "stream must contain delta.tool_calls"
    assert tool_deltas[0]["function"]["name"] == "get_weather"
    assert json.loads(tool_deltas[0]["function"]["arguments"]) == {"city": "北京"}
    assert tool_deltas[0]["id"].startswith("call_")
    finishes = [c["choices"][0]["finish_reason"] for c in chunks if c["choices"][0]["finish_reason"]]
    assert finishes == ["tool_calls"]


def test_fenced_tool_json_result_streams_tool_calls_not_raw_content():
    raw_text = '```tool_json\n{"tool":"get_weather","parameters":{"city":"北京"}}\n```'
    route, job = _make_completed_job(
        {"assistant": raw_text, "key": "resp-2", "tool_call": None},
        "stream-fenced-tool",
    )
    chunks = _collect_chunks(route, job)
    tool_deltas = [
        call
        for chunk in chunks
        for call in (chunk["choices"][0]["delta"].get("tool_calls") or [])
    ]
    assert tool_deltas, "fenced tool_json must surface as delta.tool_calls"
    assert tool_deltas[0]["function"]["name"] == "get_weather"
    contents = "".join(
        chunk["choices"][0]["delta"].get("content") or "" for chunk in chunks
    )
    assert "tool_json" not in contents, "raw tool_json must not leak as content"
    finishes = [c["choices"][0]["finish_reason"] for c in chunks if c["choices"][0]["finish_reason"]]
    assert finishes == ["tool_calls"]


def test_plain_text_result_still_streams_content_and_stop():
    route, job = _make_completed_job(
        {"assistant": "普通答案", "key": "resp-3", "tool_call": None},
        "stream-plain-text",
    )
    chunks = _collect_chunks(route, job)
    contents = "".join(
        chunk["choices"][0]["delta"].get("content") or "" for chunk in chunks
    )
    assert contents == "普通答案"
    finishes = [c["choices"][0]["finish_reason"] for c in chunks if c["choices"][0]["finish_reason"]]
    assert finishes == ["stop"]