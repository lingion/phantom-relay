# phantom-relay v2.6.0

> First tagged release: protocol correctness, billing accuracy, and a linear-time snapshot hot path.

## Fixes

- Normalization and token estimation no longer operate on double-escaped literals, so filtering and size estimates see the real text.
- Terminal streaming `tool_calls` are delivered as tool calls instead of leaking into assistant prose.
- `prompt_tokens` is estimated from the actual prompt instead of copying the output estimate.
- Malformed request bodies return a structured 400 instead of a 500.
- Nested `parameters` objects survive extraction intact (the previous regex truncated them).
- Idempotent replays return the original stored result instead of forking a second job.
- `stream_options.include_usage` is now implemented: the final SSE chunk carries real usage when requested.

## Performance

- Incremental snapshot overlap scanning is now KMP-based and linear: a 50 KB rewrite went from 909 ms to 80 ms, verified byte-identical against the previous algorithm on 3,000 randomized samples.
- Key-name normalization uses an LRU cache: 99.3 ms to 62.1 ms per delta batch.

## Verification

- Tests: pytest 407 passed, 13 skipped, 0 failed (7 new regression files, 35 new cases; all local mocks).
- Extension manifest version 2.5.17 is unchanged in this release; the release covers the relay server.

---

# phantom-relay v2.6.0

> 首个正式版本:协议正确性、计费准确性与线性时间的快照热路径。

## 修复

- 归一化与 token 估算不再作用于双重转义字面量,过滤与体积估算看到真实文本。
- 流式终局 `tool_calls` 按工具调用交付,不再泄漏进助手正文。
- `prompt_tokens` 按真实输入估算,不再复制输出估值。
- 畸形请求体返回结构化 400,不再 500。
- 嵌套 `parameters` 对象完整保留(旧正则截断问题消除)。
- 幂等重放返回原存储结果,不再分裂出第二个任务。
- 补实现 `stream_options.include_usage`:请求时最后一个 SSE 块携带真实用量。

## 性能

- 快照增量重叠扫描改 KMP 线性算法:50 KB 重写 909 ms 降至 80 ms,3000 组随机样本与旧算法逐字节等价。
- 键名归一化加 LRU 缓存:每批 delta 99.3 ms 降至 62.1 ms。

## 验证

- 测试:pytest 407 通过、13 跳过、0 失败(新增 7 个回归文件 35 用例,全部本地 mock)。
- 浏览器扩展 manifest 版本 2.5.17 本次不变;本版本覆盖 relay 服务端。