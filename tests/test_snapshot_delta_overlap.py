# tests/test_snapshot_delta_overlap.py
"""回归:快照增量的最长后缀-前缀重叠计算必须线性时间且语义不变。

根因复现:stream_snapshot_delta 兜底分支从 max_len 到 1 逐个 n 比较
previous[-n:] == incoming[:n], 每次比较 O(n), 总体 O(n^2)。页面整体重写
长答案(无重叠)时 50KB 快照单次 909ms, 且整段运行在 BROWSER_LOCK 内,
阻塞所有并发请求与心跳。改用 KMP 前缀函数一次线性扫描求最长重叠,
语义与逐 n 扫描逐字节等价。
"""
import importlib.util
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _load_api_module():
    spec = importlib.util.spec_from_file_location(
        "phantom_snapshot_delta", ROOT / "server" / "api_server.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


api = _load_api_module()


def test_suffix_prefix_overlap_semantics_preserved():
    assert api.stream_snapshot_delta("hello again", "again and more") == " and more"
    assert api.stream_snapshot_delta("apple", "orange") == "orange"
    assert api.stream_snapshot_delta("你好", "你好世界") == "世界"
    assert api.stream_snapshot_delta("hello world", "hello") == ""
    assert api.stream_snapshot_delta("", "new") == "new"
    assert api.stream_snapshot_delta("same", "same") == ""


def test_longest_overlap_wins_over_shorter():
    # previous 尾部 "abab" 与 incoming 头部 "abab" 重叠 4, 而不是 2
    assert api.stream_snapshot_delta("xxabab", "ababYY") == "YY"


def test_overlap_larger_than_previous_is_capped():
    assert api.stream_snapshot_delta("ab", "abab") == "ab"


def test_large_non_overlapping_rewrite_is_fast():
    prev = ("旧答案段落内容甲。" * 6000)[:50000]
    inc = ("新答案段落内容乙。" * 6000)[:50000]
    start = time.perf_counter()
    delta = api.stream_snapshot_delta(prev, inc)
    elapsed = time.perf_counter() - start
    assert delta == inc
    # 基线 O(n^2) 实测 909ms; 线性实现应在几十 ms 内。阈值放宽到 250ms
    # 抵御机器噪声, 仍足以在退回平方实现时变红。
    assert elapsed < 0.25, f"50KB 无重叠重写耗时 {elapsed*1000:.0f}ms, 疑似退回 O(n^2)"


def test_large_partial_overlap_correct_and_fast():
    base = ("段落内容。" * 10000)[:50000]
    tail = base[-20000:]
    inc = tail + "新增结尾"
    start = time.perf_counter()
    delta = api.stream_snapshot_delta(base, inc)
    elapsed = time.perf_counter() - start
    assert delta == "新增结尾"
    assert elapsed < 0.25