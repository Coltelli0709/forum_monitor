# Monitor — 信息源监控（MVP：NGA）

按 `monitor.md` 的 MVP 要求实现：

- **Step 1**：点击「开始爬取」，需要登录时会打开浏览器、轮询登录状态，成功后自动开始持续采集；
- **Step 2**：标题和楼主正文合计达到剪枝词阈值才跳过整帖，回复保留；
- **Step 3**：图片 OCR 转文字（开源库 RapidOCR），输出时注明「图片提取文字：」；
- **Step 4**：先接入 NGA（开放文字论坛）；小红书适配器留出扩展位（见 `platforms/registry.py`）。

技术栈：Python 后端（FastAPI + Playwright + requests + RapidOCR）+ Electron 风格前端（`main.js` / `preload.js` / `renderer/`），
也可以不经 Electron 直接用浏览器打开 `http://127.0.0.1:8765`。

> `monitor.md` 为只读文档，本项目未修改它。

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
        │   └── skipped.jsonl  # 被剪枝 skip 的帖子日志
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

1. **开始爬取并登录**：点击「开始爬取」，未登录时会打开浏览器。手动完成 NGA 登录后，后端保存登录态、关闭登录窗口，并启动采集。「唤起窗口登录」也可单独使用。
   勾选「免登录采集」后会自动保存模式设置。可在设置中输入版块链接里的 `fid`。访客接口拒绝请求时，程序会尝试同一地址的普通网页。若网页也返回错误，控制台会显示此次请求的地址、状态码和 NGA 的提示。
2. **设置**：可修改 storage 保存路径、爬取间隔、每轮抓取数和屏蔽关键词。相对路径以程序数据目录为准，源码运行时以项目根目录为准。桌面版支持通过目录选择器设置绝对路径。
   选完目录会自动保存。手动输入后可回车或点「保存路径」，重启后会读回已保存的路径。采集中的任务会在当前轮次结束后切到新目录，已有数据仍在原目录。
3. **采集工序**：引擎依次拉列表、检查标题、抓取主题和分页回复、检查楼主正文、下载主楼和回复里的图片、执行 OCR 并输出。剪枝结果记录在 `raw/skipped.jsonl`。楼主正文达到阈值时，已抓取的详情保留在 `raw/threads/`。
4. **查看数据**：点击「已采集内容」中的条目预览 Markdown。各工序的 JSON 和最终输出可在所选 storage 路径下的 NGA 目录中查看。

## 架构说明（解耦方式）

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
- 小红书等闭源 App 平台为后续 Step 4 扩展位，按 `PlatformAdapter` 接口新增 `platforms/<platform>/` 即可。
