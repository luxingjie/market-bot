# Gary Daily News Telegram Bot

这个项目会在周一到周五早上 8 点抓取公开新闻 feed 和市场快照，用原晨报提示词生成「Gary 策略晨报」，并在上海时间 16:30 生成 A股/港股盘后报告，推送到同一个 Telegram。

默认覆盖：

- 头版头条：Google News Top Stories
- 全球新闻与政策：Google News World、Bloomberg Politics、WSJ World、澎湃新闻等
- AI 与科技：Google News Technology、Bloomberg Technology、MIT Technology Review、The Verge，以及 AI 芯片、GPU、HBM、光通信/光模块/CPO、存储芯片专题搜索
- 数据中心链条：AI 基础设施、AI 算力建设、数据中心、电力设备、电网、核电/铀、储能、电池相关新闻
- 电力设备新能源：特高压、变压器、逆变器、光伏、风电、储能、锂电池、新能源电力建设
- 汽车与智能车链：新能源汽车、电动车、智能驾驶/自动驾驶、整车厂、销量、供应链价格
- Markets 与宏观：Google News Business、Bloomberg Markets、Bloomberg Economics、WSJ Markets、Yahoo Finance、财联社、华尔街见闻、金十、雪球、格隆汇，加上 A股/港股大盘指数快照。英文网站保留但权重低于中文市场源。

说明：Bloomberg、WSJ 等站点的全文通常受版权和订阅限制。默认实现只读取公开 RSS 中的标题、链接、发布时间和摘要，不绕过付费墙。如果你有授权 API 或付费 feed，把地址加到 `config/sources.json` 即可。

## 1. 安装

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

依赖里的 `openai` 是 Python SDK 名称；本项目会把它配置到 DeepSeek 的 API 地址，不会把日报总结请求发送到 OpenAI。

## 2. 配置 Telegram

1. 在 Telegram 找 `@BotFather` 创建机器人。
2. 把 token 填到 `.env` 的 `TELEGRAM_BOT_TOKEN`。
3. 给你的机器人发送 `/start`。
4. 运行：

```bash
.venv/bin/python -m gary_news_bot get-chat-id
```

把输出的 chat id 填到 `.env` 的 `TELEGRAM_CHAT_ID`。

如果要同时推送给你个人和群组，使用多个 chat id：

```bash
TELEGRAM_CHAT_IDS=chat_id_1,chat_id_2
```

多个 id 用英文逗号分隔。群组 chat id 通常是负数，常见格式是 `-100...`。

## 3. 配置 DeepSeek

把 DeepSeek API key 填到 `.env` 的 `DEEPSEEK_API_KEY`。模型默认是 `deepseek-v4-pro`，可以通过 `DEEPSEEK_MODEL` 改成你账户可用的模型。

默认会使用两段式 DeepSeek：

1. 第一段先验证、去重、筛选新闻，并整理成结构化清单。
2. 第二段再基于结构化清单、行情数据和来源链接生成 Telegram 日报。

`.env` 里可以调整：

```bash
DEEPSEEK_CURATE_NEWS=true
DEEPSEEK_CURATION_MAX_ITEMS=80
```

第一段的“验证”是基于来源质量、多个来源是否互相印证、标题和摘要是否一致来判断可信度；它不会绕过 RSS，也不会凭空联网查全文。

新闻抓取默认会先用标题、摘要、来源权重和主题词做本地初筛，再对初筛后相关度最高的一批新闻尝试抓取公开网页正文摘录。晨报会用正文摘录重新评分，盘后报告只把正文作为上下文补充，不改变盘后候选排序：

```bash
NEWS_LOOKBACK_HOURS=36
NEWS_MAX_ITEMS=240
NEWS_FETCH_ARTICLE_TEXT=true
NEWS_ARTICLE_TEXT_MAX_ITEMS=50
NEWS_ARTICLE_TEXT_MAX_CHARS=1600
NEWS_ARTICLE_TEXT_MIN_SUCCESS_RATIO=0.30
NEWS_ARTICLE_TEXT_MAX_ATTEMPTS=80
```

正文摘录只用于评分、总结和分类，日报输出不会长段复述原文。`NEWS_ARTICLE_TEXT_MAX_ITEMS=50` 表示从本地初筛候选里补全文的目标数量，不是原始新闻流里的前 50 条。默认要求晨报正文成功数达到目标数量的 30%；如果前 50 条不足，会继续尝试后续候选，最多尝试 `NEWS_ARTICLE_TEXT_MAX_ATTEMPTS=80` 条。状态消息会显示尝试数、成功数、超时、被拦截、正文为空和其他失败数量。正文抓取使用普通 HTTP 静态抓取，不启用浏览器或 JavaScript 渲染。

晨报和盘后报告共用同一份新闻源列表，但筛选 profile 分开：

- 晨报：强化 AI 芯片、AI 基础设施/算力、光通信/光模块/CPO、存储/HBM、电力设备、新能源车、储能/电池等主题；外文新闻和 AI 新闻保持加权；正文摘录成功率默认至少 30%，并参与重新评分。
- 盘后报告：保持 A股/港股复盘逻辑，仍按市场表现、板块轮动、新闻催化与交易映射、资金与风险偏好、明日观察清单和风险提示输出；不套用晨报新增的 AI/HBM/光通信/储能细分权重，不做正文重排。

当前抓取和筛选重点覆盖这些板块：

- AI 芯片/半导体
- AI 基础设施/算力
- 光通信/光模块/CPO
- 存储/HBM
- 数据中心和电力需求
- 电力设备/电网
- 新能源/风光储
- 储能/电池
- 新能源车/智能车链
- 核电/铀/电力替代
- 宏观市场
- 地缘政治/贸易
- 商品

## 4. 先试跑一次

运行测试：

```bash
.venv/bin/python -m unittest discover
```

只打印，不推送：

```bash
.venv/bin/python -m gary_news_bot run-once --dry-run
```

生成并推送到 Telegram：

```bash
.venv/bin/python -m gary_news_bot run-once
```

如果只想验证新闻抓取和 Telegram 之外的流程，可以先用非 AI fallback：

```bash
.venv/bin/python -m gary_news_bot run-once --dry-run --fallback
```

## 5. 周一到周五定时发送

`.env` 里设置：

```bash
NEWS_TIME=08:00
MARKET_RECAP_ENABLED=true
MARKET_RECAP_TIME=16:30
MARKET_RECAP_LOOKBACK_HOURS=8
NEWS_TIMEZONE=Asia/Shanghai
NEWS_WEEKDAYS=mon,tue,wed,thu,fri
```

前台运行：

```bash
.venv/bin/python -m gary_news_bot serve
```

`serve` 同时会监听 Telegram 命令：

- `/news` 或 `/morning`：马上抓取并生成策略晨报
- `/market` 或 `/aftermarket`：马上抓取并生成 A股/港股盘后报告
- `/rawnews`：不调用 DeepSeek，马上推送晨报原始新闻源列表
- `/rawmarket`：不调用 DeepSeek，马上推送盘后报告原始新闻源列表
- `/chatid`：显示当前 chat id
- `/schedule`：显示当前定时设置
- `/help`：显示命令列表

在 macOS 后台常驻：

```bash
chmod +x scripts/install_launch_agent.sh
scripts/install_launch_agent.sh
```

如果当前环境没有权限写入 `~/Library/LaunchAgents`，可以从项目目录直接启动：

```bash
chmod +x scripts/bootstrap_workspace_agent.sh
scripts/bootstrap_workspace_agent.sh
```

日志会写到 `newsbot.out.log` 和 `newsbot.err.log`。

## 6. 可选：同步输出到 Notion

Notion 输出默认关闭，不会影响原来的 Telegram 推送。开启后，机器人会在 Telegram 推送成功后，再把同一份报告写入 Notion；如果 Notion 写入失败，只会记录状态和日志，不会阻断 Telegram。

按 Notion 官方文档的建议，个人/单工作区自动化优先使用 internal connection。你需要：

1. 在 Notion Developer portal 创建 internal connection，并打开 Insert Content 权限。
2. 在 Notion 里把目标父页面分享给该 connection。
3. 在 `.env` 设置：

```bash
NOTION_ENABLED=true
NOTION_API_KEY=<Notion internal connection secret>
NOTION_PARENT_PAGE_ID=<target Notion page id or full URL>
NOTION_PARENT_PAGE_TITLE=<target Notion page title>
```

推荐填写 `NOTION_PARENT_PAGE_ID`，最稳定；如果留空，程序会用 `NOTION_PARENT_PAGE_TITLE` 搜索已授权的 Notion 页面。新页面会创建在该页面下面，标题格式为：

```text
2026-06-24 晨报
2026-06-24 盘后报告
```

## 7. 部署到 Render

这个项目是长驻 Telegram 监听器和定时任务，不是 HTTP 网站。Render 上应部署为 Background Worker，并只保留 1 个实例，避免同一个 Telegram bot token 被多个进程同时 long polling。

仓库根目录已经提供 `render.yaml`，配置与本地前台运行保持一致：

- 服务类型：Background Worker
- 构建命令：`pip install -r requirements.txt`
- 启动命令：`python -u -m gary_news_bot serve`
- 区域：Singapore
- Python：`3.9.6`，与当前本地虚拟环境一致
- 实例数：`1`
- 定时：默认上海时间周一到周五 `08:00` 晨报，`16:30` 盘后报告

Render 的 Background Worker 不能使用 free plan；`render.yaml` 使用 `starter`。如果要保持机器人 24 小时监听 Telegram 命令，不要改成免费 Web Service。

部署前需要把项目推到 GitHub、GitLab 或 Bitbucket，因为 Render Blueprint 会从 Git 仓库读取 `render.yaml`。当前目录没有 `.git` 时，可以先创建远程仓库，再在本地执行：

```bash
git init
git add .
git commit -m "Deploy Gary newsbot to Render"
git branch -M main
git remote add origin <your-git-repo-url>
git push -u origin main
```

然后在 Render Dashboard 选择 Blueprint 部署，指向这个仓库。Render 会要求填写 `sync: false` 的敏感环境变量：

```bash
TELEGRAM_BOT_TOKEN=<BotFather token>
TELEGRAM_CHAT_ID=<single chat id, optional if TELEGRAM_CHAT_IDS is set>
TELEGRAM_CHAT_IDS=<comma-separated chat ids>
DEEPSEEK_API_KEY=<DeepSeek API key>
```

如果 Render 也要同步到 Notion，在 Render 环境变量里额外添加：

```bash
NOTION_ENABLED=true
NOTION_API_KEY=<Notion internal connection secret>
NOTION_PARENT_PAGE_ID=<Notion page id or URL>
```

其他环境变量已经在 `render.yaml` 中给出默认值；如果你本地 `.env` 调整过时间、新闻数量或模型参数，在 Render 环境变量里同步改成一样即可。

如果需要同步正文质量门槛，也可以在 Render 环境变量里覆盖：

```bash
NEWS_ARTICLE_TEXT_MIN_SUCCESS_RATIO=0.30
NEWS_ARTICLE_TEXT_MAX_ATTEMPTS=80
```

上线切换时只保留一个运行中的机器人。确认 Render Worker 启动后，停止本地 LaunchAgent：

```bash
launchctl bootout "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.gary.newsbot.plist"
```

验证方式：

1. Render 日志出现 `scheduler active` 和 `next scheduled`。
2. Telegram 发送 `/help`，应返回命令列表。
3. Telegram 发送 `/schedule`，应显示上海时间的晨报和盘后报告计划。
4. Telegram 发送 `/rawnews` 或 `/rawmarket`，可在不调用 DeepSeek 的情况下验证新闻抓取和推送链路。

市场部分会更偏投资和交易视角：

- 晨报仍使用原来的市场范围和提示词：美国大盘指数 + 中国/港股指数，新闻回看沿用 `NEWS_LOOKBACK_HOURS`
- 盘后报告只使用 A股/港股市场指数：上证、深成指、创业板、沪深 300、中证 500、恒生、国企指数，新闻回看默认 `8` 小时
- 盘后报告不抓取或输出美股播报；海外新闻只在能解释 A股/港股风险偏好、汇率、利率或产业链传导时作为背景
- 行情部分只保留大盘指数快照，不再用 ETF/个股涨跌排名推断板块热度
- 相关板块分析主要来自新闻源：AI、半导体、数据中心、电力设备新能源、电网、核电/铀、储能/电池、汽车与智能车链、银行/保险/证券、云厂商资本开支等
- 如果候选新闻中有明确存储板块催化，重点板块雷达会最多补充一条存储相关信息
- 大盘解读会按价格行为、风险偏好、政策/流动性预期、A股/港股分化和后续确认信号来写，不只复述指数涨跌
- 16:30 盘后报告会按收盘结论、市场表现、板块轮动、新闻催化与交易映射、资金与风险偏好、明日观察清单输出；板块轮动里银行、保险、证券合并为一个「银行/保险/证券」板块

板块部分优先基于新闻催化和来源交叉验证，不把 ETF/个股涨跌当作资金流或行业结论。

## 8. 调整新闻源

编辑 `config/sources.json`。每个 feed 需要：

```json
{
  "name": "Source Name",
  "category": "geopolitics",
  "url": "https://example.com/rss.xml"
}
```

支持的 category：

- `front_page`
- `geopolitics`
- `ai_technology`
- `markets`

中文热点源支持 NewsNow 聚合 API，例如：

```json
{
  "name": "NewsNow CLS Hot",
  "category": "markets",
  "url": "https://newsnow.busiyi.world/api/s?id=cls-hot&latest=1",
  "weight": 7
}
```

当前配置覆盖财联社、华尔街见闻、金十、雪球、格隆汇、百度热搜、澎湃、微博、今日头条等中文热点源。程序会把 NewsNow JSON 条目转换成内部 `NewsItem`，并保留热榜排名作为摘要信息。
