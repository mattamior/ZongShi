# @b4s7s3 采集存档（2026-12-01）

一次性快照，用于离线复算与交付核对。原始响应与加工结果都在本目录，`manifest.json` 记录每个文件的 SHA-256 与来源元数据。

## 目录

| 路径 | 内容 |
|---|---|
| `source/pages/page-*.json` | 时间线原始分页，164 页（每页保留上游原样响应） |
| `source/progress.json` | 翻页游标、终止原因（`empty_page_with_continuation_cursor`） |
| `authored.jsonl` | 本人状态 920 条（回复 769 / 原创 151），含转发已剔除 |
| `originals.jsonl`、`replies.jsonl`、`reposts.jsonl` | 上述按类型拆分 |
| `threads/<root_id>.json` | 每个候选主贴的 `/2/thread` 原始响应 |
| `threads-tail/<root_id>.json` | 从第 3 段再取一次的原始响应，用于修正收尾分支 |
| `threads.jsonl` | 合并后的 88 组记录：`root_id`、`root_views`、`parts[]`（含 `quote`） |
| `collection.json` | 采集元数据（账号、页数、数量、终止原因、覆盖说明） |
| `manifest.json` | 全量校验和与派生统计，由 `scripts/archive_manifest.py` 生成 |

## 口径与边界

- 只走 FxTwitter 公开接口（`/2/profile/{id}/statuses`、`/2/thread/{id}`），无 Cookie、无 token。
- 时间线只能回溯到 2026-10-12；更早约 7 周（账号 2026-08-21 注册起）未取得，`api_cursor_exhausted=false`。
- 阅读量是采集当时的值，会随发布继续增长；文档里的数字不是当前值。
- 88 组中含 2 组主贴不足 10 万的边界样本，用于核对阈值；对外文档只用 86 组。

## 复算

```bash
python3 scripts/archive_manifest.py --capture-dir data/target/b4s7s3-20261201 \
    --handle b4s7s3 --docs-dir docs/b4s7s3-20261201
python3 scripts/collect_threads.py --timeline data/target/b4s7s3-20261201/authored.jsonl \
    --account-id 2090801756053876736 --out-dir data/target/b4s7s3-20261201 \
    --tail-dir data/target/b4s7s3-20261201/threads-tail --reparse
```

`--reparse` 只读本地原始响应，不触网；重跑后 `threads.jsonl` 与文档可再生成。