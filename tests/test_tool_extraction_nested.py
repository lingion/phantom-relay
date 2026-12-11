# tests/test_tool_extraction_nested.py
"""回归:裸 JSON 工具调用的嵌套 parameters 必须完整解析。

根因复现:_BARE_JSON_PATTERN 用非贪婪 \\{[\\s\\S]*?\\} 匹配 parameters,
遇到嵌套对象在第一个 '}' 截断, json.loads 失败后 continue, 整个调用被丢弃。
模型不带 fences 直接输出 {"tool":...,"parameters":{"a":{"b":1}}} 时工具调用
静默丢失, 响应退化为纯文本。
"""
import json

from server.protocol import extract_tool_calls


def test_bare_json_with_nested_parameters_is_extracted():
    text = '{"tool":"run","parameters":{"opts":{"retry":3},"cmd":"ls"}}'
    calls = extract_tool_calls(text)
    assert len(calls) == 1
    assert calls[0].function_name == "run"
    assert json.loads(calls[0].arguments) == {"opts": {"retry": 3}, "cmd": "ls"}


def test_bare_json_with_deeply_nested_parameters():
    text = '{"tool":"cfg","parameters":{"a":{"b":{"c":[1,2,{"d":true}]}}}}'
    calls = extract_tool_calls(text)
    assert len(calls) == 1
    assert json.loads(calls[0].arguments) == {"a": {"b": {"c": [1, 2, {"d": True}]}}}


def test_bare_json_with_surrounding_prose_still_extracted():
    text = '好的, 我来调用工具:\n{"tool":"run","parameters":{"opts":{"retry":3}}}\n以上。'
    calls = extract_tool_calls(text)
    assert len(calls) == 1
    assert json.loads(calls[0].arguments) == {"opts": {"retry": 3}}


def test_bare_json_flat_parameters_unchanged():
    text = '{"tool":"plus_one","parameters":{"number":"5"}}'
    calls = extract_tool_calls(text)
    assert len(calls) == 1
    assert calls[0].function_name == "plus_one"
    assert json.loads(calls[0].arguments) == {"number": "5"}


def test_bare_json_with_string_braces_not_miscounted():
    text = '{"tool":"echo","parameters":{"msg":"a } b { c"}}'
    calls = extract_tool_calls(text)
    assert len(calls) == 1
    assert json.loads(calls[0].arguments) == {"msg": "a } b { c"}


def test_broken_bare_json_still_returns_empty():
    assert extract_tool_calls('{"tool":"exec","parameters":{"a":') == []


def test_fenced_still_wins_over_bare():
    text = '```tool_json\n{"tool":"exec","parameters":{}}\n```\n{"tool":"search","parameters":{}}'
    calls = extract_tool_calls(text)
    assert len(calls) == 1
    assert calls[0].function_name == "exec"