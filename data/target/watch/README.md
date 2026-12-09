# 持续抓取存档：@Langbaby719 / @Wolfbaby719

2026-12-04 起由 `scripts/watch_accounts.py` 增量抓取这两个账号：每次只追加没见过的帖子，
把图片按 `name=orig`、视频按最高码率 MP4 下载到本地，并维护可核对的索引。
同一条命令还会跑一遍删帖恢复（`scripts/recover_archive.py`），把已经不在时间线上的帖子从
第三方镜像里补回来。

## 目录结构

```
data/target/watch/
├── accounts.json            # 抓取清单：handle、数字 id、目录名
├── langbaby719/
│   ├── posts.jsonl          # 线上抓到的帖子，一行一条完整 FxTwitter 原始字段，只追加
│   ├── index.csv            # 人工查看用：时间、正文、互动数、本地文件
│   ├── state.json           # 最近一次运行、总条数、最新/最旧帖子
│   ├── runs.jsonl           # 每次运行一条：新增数、下载字节数、失败数、恢复数
│   ├── missing.jsonl        # 抓过之后从时间线消失、且镜像里也没有的帖子
│   ├── media/               # 线上帖子的图片/视频 + manifest.json（sha256、宽高、时长）
│   └── recovered/           # 从镜像补回的已删帖
│       ├── posts.jsonl      # 每条带 source 字段（x-sou mirror / wayback machine）
│       ├── index.csv        # 同上的查看版；`repost` 列标出转推（RT @原号），空表示本人帖
│       ├── manifest.json    # 帖子 → 文件；含失败原因与"仅封面"标记
│       ├── media/           # 补回的图片/视频；视频取最高清 MP4
│       ├── raw/             # Wayback 的原始 JSON 快照（证据留档）
│       └── retweets-dropped-20261204.json  # 12-04 旧口径下丢弃的转推 id（留作追溯）
└── wolfbaby719/             # 结构同上
```

`recovered/` 与线上记录严格分开：`posts.jsonl` 里的 `source` 永远不是"线上抓取"，
不会和实时时间线混在一起统计。逐条可读清单见 [deleted-summary.md](deleted-summary.md)。

## 两个恢复来源

| 来源 | 拿到什么 | 限制 |
|---|---|---|
| [x-sou.com](https://x-sou.com) 镜像 | 帖子正文、时间、原始 `video.twimg.com` / `pbs.twimg.com` 直链（详情页） | 只覆盖它爬过的那段时间；当前对这两个号分别有 18 / 5 条 |
| [Wayback Machine](https://web.archive.org) | 状态页的 syndication JSON：正文、时间、媒体 variants（含 4K MP4） | 只有被存档过的状态页；archive.org 会限流（429），每小时最多补 20 条，退回后自动冷却 25 分钟 |

恢复出来的视频如果 CDN 已 403（原文件没了），会退一步保存 `*_poster.jpg` 封面帧，
并在 manifest 里标 `note: poster only`，不假装是完整视频。

**转推的口径（2026-12-05 起）**：恢复出来的转推照样入库，保留正文、时间、互动数和原帖链接
（行里 `repost: true`、`repost_of`、`repost_of_handle`），图片照常下载，**视频不下载**，
只存封面帧 `*_poster.jpg`，媒体条目记 `status: skipped`、`note: repost; video not downloaded`。
12-04 曾按"完全不存转推"处理过一批（`retweets-dropped-20261204.json` 里那 25 个 id），
改口径后这些快照会被重新抓回。

下载失败的媒体会在后续运行里自动重试：同一文件累计最多 6 次、每次至少间隔 6 小时，
重试结果记在 `recovered/media/.retries.json`（`posts.jsonl` 保持只追加，
manifest / index.csv 由它和重试记录合并生成）；6 次都失败就标 `permanent_failure`，不再尝试。

## 口径与限制

- 线上数据源是公开的 FxTwitter 接口，不带登录态、cookie 或 token；接口只回传它愿意给的帖子，
  所以这是尽力而为的存档，不宣称"完整历史"。
- 线上抓取只存账号本人的帖子和回复（`with_replies=1`，过滤掉别人帖子的父级行），不存转推；
  Wolfbaby 时间线里大量是转推，这些不计入线上 `posts.jsonl`。线上是"持续流水"，转推会淹没
  原创；`recovered/` 是"已删除的留存"，所以转推按正文＋封面保留（见上）。
- 图片走 `?name=orig` 原图；视频取可选码率里最高的 MP4（竖屏 4K 单条约 5–40 MB）。
- 每个文件都校验：图片检查 content-type，视频检查 MP4 `ftyp` 头并用 ffmpeg 解一帧；
  校验不通过就删掉记 failed，下次运行重试，同一文件最多重试 6 次。
- 已存在的文件不会重复下载；重复运行是幂等的，锁文件保证两次运行不会重叠。
- `missing.jsonl` 只有在该次扫描真正走到时间线尽头时才会写；抓取之前就被删、又没被任何镜像
  爬到的帖子，无法恢复。

## 常用命令

```bash
python3 scripts/watch_accounts.py --all                  # 抓线上 + 恢复删帖（定时任务跑的就是这条）
python3 scripts/watch_accounts.py --handle Langbaby719   # 只处理一个账号
python3 scripts/watch_accounts.py --all --dry-run        # 只看会新增多少，不写盘
python3 scripts/watch_accounts.py --all --wayback-limit 0  # 跳过 Wayback，只跑线上 + x-sou
python3 scripts/recover_archive.py --all                 # 只做删帖恢复
python3 scripts/build_deleted_summary.py                 # 重建 deleted-summary.md（恢复运行后会自动重建）
```

## 新增账号

在 `accounts.json` 的 `accounts` 里加一项，`handle` 和数字 `id` 必填（`id` 可从
`https://api.fxtwitter.com/<handle>` 取），然后照常运行即可。

## 定时任务

DSH 定时任务每小时运行一次 `--all`，在 GUI 的定时任务列表里可以暂停或改频率。
抓取本身不依赖模型：任何 cron/launchd 直接执行同一条命令也能工作。
