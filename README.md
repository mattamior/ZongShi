# ZongShi — X 账号风格研究与内容工作台

本仓库研究 X 对标账号的**发帖**风格，产出可复算的规范、生成提示词与稿件，并保留真实账号的发布匹配、互动和指标回收工具。回复语料只作背景，不进入发帖规范。当前对标账号两个：[高水水（互～）](https://x.com/FKFKFKFKFKTB)（主对标，时政 / 八卦 / 日常）与 [香港老雷](https://x.com/btcmos)（2026-11-10 新增，美股 / BTC / AI）。

## 当前状态（2026-12-04 同步）

- 研究主线 P0–P2 已完成：主对标可取得的原创帖语料共 **298 条**，覆盖 2026-10-20 至 11-06；已产出规范与自评样稿。账号更早的原创帖未取得，已停止追补，不宣称覆盖全部历史。**2026-12-09 复查：主对标 @FKFKFKFKFKTB 已被 X 封禁（接口返回 `User is suspended`），298 条为最终存量，不再增长。**
- 第二个对标账号 **@btcmos（香港老雷）** 于 2026-11-10 加入：首采 2026-10-20 至 11-10 的 514 条原创帖，2026-12-09 重爬补到 **935 条**（至 12-09，粉丝 73.3k）；评分页合并展示 812 条并对 298 条旧帖评分，新补的 434 条待在评分页补分。
- 2026-11-10 晚场 29 条被 Principal 整体退回（新闻复述 + 万能反问），已标废弃；2026-11-11 按 9–10 分帖语气重写 **24 条**（14:00–19:45，全部挂 `@grok`），审稿站 607 条已上线；未发布、未排期。
- 已有真实账号的内容与台账：2026-11-06 交接记录中的昵称为 **lapplax**、handle 为 **@MattDjj**；原计划 `ZongShi（互～） / AI 弄潮儿` 已作废。账号资料、指标及接口可用性均为历史快照，本次未在线复测。
- 目标是将该号的发帖、互动与增长交由 **mt.ai** 接管；内容方向已定为**时政 / 日常评论**，增长为首要目的。
- 2026-12-04 全量采集并分析第四个账号 **@suikakoori（西瓜冰，35.76 万粉）**：纯图片、零文案、单一虚拟形象；在线 85 条（12-09 复核：+1 条 12-08 新帖）+ 从第三方归档恢复 10 条被删帖，逐帖视觉标注（AI 判定、服装/场景/情绪）与量化分析见 [docs/suikakoori-20261204/](docs/suikakoori-20261204/)，增量复核见 [UPDATE-20261209.md](docs/suikakoori-20261204/UPDATE-20261209.md)。该号不作为起草对标账号，只做画像研究。
- 2026-12-04 起为 **@Langbaby719 / @Wolfbaby719** 开持续抓取：每小时增量取新帖，图片存原图、视频存最高码率 MP4，落 [data/target/watch/](data/target/watch/)（**媒体文件只在本地，不入库**，仓库只提交 json/csv/manifest 与校验清单）。这两个号删过大量帖子：在线只余 5 + 4 条，已从 x-sou 镜像与 Wayback 快照补回 **5 + 18 条**（另有 15 条 Wayback 快照因限流排队）；恢复记录单独放 `recovered/`，不混进线上统计，逐条清单见 [data/target/watch/deleted-summary.md](data/target/watch/deleted-summary.md)。
- **交接尚未完成，周一（2026-11-09）继续**（用户 2026-11-07 确认）。接管说明见 [HANDOVER.md](HANDOVER.md)。现有脚本和历史动作记录不能视为接管已完成或当前自动化正在运行。
- 2026-12-01 一次性采集第三个账号 **@b4s7s3（ペレ，日语「1 分钟反转短篇」）**：主贴阅读量 ≥100 万的 **43 组**帖子，整条取回「主贴＋回复1＋回复2＋收尾」，产出 Markdown / Word / Excel 三份文档；同窗口另取 10 万–50 万 30 条、50 万–100 万 13 条，同样整条成文（[docs/b4s7s3-20261201/](docs/b4s7s3-20261201/)）。该号按三段式连载，回复段不进独立时间线，必须整条取回；收尾分两种：31 条是致谢文字、12 条没有自己的文字（引用转发到另一篇故事，标了类型和指向）。接口只能回溯到 2026-10-12，更早约 7 周未取得，已在文档内标注。

## 当前产物

| 产物 | 用途 |
|---|---|
| [STYLE.md](STYLE.md)、[style/target-style.json](style/target-style.json) | 298 条原创帖的风格结论、机器可读规则与指标 |
| [style/prompt.md](style/prompt.md) | 帖子生成提示词与配比自检要求 |
| [style/new-account.json](style/new-account.json) | 账号接口资料、已作废的人设方案与身份边界 |
| [data/target/posts-merged/posts.jsonl](data/target/posts-merged/posts.jsonl) | 去重后的 298 条原创帖；同目录保留 `post-stats.json` |
| [data/target/accounts.json](data/target/accounts.json)、[data/target/btcmos-20261110/](data/target/btcmos-20261110/) | 对标账号清单；@btcmos 的 514 条原创帖、原始分页与采集元数据 |
| [data/target/20261105T-posts/](data/target/20261105T-posts/)、[data/target/20261105T1052Z/](data/target/20261105T1052Z/)、[data/target/timeline-api/](data/target/timeline-api/) | 镜像与登录态时间线采集留档；均有覆盖边界 |
| [data/eval/](data/eval/)、[guard/banned.md](guard/banned.md)、[guard/check_text.py](guard/check_text.py) | 三批样稿、自评报告与出稿前硬拦截 |
| [data/drafts/](data/drafts/) | 稿件库；每条用「`### id 时段·模板·字数` + 代码块」排版，便于整条复制；稿件日期不证明已排期或已发布 |
| [scripts/fetch_news.py](scripts/fetch_news.py) | 手动获取当日热榜，为时事稿保留来源 |
| [scripts/collect_threads.py](scripts/collect_threads.py)、[scripts/build_report.py](scripts/build_report.py)、[scripts/archive_manifest.py](scripts/archive_manifest.py) | 按阅读量挑原帖、用 `/2/thread` 整条取回对话链，导出 md/docx/xlsx；样本见 [docs/b4s7s3-20261201/](docs/b4s7s3-20261201/) |
| [data/target/b4s7s3-20261201/](data/target/b4s7s3-20261201/) | @b4s7s3 采集存档：164 页原始分页、88 组对话链原始响应与合并结果；`manifest.json` 记全部校验和，`README.md` 记口径与复算命令 |
| [scripts/match_published.py](scripts/match_published.py)、[data/scheduled/published.jsonl](data/scheduled/published.jsonl) | 已发帖与稿件匹配；现有台账仅覆盖当时首屏可见的 4 条 |
| [scripts/collect_metrics.py](scripts/collect_metrics.py)、[data/metrics/snapshots.jsonl](data/metrics/snapshots.jsonl) | 帖子互动与账号指标历史快照；查看数可能缺失 |
| [scripts/engage.py](scripts/engage.py)、[data/growth/](data/growth/) | 已有搜索扫描、点赞、关注工具和历史台账；回关工具 `follow_back.py` 已废弃，勿用 |
| [site/](site/) | 审稿站：`index.html` 审全部历史稿件（四态标记、标签出处、配图、顶部图表、导入导出），`target.html` 给两个对标账号共 812 条帖子打 0–10 分（账号页签切换） |
| [docs/suikakoori-20261204/](docs/suikakoori-20261204/) | @suikakoori 全量分析：REPORT.md、逐帖索引页 index.html、图表、84 条全家福 |
| [scripts/collect_archive.py](scripts/collect_archive.py)、[scripts/fetch_media.py](scripts/fetch_media.py) | 从 xgather 归档补回已删帖、下载媒体与视频抽帧 |
| [scripts/watch_accounts.py](scripts/watch_accounts.py)、[scripts/recover_archive.py](scripts/recover_archive.py)、[data/target/watch/](data/target/watch/) | 两个账号的持续增量抓取与删帖恢复：线上帖子、镜像补回的已删帖、图片/视频本地存档、`index.csv` 与校验和清单；每小时由 DSH 定时任务执行 `--all` |
| [scripts/analyze_account.py](scripts/analyze_account.py)、[scripts/merge_visual.py](scripts/merge_visual.py)、[scripts/build_charts.py](scripts/build_charts.py)、[scripts/build_gallery.py](scripts/build_gallery.py) | 账号统计、视觉标注合并、图表与索引页生成 |
| [HANDOVER.md](HANDOVER.md) | mt.ai 接管说明、历史技术限制与未决问题 |
| [PLAN.md](PLAN.md) | 当前进度摘要与早期方案；历史回复策略、配额不作为当前执行参数 |

## 本地复核

以下命令只做本地统计与文本检查，不触达账号；检查通过不代表事实已核实或发布效果已验证。

```bash
python3 scripts/analyze_posts.py data/target/posts-merged/posts.jsonl
python3 guard/check_text.py --file data/drafts/2026-11-07_08.jsonl
```

```bash
python3 scripts/analyze_account.py --capture data/target/suikakoori
python3 scripts/merge_visual.py
python3 scripts/build_charts.py --out docs/suikakoori-20261204/charts
python3 scripts/build_gallery.py --out docs/suikakoori-20261204
```

批量出稿后另用 `scripts/analyze_gap.py` 对照语料检查分布，调用方式见脚本头。

## 审稿页（site/）

```bash
python3 site/fetch_images.py               # 抓新闻配图（原文 og:image 优先，取不到用图片搜索兜底）
python3 site/build_target.py               # 生成对标账号评分页 site/target.html（读 accounts.json，当前 812 条）
python3 site/plan_dedupe.py                # 按正文去重：逐字或几乎一样的帖子只留一条，其余标记「重复」
python3 site/build_site.py                 # 读 data/drafts/*.jsonl，生成 site/index.html（数据内嵌）
python3 site/serve.py 8777                  # 静态服务 + GET/POST /api/state + POST /save（直接写仓库文件）
# 打开 http://127.0.0.1:8777/index.html
python3 site/build_dist.py                 # 打包 site/dist（页面 + 样式 + 配图 + noindex 头 + _worker.js）
npx wrangler pages deploy site/dist --project-name zongshi-review
# 线上 https://zs.lapplax.com（自定义域）＝ https://zongshi-review.pages.dev（Pages 项目 zongshi-review，生产分支 main）
```

- 顶部导航在「稿池 / 对标评分」之间切换；工具栏单行、图表独立成行不吸顶，卡片区与图表同宽（1180px）。
- 覆盖 `data/drafts/*.jsonl` 里所有日期，可用「全部日期」筛选；顶部四张图是按状态/日期/题材/字数统计，标完即时更新。
- 四颗按钮对应四种结论：**复制 = 合格（自动标记已用）**、**重复 = 与已发内容撞车**、**废弃 = 不合格**、**编辑 = 优化（就地改完保存）**。
- 每张卡显示编号、时段、来源（选定/备选/池）、题材、类型、问句/陈述、字数，以及出处标题和原文链接；稿件不分账号（2026-11-09 起取消号 A/号 B 分配）。
- 单条想指定配图：在 `data/drafts/image_overrides.json` 里加 `"<id>": {"q": "搜索关键词", "credit": "百度图片"}`（也可用 `url` 钉死），再跑 `fetch_images.py`。
- 配图是新闻图：先取原文 `og:image`，取不到用图片搜索兜底，仍没有就不配图（日常观察类本来没有）。图片放正文右侧、点击看大图，图下标注「原文 / 百度图片（非原文配图）」；**「复制图片」与正文「复制」是两颗独立按钮**。
- 状态（已用/废弃/改动/配图）存在浏览器 localStorage；点「保存到仓库」直接把 `data/drafts/review.json` 写进仓库（需要 `site/serve.py`），也可「导出」下载。
- 手机（≤760 px）：顶栏两行不吸顶、数字卡三列网格、图表默认收进「统计」、筛选下拉与按钮换行排列（任何宽度都不横滑）、列表单列。
- 页面排版与图表对齐 mt.ai 看板：顶栏 + 状态徽章、KPI 数字卡（带占比进度条）、四张带坐标轴的图表（状态环图 / 按日期 / 题材排行 / 字数分布）、吸顶工具栏、两栏稿件列表；评分页同款。图表是自绘 SVG，不引图表库。
- 状态（已用/废弃/重复/改动/配图/评分）**双向同步**：页面启动先 `GET /api/state` 拉线上状态，之后每次标记都会 `POST /api/state` 写回（800ms 防抖）。线上由 `site/worker.js`（部署成 `_worker.js`）+ KV `ZS_STATE` 承载；本地 `site/serve.py` 提供同形状接口，直接读写仓库文件。localStorage 只是离线缓存。
- 仓库 ↔ 线上用 `scripts/sync_state.py`：`pull` 把线上状态并回 `data/drafts/review.json` 与 `data/eval/target-ratings.json`（保留原有顺序，只追加新 id）；`push` 把仓库状态推到线上（`--replace` 整段覆盖）。`show` 只看线上摘要。
- `build_dist.py` 仍会把仓库状态注入页面（`window.__ZS_SEED__`）作为离线兜底：接口不可用时按仓库状态渲染。线上带 `X-Robots-Tag: noindex`，但知道 URL 的人仍可打开；`/api/state` 无鉴权，最坏情况是被改写标记，可用 `push --replace` 从仓库恢复。
- 快捷键：`j`/`k` 切换、`c` 复制、`d` 重复、`x` 废弃、`e` 编辑。
- 顶部「隐藏重复」默认勾选：`plan_dedupe.py` 把正文逐字/近似重复的帖子（优先留选定、备选，其次按时间）预置为「重复」并隐藏；同主题换角度的帖子不算重复。取消勾选或把状态筛成「重复」才看得到。
- 必须用 http 打开：`file://` 下浏览器不给剪贴板权限，复制会失败。

## 对标账号评分（site/target.html）

- 账号页签「全部 / 高水水（互～） / 香港老雷」切换范围，KPI 与图表跟着变；每张卡带账号徽章。当前共 812 条（主对标 298 + 香港老雷 514），逐条打 0–10 分，状态存 `localStorage: zs-target-ratings`，可导出 `target-ratings.json`。
- 新增对标账号：往 `data/target/accounts.json` 加一条（handle、显示名、原创帖 JSONL），再跑 `python3 site/build_target.py`；采集用 `python3 scripts/collect_target.py --handle <handle> --account-id <id> --since YYYY-MM-DD --output-dir data/target/<name>`。
- 没耐心逐条打时点「按展示补分」：只补未评分的，用满 1–10 分——≥100 万→10、50–100 万→9、20–50 万→8、10–20 万→7、5–10 万→6、1–5 万→5、1000–1 万→4、100–1000→3、10–100→2、<10→1；已评的不动。也可以把导出文件给我，跑 `python3 scripts/fill_ratings.py <导出.json>`（默认两个账号都补，`--account btcmos` 可限定；结果 `data/eval/target-ratings-filled.json`）。
- 点「保存到仓库」会把 `data/eval/target-ratings.json` 直接写进仓库（需要 `site/serve.py`）；也可导出后手动放。拿到后，跑 `python3 scripts/style_priority.py data/eval/target-ratings.json`，生成 `data/eval/target-priority.json`：按分数排序的正文 + 高分帖的长度/行数/问句/带图画像；结果按账号分在 `accounts.<key>`，顶层 `ranking` 是合并清单。
- **起草只参考评分 >4 分的帖子**：`python3 scripts/style_priority.py data/eval/target-ratings.json` 默认按 `--min 4` 过滤，输出里的 `ranking` 就是可参考清单；`profile` 用作长度和句式基准，只统计 ≤90 字的帖子（对标账号少数 300+ 字爆料长文不进基准，`profile_n` 是计入条数）。

## 已定边界

- 借用表达结构，不复制对标账号的具体事件和断言；争议内容须有公开来源，无来源不写事实断言。
- 原创正文 ≤90 字、非空行 ≤6 行；不写依赖配图才成立的内容；来源保存在稿件元数据中。
- 长文复盘体裁继续延后；不编造学历、战绩、机构或个人经历，不做固定自称。
- 选题不由简介推导；内容方向沿用已定的时政 / 日常评论。
- 本仓库未建设完整自动发送闭环，接管优先复用 mt.ai；继续运营前核对账号、授权、写权限与台账，避免重发。文档同步不启动发布、互动或资料修改。

## Agnir Project Instructions

本项目的规范激活与操作说明位于 [AGNIR.md](AGNIR.md)。本节仅作为向后兼容的定位入口。
