# Monitor — 信息采集工作台

按 `monitor.md` 的 MVP 要求实现：

- **Step 1**：点击「开始爬取」，需要登录时会打开浏览器、轮询登录状态，成功后自动开始持续采集；
- **Step 2**：标题和楼主正文合计达到剪枝词阈值才跳过整帖，回复保留；
- **Step 3**：图片 OCR 转文字（开源库 RapidOCR），输出时注明「图片提取文字：」；
- **Step 4**：监视模式支持 NGA、百度贴吧、小红书和 QQ 空间的实际来源。贴吧同时保留本地示例作为可选来源。

技术栈：Python 后端（FastAPI + Playwright + requests + RapidOCR）+ Electron 风格前端（`main.js` / `preload.js` / `renderer/`），
也可以不经 Electron 直接用浏览器打开 `http://127.0.0.1:8765`。

功能完成情况和各平台当前的采集范围见 [开发进展报告](开发进展报告.md)。

---

## 目录结构

```
monitor/
├── monitor.md                 # 需求文档（只读，勿动）
├── README.md
├── requirements.txt
├── config/
│   ├── default.json           # 默认配置（storage_root、爬取参数、屏蔽关键词、OCR 等）
│   ├── settings.json          # 用户覆盖配置（首次在控制台保存设置时生成）
│   └── auth/                  # 各平台登录态（运行期生成，已 gitignore）
│       └── nga/               #   cookies.json
├── backend/
│   ├── core/                  # 基础设施：设置、数据模型、文件工具、BBCode 工具
│   ├── platforms/             # 不同平台的「登录 + 爬取」脚本（与引擎解耦）
│   │   ├── base.py            #   PlatformAdapter 抽象接口 + LoginStatus
│   │   ├── registry.py        #   平台注册表
│   │   ├── browser_login.py   #   通用：Playwright 唤起窗口 → 轮询 Cookie → 保存登录态
│   │   └── nga/
│   │       ├── login.py       #   NGA 登录脚本（只负责登录态）
│   │       ├── crawler.py     #   NGA 爬取脚本（用 Cookie 直接 HTTP，不需要浏览器）
│   │       ├── parser.py      #   NGA 响应解析（JSON 为主，HTML 兜底）
│   │       └── adapter.py     #   组合登录 + 爬取，实现 PlatformAdapter
│   ├── crawler/               # 持续爬取引擎（轮次循环、去重、调度）
│   ├── cleaning/              # 清洗脚本：关键词过滤器 + 剪枝管线
│   ├── ocr/                   # OCR 脚本：RapidOCR 封装 + 图片文字提取工序
│   ├── output/                # 输出脚本：渲染 Markdown、OCR 文本注明、写索引
│   ├── storage/               # storage 目录约定管理
│   └── api/                   # FastAPI 接口 + 静态前端托管
├── frontend/                  # Electron 风格前端
│   ├── package.json
│   ├── main.js                # 主进程：拉起 Python 后端 + 创建窗口
│   ├── preload.js             # contextBridge 暴露 apiBase / 选目录能力
│   └── renderer/              # index.html / app.js / style.css
└── storage/                   # 默认数据目录（可在设置里改路径）
    └── nga/
        ├── raw/               # 原始数据
        │   ├── threads/<tid>.json
        │   ├── images/<tid>/…
    │   └── skipped.jsonl  # 旧版剪枝日志，仍可在界面查看
        ├── cleaned/threads/   # 工序 1：清洗 / 过滤后数据
        ├── ocr/threads/       # 工序 2：图片 OCR 后数据
        ├── output/            # 工序 3：最终输出
        │   ├── <YYYY-MM-DD>/<tid>_<slug>.md
        │   └── index.jsonl
        └── state.json         # 该平台爬取进度（已见 tid 等）
```

## 运行

Windows x64 用户可直接双击 `version/v1.exe`。程序内置 Python 后端和 OCR 模型，登录窗口可使用本机 Microsoft Edge。若已安装与 Playwright 匹配的 Chromium，则优先使用该 Chromium。桌面版设置保存在 `%APPDATA%\Monitor\config`，默认采集目录是 `%APPDATA%\Monitor\storage`。

从源码启动需要 Python 3.10+，Electron 开发模式还需要 Node.js。

```bash
# 1. Python 依赖
pip install -r requirements.txt
python -m playwright install chromium

# 2. 启动后端（同时在 http://127.0.0.1:8765 托管控制台页面）
python -m backend.api.server

# 3. 可选：Electron 外壳（会自己拉起后端）
cd frontend
npm install
npm start
```

## 使用流程

左侧导航提供话题监视、账号工作台、大型集体资金意向观察、人员观察、剪枝记录与设置。

在左侧「设置」中可用色盘调整背景、第一引导色和第二引导色，用滑块或数值输入调整 12–24 px 的界面字号。组件边框可选择圆润或方正，按钮和单行输入控件的高度可调整为各自字号的 1.0–3.0 倍，默认 1.618 倍。调整时实时预览，点击「保存外观」后重启也会生效。「恢复默认」可预览默认值，再保存即可应用到下次启动。

- **公开检索**通过平台公开搜索或网页索引查找候选。也可手动添加 GitHub、小红书、抖音、微博的公开主页，核验简介、页面显示的计数和近期动态。个别动态只提供标题和链接，日期缺失会单独标注。
- **公开互动**根据已核验动态中的可见评论汇总。评论者需具有可打开的主页链接，分组可手工修改。各条记录保留来源，平台没有返回作者或评论时显示实际状态。
- 在账号工作台展开「本机平台会话」可打开对应站点的独立登录窗口。采集复用用户在本机建立的单站点会话，清除会话后恢复访客范围。登录、验证和权限仍由站点决定。
- 搜索、主页和互动结果会自动写入 `accounts/` 的 Markdown。可编辑并将汇总报告导出到 `reports/accounts/`。

### 监视模式

页面顶部可切换平台。开始采集时会使用当前平台的来源设置，各平台在保存目录中使用独立子目录。

「采集趋势」显示本次任务从启动到当前时间或停止时间的累计曲线。累计处理等于已采集与已剪枝之和。可查看全程、近 15 分钟或近 1 小时，悬停折线图或用方向键查看对应时间点。启动新任务时，曲线从零开始。

| 平台 | 来源设置和采集方式 |
| --- | --- |
| NGA | 版块 ID，可登录或使用访客网页 |
| 百度贴吧 | 吧名、公开网页或本地示例、回复页数。公开网页遇到安全验证时会提示 |
| 小红书 | 公开关键词搜索或完整笔记链接，读取页面能提供的正文、图片和评论。可使用本机登录会话 |
| QQ 空间 | 公开空间链接、QQ 号或直接条目链接，按动态／日志／相册采集可读内容。可使用本机登录会话 |

示例条目在列表和 Markdown 中标明来源。

1. **开始爬取并登录**：点击「开始爬取」，未登录时会打开浏览器。手动完成 NGA 登录后，后端保存登录态、关闭登录窗口，并启动采集。「唤起窗口登录」也可单独使用。
   勾选「免登录采集」后会自动保存模式设置。可在设置中输入版块链接里的 `fid`。访客接口拒绝请求时，程序会尝试同一地址的普通网页。若网页也返回错误，控制台会显示此次请求的地址、状态码和 NGA 的提示。
2. **设置**：可修改 storage 保存路径、爬取间隔、每轮抓取数和屏蔽关键词。相对路径以程序数据目录为准，源码运行时以项目根目录为准。桌面版支持通过目录选择器设置绝对路径。
   选完目录会自动保存。手动输入后可回车或点「保存路径」，重启后会读回已保存的路径。采集中的任务会在当前轮次结束后切到新目录，已有数据仍在原目录。
3. **采集工序**：引擎依次拉列表、检查标题、抓取主题和分页回复、检查楼主正文、下载主楼和回复里的图片、执行 OCR 并输出。剪枝停止后续下载和识别，并写入保存路径下的 `pruned/topics/`。
4. **查看数据**：点击「已采集内容」中的条目预览 Markdown。各工序的 JSON 和最终输出可在所选 storage 路径下的 NGA 目录中查看。

### 资金意向和人员观察

- **资金意向观察**在单位目录按体量、行业、性质筛选，勾选单位并选择发布日期范围后采集官网。可补充自有单位、官网新闻或公告栏目，也可填写 RSS／Atom 地址。勾选只保留含资金意向词的内容，投资、融资、采购等关键词会作为保留依据。
- 官网的公告 PDF 链接和同站附件可用 PyMuPDF 提取原有文字层，参与意向匹配，也可作为高管线索来源。比亚迪等已接入范围内的官网在 HTTP 失败或候选为空时，自动用 Chromium 或本机 Edge 渲染，再解析实际页面和动态新闻卡片。
- **人员观察**可按行业、公司名称和姓名关键词查公开管理层资料及近期资讯。对于目录没有的公司，可填写官网管理层链接。公司官网读取公告内容，其他平台使用公开索引。每项来源都有状态，能查看候选证据链接、近期资讯、结果保存路径。
- 两个模式按次运行，Markdown 结果写入 `observations/<模式>/runs/`，界面重启后仍可查看最近一次。左侧「剪枝记录」可按模式复核，每条另存 Markdown。设置中的「剪枝只保留标题与链接」对新写入的记录生效。
- 账号、资金意向和人员观察都可点「停止」。后台停止安排新请求，等当前正在读取的页面或附件退出。上次已完成的结果可以继续查看。

## 架构说明（解耦方式）

- 桌面外壳、共享请求和两套页面分别位于 `frontend/main.js`、`frontend/renderer/shared/` 和 `frontend/renderer/pages/`。账号工作台的示例数据、工作流、界面渲染、事件处理和报告生成各有模块。
- 账号路由、公开资料读取和报告写入分别在 `backend/api/accounts.py`、`backend/accounts/` 和 `backend/output/account_report.py`。站点页面解析由账号和话题模块共用。
- 监视模式的来源字段在 `frontend/renderer/pages/topics/sources.js`，平台采集经 `backend/platforms/registry.py` 接入。贴吧的网页解析和请求分别位于 `backend/platforms/tieba/parser.py` 与 `backend/platforms/tieba/adapter.py`。小红书和 QQ 空间共用 `backend/platforms/social_topic.py`。
- 观察页面在 `frontend/renderer/pages/observations/`，后端在 `backend/observations/`。单位目录、网页与订阅源解析、人员规则和任务落盘分别维护。所有模式的剪枝留存在 `backend/cleaning/archive.py`。
- **登录 / 爬取 解耦**：`platforms/<platform>/login.py` 只负责产出登录态（Cookie 文件）；`crawler.py` 只消费 Cookie。
  `adapter.py` 把两者拼成 `PlatformAdapter` 接口。
- **平台 / 引擎 解耦**：`crawler/engine.py` 只认 `PlatformAdapter`（`login_status / start_login / logout / list_threads / fetch_thread / fetch_image`），
  不写任何平台专属代码。新增平台（例如小红书）只需在 `platforms/<new>/` 下实现适配器并用 `@register_adapter` 注册、
  在 `registry._ensure_builtins()` 里 import，一行引擎代码都不用改。
- **剪枝 / 爬取 解耦**：剪枝规则在 `cleaning/pipeline.py`（`pre_filter` 标题预剪枝、`filter_record` 正文复检）+ `cleaning/filters.py`（关键词表）。
  要加新策略（如 AI 文稿检测），在 pipeline 里追加一个工序即可。
- **不同类别代码分文件夹**：前端在 `frontend/`，各平台登录/爬取脚本在 `backend/platforms/<platform>/`，
  输出脚本在 `backend/output/`，清洗脚本在 `backend/cleaning/`，OCR 在 `backend/ocr/`。
- **storage 树状结构**：`<storage_root>/<platform>/<工序>/…`，新平台自动得到同一套目录骨架。

## 配置项（config/default.json）

| 配置 | 说明 |
| --- | --- |
| `storage_root` | 数据根目录，可使用相对程序数据目录的路径或绝对路径 |
| `server.host / port` | 单独运行后端时的监听地址，Electron 使用随应用启动的本地端口 |
| `platforms.enabled` | 启用平台列表，默认 `["nga"]` |
| `crawl.interval_seconds` | 每轮爬取之间的间隔（秒） |
| `crawl.max_threads_per_cycle` | 每轮最多新抓多少帖 |
| `crawl.pages_per_scan` | 版块列表扫描页数 |
| `crawl.request_delay_seconds` | 请求节流间隔（秒） |
| `nga.fid` | 监控的版块 id（`-7` 为网事杂谈，改成目标版块即可） |
| `nga.guest_mode` | 访客采集开关，默认关闭 |
| `nga.max_posts_per_thread` | 单帖最多抓多少楼 |
| `nga.max_reply_pages` | 单帖最多抓多少页，默认 50 |
| `nga.login_timeout_seconds` | 唤起登录窗口后等待登录的超时 |
| `filters.skip_keywords` | 八卦 / 情感屏蔽关键词表（子串匹配，大小写不敏感） |
| `filters.min_keyword_hits` | 标题与楼主正文命中的不同关键词数量达到此值时跳过整帖，默认 3 |
| `ocr.enabled / engine / min_score / max_images_per_thread` | OCR 开关与参数（引擎为 RapidOCR） |
| `output.ocr_heading` | 图片 OCR 文本的标注文案，默认「图片提取文字：」 |

## 已知说明与后续

- NGA 接口（`thread.php` / `read.php` 加 `__output=11`）解析做了宽松兼容并带 HTML 兜底；若 NGA 改版导致解析不到内容，
  报错会显示在控制台「持续爬取」卡片里，届时只需要改 `platforms/nga/parser.py`。
- OCR 首次处理图片时加载 RapidOCR 模型。初始化失败会显示在采集状态中，该帖子将在后续轮次重试。
- 重新打包时，在 `version` 运行 `.\build.ps1`。可用 `-ElectronModules` 指定本机已有 Electron 和 electron-builder 的 `node_modules` 目录。
- PDF 文字提取按文件大小和页数设限。扫描件没有文字层时会提示，图片型页暂未接入 OCR。部分社交站点的访客搜索会要求登录或只返回页面外壳，此时可从状态查看具体原因。
