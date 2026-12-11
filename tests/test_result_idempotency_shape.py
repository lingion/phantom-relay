# tests/test_result_idempotency_shape.py
"""回归:/browser/result 写入的幂等缓存必须与请求方拿到的响应同构。

根因复现:browser_result 用 openai_assistant_message 手工拼幂等缓存,
只认结构化 result.tool_call, 不做 extract_tool_calls; 而原始请求方走
build_browser_response_payload, 会把 fenced tool_json 文本解析成工具调用。
结果: 模型以 fenced tool_json 回答时, 原始请求拿到 finish_reason=tool_calls,
同 Idempotency-Key 的重放请求却拿到 finish_reason=stop + 原始 JSON 文本,
两条路径对同一请求给出分裂答案。usage 统计口径也各自为政。
"""
import importlib.util
import json
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_result_idem_shape", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _setup(api, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "DATA_FILE", str(tmp_path / "conversations.json"))
    monkeypatch.setattr(api, "TRACE_FILE", str(tmp_path / "page-trace.jsonl"))
    api.IDEMPOTENCY.clear()
    api.BROWSER_JOBS.clear()
    api.BROWSER_QUEUE.clear()
    api.BROWSER_EVENTS.clear()
    api.BROWSER_DELTAS.clear()


def _claimed_job(api, assistant_text, key):
    # 生产路径: chat_completions 先 claim_idempotency 再由扩展回传结果
    api.claim_idempotency(key, "fp-result-shape")
    job = api.new_browser_job(
        "请调用工具查询天气",
        domain="custom.example",
        model="rm",
        conversation_id="result-shape-conv",
        request_meta={
            "idempotency_key": key,
            "tools": [{"type": "function", "function": {"name": "get_weather", "parameters": {}}}],
            "capture_timeout_ms": 60000,
        },
    )
    job.update(status="claimed", tab_id=9, client_id="c-shape",
               lease_expires_at=time.time() + 60)
    return job


def _post_result(api, job, assistant_text, tool_call=None):
    return api.app.test_client().post("/browser/result", json={
        "job_id": job["id"],
        "claim_token": job["claim_token"],
        "tab_id": 9,
        "client_id": "c-shape",
        "conversation_id": "result-shape-conv",
        "domain": "custom.example",
        "success": True,
        "assistant": assistant_text,
        "key": "resp-shape",
        "tool_call": tool_call,
    })


def test_fenced_tool_json_result_caches_tool_calls_response(monkeypatch, tmp_path):
    api = _load_api_module()
    _setup(api, monkeypatch, tmp_path)
    fenced = '```tool_json\n{"tool":"get_weather","parameters":{"city":"北京"}}\n```'
    job = _claimed_job(api, fenced, "shape-key-fenced")
    resp = _post_result(api, job, fenced)
    assert resp.status_code == 200
    record = api.IDEMPOTENCY["shape-key-fenced"]
    assert record["status"] == "completed"
    cached = record["response"]
    choice = cached["choices"][0]
    assert choice["finish_reason"] == "tool_calls", "重放缓存必须与请求方同为 tool_calls"
    calls = choice["message"].get("tool_calls")
    assert calls and calls[0]["function"]["name"] == "get_weather"
    assert json.loads(calls[0]["function"]["arguments"]) == {"city": "北京"}


def test_plain_result_cache_usage_matches_request_path(monkeypatch, tmp_path):
    api = _load_api_module()
    _setup(api, monkeypatch, tmp_path)
    job = _claimed_job(api, "普通答案", "shape-key-plain")
    resp = _post_result(api, job, "普通答案")
    assert resp.status_code == 200
    cached = api.IDEMPOTENCY["shape-key-plain"]["response"]
    route = api._build_model_route(
        {"id": "rm", "name": "R", "owned_by": "u", "api": "browser", "capabilities": {}},
        domain="custom.example", url="https://custom.example/chat", selectors={},
    )
    expected, _ = api.build_browser_response_payload(api.BROWSER_JOBS[job["id"]], route)
    assert cached["usage"] == expected["usage"]
    assert cached["choices"][0]["message"] == expected["choices"][0]["message"]
    assert cached["choices"][0]["finish_reason"] == expected["choices"][0]["finish_reason"]