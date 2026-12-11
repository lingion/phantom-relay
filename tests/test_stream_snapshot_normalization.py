# tests/test_stream_snapshot_normalization.py
"""回归:快照归一化必须处理真实换行/空白,而不是字面反斜杠转义序列。

根因复现:normalize_stream_snapshot 与 approx_tokens 中的字符串字面量被双重
转义('\\n' 写成了 '\\\\n'),导致按行过滤思考状态行/AI 免责声明_footer 全部失效,
中文 token 估算的 CJK 区间比较也永远为假。
"""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_stream_normalization", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load_api_module()


def test_normalize_removes_chinese_thinking_status_line():
    assert api.normalize_stream_snapshot("正在思考...\n实际答案") == "实际答案"


def test_normalize_removes_english_thinking_status_line():
    assert api.normalize_stream_snapshot("thinking...\nreal content") == "real content"


def test_normalize_removes_ai_disclaimer_footer():
    text = "答案\n本回答由AI生成，内容仅供参考，请仔细甄别。"
    assert api.normalize_stream_snapshot(text) == "答案"


def test_normalize_preserves_real_multiline_markdown():
    text = "# 标题\n- 列表\n```\ncode\n```"
    assert api.normalize_stream_snapshot(text) == text


def test_normalize_converts_nbsp_and_strips_zero_width_space():
    assert api.normalize_stream_snapshot("a\u00a0b\u200b") == "a b"


def test_normalize_trims_leading_and_trailing_blank_lines():
    assert api.normalize_stream_snapshot("\n\n答案\n\n") == "答案"


def test_normalize_handles_crlf_line_endings():
    assert api.normalize_stream_snapshot("思考中\r\n答案\r\n") == "答案"


def test_approx_tokens_counts_cjk_characters():
    # 4 个汉字 + " hello"(6 个非 CJK 字符): 4/1.5 + 6/4 = 4.166 -> 4
    assert api.approx_tokens("你好世界 hello") == 4


def test_approx_tokens_pure_ascii_unchanged():
    assert api.approx_tokens("hello world!") == 3