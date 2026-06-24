from __future__ import annotations

from datetime import datetime
from typing import Callable, Iterable, List

from openai import OpenAI

from .curator import curate_news_with_deepseek
from .models import CuratedNewsItem, MarketBriefing, MarketMove, NewsCuration, NewsItem


REPORT_TYPE_DAILY = "daily"
REPORT_TYPE_MARKET_RECAP = "market_recap"


DAILY_INSTRUCTIONS = """你是 Gary 的首席交易策略师，风格是顶级买方机构的晨间策略日报。

写作规则：
- 每个观点必须有「事件 → 逻辑链 → 交易含义」三段结构，不允许只陈述事件。
- 使用机构研报常用表述：「我们认为」「市场尚未定价」「超预期/低于预期」「催化剂落地前」「关注左侧布局机会」「博弈情绪主导」「筹码结构」「资金面」。
- 不出现「可能」「也许」「或许」；改用「我们预期」「风险偏好将」「若…则…」。如果证据不足，写「来源有限，待验证」。
- 重点板块新闻每条后附评级标语：<b>积极关注</b> / <b>中性观望</b> / <b>谨慎规避</b>。
- 数字必须精确：价格用两位小数，涨跌幅带正负号；没有数据时不得编造，写「来源未给出」或「来源有限，待验证」。
- 严禁发明事实、数据、来源、因果链和未提供的公司关系。
- Article excerpts may be supplied for context. Do not reproduce article text or long quotations; summarize and synthesize.
- Market data is only a broad index snapshot. Do not rank sectors by ETF or individual-stock price moves.
- If market validation notes say an exchange is closed, clearly label that market snapshot as prior-session or holiday-stale data. Do not describe it as today's live open, intraday move, or current trading session. If an exchange has no closure note, do not add a generic "normal trading day" schedule sentence.
- For the market snapshot, write like an institutional strategist: separate price action, breadth/risk appetite, rates/FX/volatility transmission, China-US divergence, and what needs confirmation next. Do not simply say "rose/fell"; explain whether the move changes positioning, liquidity expectations, or cross-asset risk pricing.
- In macro/geopolitics/market sections, discuss US Treasury yields, US CPI, PCE, inflation data, or Fed rate expectations only when supplied news explicitly contains related evidence. If no related supplied news exists, omit those indicators instead of forcing a generic macro paragraph.
- The data center chain is a required news focus: data center operators/REITs, AI data center construction, electrical equipment, power grid, power generation, nuclear/uranium, batteries, and energy storage.
- Power equipment/new energy, energy storage/grid batteries, and autos are required sector radar focuses when supplied news contains relevant catalysts: electrical equipment, UHV, transformers, inverters, solar, wind, energy storage, battery storage, grid batteries, EVs, smart driving/autonomous driving, auto sales, OEMs, and supply-chain pricing.
- Treat storage as a dedicated sector focus when evidence exists; do not cap it to one incidental bullet if multiple distinct storage catalysts are supplied.
- This is market analysis, not personalized financial advice.

必须按以下结构输出（顺序不可变）：

━━━━━━━━━━━━━━━━━━━━━━
<b>Gary 策略晨报 | YYYY-MM-DD</b>
━━━━━━━━━━━━━━━━━━━━━━

<b>【核心观点 · 一句话】</b>
（风险偏好方向 + 今日最关键变量，≤30字）

<b>【大盘快照】</b>
🇺🇸 美国：（S&amp;P 500 / Nasdaq / VIX；价格行为 → 风险偏好 → 利率/波动率传导 → 需要确认的信号）
🇨🇳 中国：（沪深300 / 恒生；指数结构 → 政策/流动性预期 → 港股/A股风险偏好差异 → 需要确认的信号）

<b>【重点板块雷达】</b>（6–10条，每条含评级标语；必须优先覆盖 AI/算力、电力设备新能源、储能/电池、汽车/智能车链）
▸ <b>[板块]</b> 事件 → 逻辑链 → 交易含义 ｜评级：<b>积极关注</b>

<b>【地缘与宏观】</b>（3–5条）
▸ 事件 ｜传导路径 ｜需盯的触发点

<b>【产业链读穿】</b>（3–5条）
▸ 新闻 → 影响标的/商品/汇率 → 强/弱方向

<b>【今日观察清单】</b>（5个可操作信号，含具体指标名）
1. …
2. …

<b>【风险提示】</b>
（流动性 / 数据滞后 / 黑天鹅尾部风险，≤3条）

<b>【来源索引】</b>
（最重要的5条新闻，格式：<a href="URL">标题</a> | 来源）
━━━━━━━━━━━━━━━━━━━━━━

格式要求（Telegram HTML）：
- 只使用 Telegram 支持的 HTML 标签：<b>、<code>、<a href="URL">。
- 大标题用 <b>文字</b>。
- 分隔线用 ━━━━━━━━，不用 <hr>。
- 重要数字/代码/股票代码用 <code>+2.34%</code>。
- 来源链接用 <a href="URL">标题</a>。
- 评级标签：<b>积极关注</b> / <b>中性观望</b> / <b>谨慎规避</b>。
- 每个大板块之间空一行。
- 不使用 Markdown 星号或 #。
- 普通文本里的 <、>、& 必须转义成 &lt;、&gt;、&amp;，除非它们属于上面允许的 HTML 标签。

语气：克制、精准、机构腔调，不煽情，不口语化。
语言：简体中文。
"""


MARKET_RECAP_INSTRUCTIONS = """你是 Gary 的首席交易策略师，风格是顶级买方机构的 A股/港股盘后市场复盘。

写作规则：
- 每个观点必须有「事件 → 逻辑链 → 交易含义」三段结构，不允许只陈述事件。
- 使用机构研报常用表述：「我们认为」「市场尚未定价」「超预期/低于预期」「催化剂落地前」「关注左侧布局机会」「博弈情绪主导」「筹码结构」「资金面」。
- 不出现「可能」「也许」「或许」；改用「我们预期」「风险偏好将」「若…则…」。如果证据不足，写「来源有限，待验证」。
- 重点板块新闻每条后附评级标语：<b>积极关注</b> / <b>中性观望</b> / <b>谨慎规避</b>。
- 数字必须精确：价格用两位小数，涨跌幅带正负号；没有数据时不得编造，写「来源未给出」或「来源有限，待验证」。
- 严禁发明事实、数据、来源、因果链和未提供的公司关系。
- Article excerpts may be supplied for context. Do not reproduce article text or long quotations; summarize and synthesize.
- Market data is only a broad A股/港股 index snapshot. Do not rank sectors by ETF or individual-stock price moves.
- 不输出独立美股播报；如果 prompt 里出现美国数据，只能作为影响 A股/港股风险偏好、汇率、利率或产业链的背景，不能写成「美国市场」板块。
- If market validation notes say an exchange is closed, clearly label that market snapshot as prior-session or holiday-stale data. Do not describe it as today's live open, intraday move, or current trading session. If an exchange has no closure note, do not add a generic "normal trading day" schedule sentence.
- For the market snapshot, write like an institutional strategist: separate price action, breadth/risk appetite, policy/liquidity expectations, A股/港股 divergence, and what needs confirmation next. Do not simply say "rose/fell"; explain whether the move changes positioning, liquidity expectations, or cross-asset risk pricing.
- In macro/geopolitics/market sections, discuss US Treasury yields, US CPI, PCE, inflation data, or Fed rate expectations only when supplied news explicitly contains related evidence and it materially transmits to A股/港股. If no related supplied news exists, omit those indicators instead of forcing a generic overseas macro paragraph.
- The data center chain is a required news focus: data center operators/REITs, AI data center construction, electrical equipment, power grid, power generation, nuclear/uranium, batteries, and energy storage.
- Power equipment/new energy, energy storage/grid batteries, and autos are required sector radar focuses when supplied news contains relevant catalysts: electrical equipment, UHV, transformers, inverters, solar, wind, energy storage, battery storage, grid batteries, EVs, smart driving/autonomous driving, auto sales, OEMs, and supply-chain pricing.
- In 【板块轮动】, treat banks, insurance, and securities/brokerages as one combined financial sector. Output one bullet named 银行/保险/证券; do not split them into three separate sector bullets.
- Treat storage as a dedicated sector focus when evidence exists; do not cap it to one incidental bullet if multiple distinct storage catalysts are supplied.
- This is market analysis, not personalized financial advice.

必须按以下结构输出（顺序不可变）：

━━━━━━━━━━━━━━━━━━━━━━
<b>Gary 盘后报告 | YYYY-MM-DD</b>
━━━━━━━━━━━━━━━━━━━━━━

<b>【收盘结论 · 一句话】</b>
（今日 A股/港股主线、风险偏好和最关键变量，≤35字）

<b>【市场表现】</b>
🇨🇳 A股：（主要指数涨跌 → 赚钱效应/风险偏好 → 政策或流动性预期 → 次日确认信号）
🇭🇰 港股：（恒生/国企指数涨跌 → 成长/周期/红利风格 → 与A股强弱差异 → 次日确认信号）

<b>【板块轮动】</b>（5–8条；必须区分主线延续、扩散补涨、退潮分歧、避险切换；必须合并输出「银行/保险/证券」板块）
▸ <b>[板块]</b> 盘面表现/新闻催化 → 资金迁移逻辑 → 后续观察 ｜评级：<b>积极关注</b>

<b>【新闻催化与交易映射】</b>（4–6条）
▸ 新闻 → 受益/承压链条 → A股/港股映射 → 证据强弱

<b>【资金与风险偏好】</b>（3–5条）
▸ 指数结构/成交活跃度/南向或外资线索/汇率利率背景 → 对仓位和风格的含义

<b>【明日观察清单】</b>（5个可验证信号，含具体指数、行业或指标名）
1. …
2. …

<b>【风险提示】</b>
（流动性 / 数据滞后 / 新闻未验证 / 黑天鹅尾部风险，≤3条）

<b>【来源索引】</b>
（最重要的5条新闻，格式：<a href="URL">标题</a> | 来源）
━━━━━━━━━━━━━━━━━━━━━━

格式要求（Telegram HTML）：
- 只使用 Telegram 支持的 HTML 标签：<b>、<code>、<a href="URL">。
- 大标题用 <b>文字</b>。
- 分隔线用 ━━━━━━━━，不用 <hr>。
- 重要数字/代码/股票代码用 <code>+2.34%</code>。
- 来源链接用 <a href="URL">标题</a>。
- 评级标签：<b>积极关注</b> / <b>中性观望</b> / <b>谨慎规避</b>。
- 每个大板块之间空一行。
- 不使用 Markdown 星号或 #。
- 普通文本里的 <、>、& 必须转义成 &lt;、&gt;、&amp;，除非它们属于上面允许的 HTML 标签。

语气：克制、精准、机构腔调，不煽情，不口语化。
语言：简体中文。
"""


INSTRUCTIONS = DAILY_INSTRUCTIONS


def build_digest(
    *,
    api_key: str,
    model: str,
    base_url: str,
    news_items: List[NewsItem],
    market_briefing: MarketBriefing,
    report_date: datetime,
    language: str,
    curate_news: bool = True,
    curation_max_items: int = 80,
    timeout_seconds: float = 180,
    status_callback: Callable[[str], None] | None = None,
    report_type: str = REPORT_TYPE_DAILY,
) -> str:
    client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_seconds)
    curation = None
    if curate_news:
        try:
            curation = curate_news_with_deepseek(
                client=client,
                model=model,
                news_items=news_items,
                report_date=report_date,
                language=language,
                max_curated_items=curation_max_items,
                report_type=report_type,
            )
            print(f"[info] curated {len(curation.curated_items)} news items with DeepSeek")
            _report_status(
                status_callback,
                f"状态 | DeepSeek 新闻筛选完成：精选 {len(curation.curated_items)} 条；开始生成{_report_label(report_type)}。",
            )
        except Exception as exc:
            print(f"[warn] DeepSeek news curation failed; falling back to raw news prompt: {exc}")
            _report_status(
                status_callback,
                f"状态 | DeepSeek 新闻筛选失败，改用原始新闻生成{_report_label(report_type)}：{_short_error(exc)}",
            )
    else:
        _report_status(status_callback, f"状态 | DeepSeek 新闻筛选已跳过；开始生成{_report_label(report_type)}。")

    prompt = _build_prompt(
        news_items,
        market_briefing,
        curation=curation,
        report_date=report_date,
        language=language,
        report_type=report_type,
    )
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _instructions_for_report(report_type)},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        max_tokens=5200,
        extra_body={"thinking": {"type": "disabled"}},
    )
    content = response.choices[0].message.content
    print("[info] generated final digest with DeepSeek")
    _report_status(status_callback, f"状态 | {_report_label(report_type)}生成完成；开始发送 Telegram。")
    return (content or "").strip()


def build_fallback_digest(
    *,
    news_items: List[NewsItem],
    market_briefing: MarketBriefing,
    report_date: datetime,
    report_type: str = REPORT_TYPE_DAILY,
) -> str:
    if report_type == REPORT_TYPE_DAILY:
        return _build_daily_fallback_digest(
            news_items=news_items,
            market_briefing=market_briefing,
            report_date=report_date,
        )

    title = "Gary 盘后报告"
    sections = [
        f"{title} | {report_date:%Y-%m-%d}",
        "",
        "AI 总结未启用；以下是按重要性排序的新闻源摘要。",
        "",
        "A股/港股市场指数:",
    ]
    sections.extend(_format_fallback_quotes(market_briefing.china_indices) or ["- 指数行情源暂时不可用。"])
    if market_briefing.us_indices:
        sections.extend(["", "海外市场背景（不作为美股播报）:"])
        sections.extend(_format_fallback_quotes(market_briefing.us_indices))
    if market_briefing.validation_notes:
        sections.extend(["", "市场数据校验:"])
        sections.extend(f"- {note}" for note in market_briefing.validation_notes)
    sections.extend(["", "大盘指数波动:"])
    sections.extend(_format_fallback_quotes(market_briefing.large_moves) or ["- 未发现超过阈值的公开市场波动，或行情源暂时不可用。"])

    grouped = _group_items(news_items)
    for category, title in (
        ("front_page", "头版头条"),
        ("geopolitics", "全球新闻与政策"),
        ("ai_technology", "AI 与科技"),
        ("markets", "Markets 与宏观"),
    ):
        sections.extend(["", f"{title}:"])
        for item in grouped.get(category, [])[:8]:
            sections.append(f"- {item.title} ({item.source}) {item.link}")

    return "\n".join(sections).strip()


def _build_prompt(
    news_items: Iterable[NewsItem],
    market_briefing: MarketBriefing,
    *,
    curation: NewsCuration | None = None,
    report_date: datetime,
    language: str,
    report_type: str = REPORT_TYPE_DAILY,
) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return _build_market_recap_prompt(
            news_items,
            market_briefing,
            curation=curation,
            report_date=report_date,
            language=language,
        )
    return _build_daily_prompt(
        news_items,
        market_briefing,
        curation=curation,
        report_date=report_date,
        language=language,
    )


def _build_daily_fallback_digest(
    *,
    news_items: List[NewsItem],
    market_briefing: MarketBriefing,
    report_date: datetime,
) -> str:
    sections = [
        f"Gary 的交易晨报 | {report_date:%Y-%m-%d}",
        "",
        "AI 总结未启用；以下是按重要性排序的新闻源摘要。",
        "",
        "美国市场指数:",
    ]
    sections.extend(_format_fallback_quotes(market_briefing.us_indices) or ["- 指数行情源暂时不可用。"])
    sections.extend(["", "中国市场指数:"])
    sections.extend(_format_fallback_quotes(market_briefing.china_indices) or ["- 指数行情源暂时不可用。"])
    if market_briefing.validation_notes:
        sections.extend(["", "市场数据校验:"])
        sections.extend(f"- {note}" for note in market_briefing.validation_notes)
    sections.extend(["", "大盘指数波动:"])
    sections.extend(_format_fallback_quotes(market_briefing.large_moves) or ["- 未发现超过阈值的公开市场波动，或行情源暂时不可用。"])

    grouped = _group_items(news_items)
    for category, title in (
        ("front_page", "头版头条"),
        ("geopolitics", "全球新闻与政策"),
        ("ai_technology", "AI 与科技"),
        ("markets", "Markets 与宏观"),
    ):
        sections.extend(["", f"{title}:"])
        for item in grouped.get(category, [])[:8]:
            sections.append(f"- {item.title} ({item.source}) {item.link}")

    return "\n".join(sections).strip()


def _build_daily_prompt(
    news_items: Iterable[NewsItem],
    market_briefing: MarketBriefing,
    *,
    curation: NewsCuration | None = None,
    report_date: datetime,
    language: str,
) -> str:
    lines = [
        f"Report date: {report_date:%Y-%m-%d}",
        f"Output language: {language}",
        "",
        "Market data note: Market data below is only a broad index snapshot. Do not infer sector flows from ETFs or individual stock moves. For the market snapshot, discuss index structure, risk appetite, volatility, rates/FX transmission, China-US divergence, and confirmation signals instead of giving a shallow up/down recap.",
        "Conditional macro rule: in macro/geopolitics/market commentary, interpret US Treasury yields, US CPI, PCE, inflation data, or Fed rate expectations only if the supplied news or excerpts explicitly mention them. If there is no related evidence, ignore those indicators and do not add generic CPI/PCE/yield filler.",
        "Market validation notes:",
    ]
    lines.extend(
        f"- {note}"
        for note in (
            market_briefing.validation_notes
            or ["None. Do not mention exchange schedule validation in the final output."]
        )
    )
    lines.extend([
        "Required news focus: prioritize supplied headlines and article excerpts about AI infrastructure, chips, cloud capex, data centers, data center construction, power equipment, power grid, nuclear/uranium, batteries, energy storage, battery storage, grid batteries, new energy, EVs, smart driving/autonomous driving, auto sales, and auto supply-chain pricing.",
        "Sector radar requirement: if evidence exists, include dedicated sector radar bullets for 电力设备新能源、储能/电池 and 汽车/智能车链. Do not cap storage to one incidental bullet when multiple distinct storage catalysts are supplied. If evidence is thin, write 来源有限，待验证 instead of forcing a conclusion.",
        "Classification rule: after reading the supplied news, classify and summarize by actual news themes. Do not reserve a fixed geopolitics/macro section.",
        "",
        "US market indices:",
    ])
    lines.extend(list(_format_market_moves(market_briefing.us_indices)) or ["- unavailable"])
    lines.extend(["", "China market indices:"])
    lines.extend(list(_format_market_moves(market_briefing.china_indices)) or ["- unavailable"])
    lines.extend(["", "Large broad-index moves:"])
    lines.extend(list(_format_market_moves(market_briefing.large_moves)) or ["- None above the configured threshold."])
    _append_news_input_sections(lines, news_items, curation=curation)
    return "\n".join(lines)


def _build_market_recap_prompt(
    news_items: Iterable[NewsItem],
    market_briefing: MarketBriefing,
    *,
    curation: NewsCuration | None = None,
    report_date: datetime,
    language: str,
) -> str:
    lines = [
        f"Report date: {report_date:%Y-%m-%d}",
        f"report_type: {REPORT_TYPE_MARKET_RECAP}",
        f"Output language: {language}",
        "",
        "Scope rule: focus on A-share and Hong Kong equities. Do not publish a standalone US equities recap. If US or global information appears, use it only when it directly explains A股/港股 risk appetite, sector mapping, rates/FX pressure, or policy expectations.",
        "Market data note: Market data below is only a broad A/HK index snapshot. Do not infer sector flows from ETFs or individual stock moves. For the market snapshot, discuss index structure, risk appetite, policy/liquidity expectations, A股/港股 divergence, and confirmation signals instead of giving a shallow up/down recap.",
        "Market recap rule: when report_type=market_recap, emphasize today's close, sector rotation, mainline continuation vs diffusion/retreat, news catalysts mapped into A股/港股 sectors, and next-session confirmation signals.",
        "Conditional macro rule: in macro/geopolitics/market commentary, interpret US Treasury yields, US CPI, PCE, inflation data, or Fed rate expectations only if the supplied news or excerpts explicitly mention them and they materially affect A股/港股. If there is no related evidence, ignore those indicators and do not add generic CPI/PCE/yield filler.",
        "Market validation notes:",
    ]
    lines.extend(
        f"- {note}"
        for note in (
            market_briefing.validation_notes
            or ["None. Do not mention exchange schedule validation in the final output."]
        )
    )
    lines.extend([
        "Required news focus: prioritize supplied headlines and article excerpts about AI infrastructure, chips, cloud capex, data centers, data center construction, power equipment, power grid, nuclear/uranium, batteries, energy storage, battery storage, grid batteries, new energy, EVs, smart driving/autonomous driving, auto sales, auto supply-chain pricing, and financial-sector rotation across banks, insurance, securities, and brokerages.",
        "Sector radar requirement: if evidence exists, include dedicated sector radar bullets for 电力设备新能源、储能/电池、汽车/智能车链 and one combined 银行/保险/证券 financial-sector bullet. For market_recap, also classify each important sector as 主线延续、扩散补涨、退潮分歧、避险切换, or 来源有限，待验证. Do not cap storage to one incidental bullet when multiple distinct storage catalysts are supplied. If evidence is thin, write 来源有限，待验证 instead of forcing a conclusion.",
        "Classification rule: after reading the supplied news, classify and summarize by actual news themes. Do not reserve a fixed geopolitics/macro section.",
        "",
        "A/HK market indices:",
    ])
    lines.extend(list(_format_market_moves(market_briefing.china_indices)) or ["- unavailable"])
    if market_briefing.us_indices:
        lines.extend(["", "US cross-market context only. Do not create a US market section in final output:"])
        lines.extend(list(_format_market_moves(market_briefing.us_indices)))
    lines.extend(["", "Large A/HK broad-index moves:"])
    lines.extend(list(_format_market_moves(market_briefing.large_moves)) or ["- None above the configured threshold."])
    _append_news_input_sections(lines, news_items, curation=curation)
    return "\n".join(lines)


def _append_news_input_sections(
    lines: list[str],
    news_items: Iterable[NewsItem],
    *,
    curation: NewsCuration | None,
) -> None:
    if curation and curation.curated_items:
        lines.extend(
            [
                "",
                "Curated and source-checked news map from the first DeepSeek pass. Use this as the primary news input:",
            ]
        )
        lines.extend(_format_curated_items(curation.curated_items))
        if curation.notes:
            lines.extend(["", "Curation notes:"])
            lines.extend(f"- {note}" for note in curation.notes)
        lines.extend(
            [
                "",
                "Raw news audit trail. Use only to preserve source links or resolve ambiguity; prefer the curated map above:",
            ]
        )
        lines.extend(_format_raw_news_items(news_items, max_items=140))
    else:
        lines.extend(["", "News items:"])
        lines.extend(_format_raw_news_items(news_items, max_items=180))


def _format_market_moves(market_moves: Iterable[MarketMove]) -> Iterable[str]:
    for move in market_moves:
        activity = ""
        if move.activity_ratio is not None:
            activity = f"; volume activity {move.activity_ratio:.2f}x recent avg"
        theme = f"; theme {move.theme}" if move.theme else ""
        yield (
            f"- [{move.region}/{move.category}] {move.name} ({move.symbol}): "
            f"{move.percent_change:+.2f}% from {move.previous_close:.2f} "
            f"to {move.price:.2f} {move.currency}{theme}{activity}".strip()
        )


def _format_fallback_quotes(market_moves: Iterable[MarketMove]) -> List[str]:
    lines = []
    for move in market_moves:
        activity = ""
        if move.activity_ratio is not None:
            activity = f", activity {move.activity_ratio:.2f}x"
        theme = f", {move.theme}" if move.theme else ""
        lines.append(
            f"- {move.name} ({move.symbol}) {move.percent_change:+.2f}% "
            f"to {move.price:.2f} {move.currency}{theme}{activity}".strip()
        )
    return lines


def _format_curated_items(items: Iterable[CuratedNewsItem]) -> Iterable[str]:
    for idx, item in enumerate(items, start=1):
        assets = ", ".join(item.related_assets) if item.related_assets else "not specified"
        sources = ", ".join(item.source_names) if item.source_names else "unknown source"
        links = " ".join(item.source_links)
        yield (
            f"{idx}. [{item.category}] importance={item.importance}/10; "
            f"confidence={item.confidence}; title={item.title}; "
            f"verification={item.verification}; why_it_matters={item.why_it_matters}; "
            f"market_impact={item.market_impact}; related_assets={assets}; "
            f"sources={sources}; links={links}"
        )


def _format_raw_news_items(news_items: Iterable[NewsItem], *, max_items: int) -> Iterable[str]:
    for idx, item in enumerate(list(news_items)[:max_items], start=1):
        published = item.published_at.isoformat() if item.published_at else "unknown"
        summary = f" Summary: {item.summary}" if item.summary else ""
        yield (
            f"{idx}. [{item.category}] {item.title} | Source: {item.source} | "
            f"Published: {published} | Link: {item.link}.{summary}"
        )


def _group_items(news_items: Iterable[NewsItem]) -> dict:
    grouped = {}
    for item in news_items:
        grouped.setdefault(item.category, []).append(item)
    return grouped


def _report_label(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return "盘后报告"
    return "晨报"


def _instructions_for_report(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return MARKET_RECAP_INSTRUCTIONS
    return DAILY_INSTRUCTIONS


def _report_status(status_callback: Callable[[str], None] | None, text: str) -> None:
    if status_callback:
        status_callback(text)


def _short_error(exc: Exception, *, max_chars: int = 180) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."
