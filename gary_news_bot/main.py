from __future__ import annotations

import argparse
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from .config import load_settings, load_sources, require_runtime_settings
from .feeds import SELECTION_PROFILE_DAILY, SELECTION_PROFILE_MARKET_RECAP, collect_news
from .market_data import fetch_market_briefing
from .notion import publish_report
from .scheduler import next_run_at
from .summarizer import REPORT_TYPE_DAILY, REPORT_TYPE_MARKET_RECAP, build_digest, build_fallback_digest
from .telegram import get_updates, send_message


TELEGRAM_LONG_POLL_TIMEOUT_SECONDS = 25
TELEGRAM_IDLE_SLEEP_SECONDS = 1
TELEGRAM_POLL_BACKOFF_INITIAL_SECONDS = 5
TELEGRAM_POLL_BACKOFF_MAX_SECONDS = 60

HELP_TEXT = """Gary 新闻机器人命令：

/news 或 /morning - 现在生成并推送策略晨报
/market 或 /aftermarket - 现在生成并推送 A股/港股盘后报告
/rawnews - 不调用 DeepSeek，推送晨报原始新闻源列表
/rawmarket - 不调用 DeepSeek，推送盘后报告原始新闻源列表
/chatid - 显示当前 Telegram chat id
/schedule - 显示当前定时设置
/help - 显示命令列表
"""


@dataclass(frozen=True)
class ScheduledReport:
    key: str
    label: str
    hhmm: str
    report_type: str
    failure_prefix: str


_REPORT_JOB_LOCK = threading.Lock()
_ACTIVE_REPORT_JOB: str | None = None


def run_once(
    *,
    dry_run: bool = False,
    fallback: bool = False,
    chat_id: str | None = None,
    status_callback: Callable[[str], None] | None = None,
    report_type: str = REPORT_TYPE_DAILY,
) -> str:
    settings = load_settings()
    require_runtime_settings(settings, telegram=not dry_run, deepseek=not fallback)

    sources = load_sources(settings.source_file)
    now = datetime.now(ZoneInfo(settings.timezone))
    report_label = _report_label(report_type)
    lookback_hours = _lookback_hours_for_report(settings, report_type)
    _report_status(
        status_callback,
        f"状态 | {report_label}任务开始：已加载 {len(sources)} 个新闻源，回看 {lookback_hours} 小时。",
    )
    print(f"[info] collecting {len(sources)} feeds")
    news_items = collect_news(
        sources,
        lookback_hours=lookback_hours,
        max_items=settings.max_items,
        fetch_article_text=settings.fetch_article_text,
        article_text_max_items=settings.article_text_max_items,
        article_text_max_chars=settings.article_text_max_chars,
        article_text_min_success_ratio=_article_text_min_success_ratio_for_report(settings, report_type),
        article_text_max_attempts=_article_text_max_attempts_for_report(settings, report_type),
        foreign_language_policy=_foreign_language_policy_for_report(report_type),
        selection_profile=_selection_profile_for_report(report_type),
        rescore_after_article_text=_rescore_after_article_text_for_report(report_type),
        status_callback=status_callback,
    )
    print(f"[info] collected {len(news_items)} news items after filtering")
    article_note = (
        f"，正文摘录目标 {settings.article_text_max_items} 条"
        if settings.fetch_article_text and settings.article_text_max_items > 0
        else ""
    )
    _report_status(
        status_callback,
        f"状态 | 新闻抓取完成：筛选 {len(news_items)} 条候选新闻{article_note}；开始抓取大盘快照。",
    )

    market_briefing = fetch_market_briefing(
        threshold_pct=settings.market_move_threshold_pct,
        include_us=_include_us_for_report(report_type),
    )
    print(f"[info] found {len(market_briefing.large_moves)} broad index moves above threshold")
    next_step = "生成原始新闻摘要" if fallback else "DeepSeek 新闻筛选"
    _report_status(
        status_callback,
        f"状态 | 大盘快照完成：{len(market_briefing.large_moves)} 个指数超过阈值，"
        f"{len(market_briefing.validation_notes)} 条交易日校验提示；开始{next_step}。",
    )

    if fallback:
        digest = build_fallback_digest(
            news_items=news_items,
            market_briefing=market_briefing,
            report_date=now,
            report_type=report_type,
        )
        _report_status(status_callback, "状态 | 原始新闻摘要生成完成；开始发送 Telegram。")
    else:
        digest = build_digest(
            api_key=settings.deepseek_api_key,
            model=settings.deepseek_model,
            base_url=settings.deepseek_base_url,
            news_items=news_items,
            market_briefing=market_briefing,
            report_date=now,
            language=settings.language,
            curate_news=settings.deepseek_curate_news,
            curation_max_items=settings.deepseek_curation_max_items,
            timeout_seconds=settings.deepseek_timeout_seconds,
            status_callback=status_callback,
            report_type=report_type,
        )

    if dry_run:
        print(digest)
    else:
        target_chat_ids = (chat_id,) if chat_id else settings.telegram_chat_ids
        _send_to_chat_ids(settings, target_chat_ids, digest)
        print(f"[info] sent digest to {len(target_chat_ids)} Telegram chat(s)")
        _report_status(status_callback, f"状态 | Telegram 推送完成：已发送到 {len(target_chat_ids)} 个 chat。")
        _publish_to_notion_if_enabled(
            settings,
            digest=digest,
            report_date=now,
            report_type=report_type,
            status_callback=status_callback,
        )
    return digest


def serve() -> None:
    settings = load_settings()
    require_runtime_settings(settings, deepseek=False)
    ignore_updates_before_unix = int(time.time()) - 30
    schedule_key = _schedule_key(settings)
    _log_schedule(settings)
    update_offset = None
    next_due_by_key = _next_due_by_key(settings)
    _log_next_due(settings, next_due_by_key)
    last_schedule_busy_log = 0.0
    poll_backoff_seconds = TELEGRAM_POLL_BACKOFF_INITIAL_SECONDS

    while True:
        settings = load_settings()
        current_schedule_key = _schedule_key(settings)
        if current_schedule_key != schedule_key:
            schedule_key = current_schedule_key
            _log_schedule(settings)
            next_due_by_key = _next_due_by_key(settings)
            _log_next_due(settings, next_due_by_key)
            last_schedule_busy_log = 0.0

        now = datetime.now(ZoneInfo(settings.timezone))
        for report in _scheduled_reports(settings):
            next_due = next_due_by_key.get(report.key)
            if not next_due:
                next_due = next_run_at(
                    hhmm=report.hhmm,
                    timezone_name=settings.timezone,
                    weekdays=settings.weekdays,
                )
                next_due_by_key[report.key] = next_due
            if now < next_due:
                continue

            started, active_job = _start_report_job(
                settings,
                name=f"scheduled {report.label} for {next_due:%Y-%m-%d %H:%M %Z}",
                fallback=False,
                chat_id=None,
                failure_prefix=report.failure_prefix,
                report_type=report.report_type,
            )
            if started:
                print(f"[info] scheduled {report.key} started in background for {next_due:%Y-%m-%d %H:%M %Z}")
                next_due_by_key[report.key] = next_run_at(
                    hhmm=report.hhmm,
                    timezone_name=settings.timezone,
                    weekdays=settings.weekdays,
                )
                print(f"[info] next scheduled {report.key}: {next_due_by_key[report.key]:%Y-%m-%d %H:%M %Z}")
                last_schedule_busy_log = 0.0
            elif time.monotonic() - last_schedule_busy_log >= 60:
                print(f"[warn] scheduled {report.key} delayed; active report job: {active_job}")
                last_schedule_busy_log = time.monotonic()

        try:
            update_offset = _handle_updates(
                settings,
                update_offset,
                ignore_before_unix=ignore_updates_before_unix,
            )
            poll_backoff_seconds = TELEGRAM_POLL_BACKOFF_INITIAL_SECONDS
            time.sleep(TELEGRAM_IDLE_SLEEP_SECONDS)
        except Exception as exc:
            print(
                f"[error] command polling failed; retrying in {poll_backoff_seconds}s: {exc}",
                file=sys.stderr,
            )
            time.sleep(poll_backoff_seconds)
            poll_backoff_seconds = _increase_poll_backoff(poll_backoff_seconds)


def _report_label(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return "盘后报告"
    return "晨报"


def _notion_report_title(report_date: datetime, report_type: str) -> str:
    return f"{report_date:%Y-%m-%d} {_report_label(report_type)}"


def _publish_to_notion_if_enabled(
    settings,
    *,
    digest: str,
    report_date: datetime,
    report_type: str,
    status_callback: Callable[[str], None] | None,
) -> None:
    if not getattr(settings, "notion_enabled", False):
        return

    title = _notion_report_title(report_date, report_type)
    if not getattr(settings, "notion_api_key", ""):
        message = "Notion 已启用但缺少 NOTION_API_KEY，已跳过 Notion 写入。"
        print(f"[warn] {message}", file=sys.stderr)
        _report_status(status_callback, f"状态 | {message}")
        return

    try:
        _report_status(status_callback, f"状态 | 开始写入 Notion：{title}。")
        result = publish_report(
            api_key=settings.notion_api_key,
            parent_page_id=getattr(settings, "notion_parent_page_id", ""),
            parent_page_title=getattr(settings, "notion_parent_page_title", ""),
            api_version=getattr(settings, "notion_api_version", "2026-03-11"),
            timeout_seconds=getattr(settings, "notion_timeout_seconds", 30),
            title=title,
            report_text=digest,
        )
        location = result.url or result.page_id
        print(f"[info] created Notion page: {location}")
        _report_status(status_callback, f"状态 | Notion 写入完成：{title}。")
    except Exception as exc:
        print(f"[warn] Notion publish failed: {exc}", file=sys.stderr)
        _report_status(status_callback, f"状态 | Notion 写入失败，但 Telegram 推送已完成：{_short_error(exc)}")


def _short_error(exc: Exception, *, max_chars: int = 180) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def _lookback_hours_for_report(settings, report_type: str) -> int:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return settings.market_recap_lookback_hours
    return settings.lookback_hours


def _include_us_for_report(report_type: str) -> bool:
    return report_type == REPORT_TYPE_DAILY


def _foreign_language_policy_for_report(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return "penalize"
    return "boost"


def _selection_profile_for_report(report_type: str) -> str:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return SELECTION_PROFILE_MARKET_RECAP
    return SELECTION_PROFILE_DAILY


def _rescore_after_article_text_for_report(report_type: str) -> bool:
    return report_type != REPORT_TYPE_MARKET_RECAP


def _article_text_min_success_ratio_for_report(settings, report_type: str) -> float:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return 0.0
    return getattr(settings, "article_text_min_success_ratio", 0.0)


def _article_text_max_attempts_for_report(settings, report_type: str) -> int:
    if report_type == REPORT_TYPE_MARKET_RECAP:
        return getattr(settings, "article_text_max_items", 0)
    return getattr(settings, "article_text_max_attempts", 0)


def _schedule_key(settings) -> tuple:
    return (
        settings.timezone,
        tuple(settings.weekdays),
        settings.news_time,
        settings.market_recap_enabled,
        settings.market_recap_time,
    )


def _log_schedule(settings) -> None:
    weekdays = ",".join(str(day + 1) for day in settings.weekdays)
    for report in _scheduled_reports(settings):
        print(
            f"[info] scheduler active: {report.key} weekdays {weekdays} "
            f"at {report.hhmm} {settings.timezone}"
        )


def _scheduled_reports(settings) -> list[ScheduledReport]:
    reports = [
        ScheduledReport(
            key="daily",
            label="策略晨报",
            hhmm=settings.news_time,
            report_type=REPORT_TYPE_DAILY,
            failure_prefix="定时晨报生成失败",
        )
    ]
    if settings.market_recap_enabled:
        reports.append(
            ScheduledReport(
                key="market_recap",
                label="盘后报告",
                hhmm=settings.market_recap_time,
                report_type=REPORT_TYPE_MARKET_RECAP,
                failure_prefix="定时盘后报告生成失败",
            )
        )
    return reports


def _next_due_by_key(settings) -> dict[str, datetime]:
    return {
        report.key: next_run_at(
            hhmm=report.hhmm,
            timezone_name=settings.timezone,
            weekdays=settings.weekdays,
        )
        for report in _scheduled_reports(settings)
    }


def _log_next_due(settings, next_due_by_key: dict[str, datetime]) -> None:
    for report in _scheduled_reports(settings):
        next_due = next_due_by_key[report.key]
        print(f"[info] next scheduled {report.key}: {next_due:%Y-%m-%d %H:%M %Z}")


def _handle_updates(
    settings,
    update_offset: int | None,
    *,
    ignore_before_unix: int | None = None,
) -> int | None:
    updates = get_updates(
        bot_token=settings.telegram_bot_token,
        offset=update_offset,
        timeout=TELEGRAM_LONG_POLL_TIMEOUT_SECONDS,
        limit=20,
    )
    for update in updates:
        if "update_id" in update:
            update_offset = update["update_id"] + 1
        _handle_update(settings, update, ignore_before_unix=ignore_before_unix)
    return update_offset


def _increase_poll_backoff(current_seconds: int) -> int:
    return min(current_seconds * 2, TELEGRAM_POLL_BACKOFF_MAX_SECONDS)


def _handle_update(settings, update: dict, *, ignore_before_unix: int | None = None) -> None:
    message = update.get("message") or update.get("channel_post") or {}
    chat = message.get("chat") or {}
    chat_id = str(chat.get("id") or "")
    text = str(message.get("text") or "").strip()
    if not chat_id or not text:
        return
    if _is_stale_update(message, ignore_before_unix=ignore_before_unix):
        return

    if not text.startswith("/"):
        if chat_id not in settings.telegram_chat_ids:
            return
        send_message(
            bot_token=settings.telegram_bot_token,
            chat_id=chat_id,
            text="我现在只处理命令。发送 /help 查看可用命令，或发送 /news 生成晨报、/market 生成盘后报告。",
        )
        return

    command = text.split()[0].split("@")[0].lower()
    print(f"[info] handling Telegram command {command} from chat {chat_id}")

    if command == "/chatid":
        send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=f"当前 chat id：{chat_id}")
        return

    if chat_id not in settings.telegram_chat_ids:
        send_message(
            bot_token=settings.telegram_bot_token,
            chat_id=chat_id,
            text=(
                f"当前 chat id：{chat_id}\n"
                "这个聊天还没有加入推送白名单。把这个 id 加到 TELEGRAM_CHAT_IDS 后，我才能在这里推送晨报和盘后报告。"
            ),
        )
        return

    if command in {"/start", "/help"}:
        send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=HELP_TEXT)
    elif command == "/schedule":
        weekdays = ",".join(str(day + 1) for day in settings.weekdays)
        schedule_lines = [f"当前定时：周 {weekdays} {settings.timezone}"]
        for report in _scheduled_reports(settings):
            next_due = next_run_at(
                hhmm=report.hhmm,
                timezone_name=settings.timezone,
                weekdays=settings.weekdays,
            )
            schedule_lines.append(f"- {report.label}：{report.hhmm}；下一次 {next_due:%Y-%m-%d %H:%M %Z}")
        send_message(
            bot_token=settings.telegram_bot_token,
            chat_id=chat_id,
            text="\n".join(schedule_lines),
        )
    elif command in {"/news", "/report", "/daily", "/morning"}:
        started, active_job = _start_report_job(
            settings,
            name=f"{command} from chat {chat_id}",
            fallback=False,
            chat_id=chat_id,
            failure_prefix="晨报生成失败",
            report_type=REPORT_TYPE_DAILY,
        )
        if started:
            send_message(
                bot_token=settings.telegram_bot_token,
                chat_id=chat_id,
                text="收到，晨报任务已启动；后续每个模块完成后我会更新状态。",
            )
        else:
            send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=f"已有报告任务正在运行：{active_job}。完成后我会继续接收新命令。")
    elif command in {"/market", "/recap", "/market_recap", "/review", "/aftermarket"}:
        started, active_job = _start_report_job(
            settings,
            name=f"{command} from chat {chat_id}",
            fallback=False,
            chat_id=chat_id,
            failure_prefix="盘后报告生成失败",
            report_type=REPORT_TYPE_MARKET_RECAP,
        )
        if started:
            send_message(
                bot_token=settings.telegram_bot_token,
                chat_id=chat_id,
                text="收到，盘后报告任务已启动；后续每个模块完成后我会更新状态。",
            )
        else:
            send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=f"已有报告任务正在运行：{active_job}。完成后我会继续接收新命令。")
    elif command in {"/rawnews", "/fallback"}:
        started, active_job = _start_report_job(
            settings,
            name=f"{command} from chat {chat_id}",
            fallback=True,
            chat_id=chat_id,
            failure_prefix="新闻抓取失败",
            report_type=REPORT_TYPE_DAILY,
        )
        if started:
            send_message(
                bot_token=settings.telegram_bot_token,
                chat_id=chat_id,
                text="收到，晨报原始新闻任务已启动；后续每个模块完成后我会更新状态。",
            )
        else:
            send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=f"已有报告任务正在运行：{active_job}。完成后我会继续接收新命令。")
    elif command in {"/rawmarket", "/market_raw", "/aftermarket_raw"}:
        started, active_job = _start_report_job(
            settings,
            name=f"{command} from chat {chat_id}",
            fallback=True,
            chat_id=chat_id,
            failure_prefix="盘后报告新闻抓取失败",
            report_type=REPORT_TYPE_MARKET_RECAP,
        )
        if started:
            send_message(
                bot_token=settings.telegram_bot_token,
                chat_id=chat_id,
                text="收到，盘后报告原始新闻任务已启动；后续每个模块完成后我会更新状态。",
            )
        else:
            send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=f"已有报告任务正在运行：{active_job}。完成后我会继续接收新命令。")
    else:
        send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text="未知命令。发送 /help 查看可用命令。")


def _is_stale_update(message: dict, *, ignore_before_unix: int | None) -> bool:
    if ignore_before_unix is None:
        return False
    message_date = message.get("date")
    return isinstance(message_date, int) and message_date < ignore_before_unix


def _start_report_job(
    settings,
    *,
    name: str,
    fallback: bool,
    chat_id: str | None,
    failure_prefix: str,
    report_type: str,
) -> tuple[bool, str]:
    global _ACTIVE_REPORT_JOB

    with _REPORT_JOB_LOCK:
        if _ACTIVE_REPORT_JOB:
            return False, _ACTIVE_REPORT_JOB
        _ACTIVE_REPORT_JOB = name

    thread = threading.Thread(
        target=_run_report_job,
        kwargs={
            "settings": settings,
            "name": name,
            "fallback": fallback,
            "chat_id": chat_id,
            "failure_prefix": failure_prefix,
            "report_type": report_type,
        },
        name="gary-newsbot-report",
        daemon=True,
    )
    thread.start()
    return True, name


def _run_report_job(
    *,
    settings,
    name: str,
    fallback: bool,
    chat_id: str | None,
    failure_prefix: str,
    report_type: str,
) -> None:
    try:
        target = f"chat {chat_id}" if chat_id else "configured chats"
        print(f"[info] background report job started: {name} -> {target}")
        run_once(
            dry_run=False,
            fallback=fallback,
            chat_id=chat_id,
            status_callback=_make_status_callback(settings, chat_id=chat_id),
            report_type=report_type,
        )
        print(f"[info] background report job finished: {name}")
    except Exception as exc:
        print(f"[error] background report job failed: {name}: {exc}", file=sys.stderr)
        _notify_report_failure(settings, chat_id=chat_id, text=f"{failure_prefix}：{exc}")
    finally:
        _finish_report_job(name)


def _notify_report_failure(settings, *, chat_id: str | None, text: str) -> None:
    try:
        if chat_id:
            send_message(bot_token=settings.telegram_bot_token, chat_id=chat_id, text=text)
        else:
            _send_error(settings, text)
    except Exception as exc:
        print(f"[error] failed to send report failure message: {exc}", file=sys.stderr)


def _make_status_callback(settings, *, chat_id: str | None) -> Callable[[str], None]:
    target_chat_ids = (chat_id,) if chat_id else settings.telegram_chat_ids

    def send_status(text: str) -> None:
        try:
            _send_to_chat_ids(settings, target_chat_ids, text)
        except Exception as exc:
            print(f"[warn] failed to send progress status: {exc}", file=sys.stderr)

    return send_status


def _report_status(status_callback: Callable[[str], None] | None, text: str) -> None:
    if status_callback:
        status_callback(text)


def _finish_report_job(name: str) -> None:
    global _ACTIVE_REPORT_JOB

    with _REPORT_JOB_LOCK:
        if _ACTIVE_REPORT_JOB == name:
            _ACTIVE_REPORT_JOB = None


def _send_error(settings, text: str) -> None:
    try:
        _send_to_chat_ids(settings, settings.telegram_chat_ids, text)
    except Exception as exc:
        print(f"[error] failed to send Telegram error message: {exc}", file=sys.stderr)


def _send_to_chat_ids(settings, chat_ids, text: str) -> None:
    errors = []
    for chat_id in chat_ids:
        try:
            send_message(
                bot_token=settings.telegram_bot_token,
                chat_id=str(chat_id),
                text=text,
            )
        except Exception as exc:
            errors.append(f"{chat_id}: {exc}")
    if errors:
        raise RuntimeError("; ".join(errors))


def print_chat_ids() -> None:
    settings = load_settings()
    require_runtime_settings(settings, telegram=False, deepseek=False)
    if not settings.telegram_bot_token:
        raise RuntimeError("Missing required environment variable: TELEGRAM_BOT_TOKEN")

    updates = get_updates(bot_token=settings.telegram_bot_token)
    if not updates:
        print("No Telegram updates found. Send /start to your bot, then run this again.")
        return

    for update in updates:
        message = update.get("message") or update.get("channel_post") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        title = chat.get("title") or chat.get("username") or chat.get("first_name") or "unknown"
        if chat_id:
            print(f"{chat_id}\t{title}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gary daily news Telegram bot")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run-once", help="Create one digest now")
    run_parser.add_argument("--dry-run", action="store_true", help="Print digest instead of sending")
    run_parser.add_argument(
        "--fallback",
        action="store_true",
        help="Build a source list without calling DeepSeek",
    )
    run_parser.add_argument(
        "--report",
        choices=(REPORT_TYPE_DAILY, REPORT_TYPE_MARKET_RECAP),
        default=REPORT_TYPE_DAILY,
        help="Choose the report template",
    )

    recap_parser = subparsers.add_parser("market-recap", help="Create one A/HK market recap now")
    recap_parser.add_argument("--dry-run", action="store_true", help="Print recap instead of sending")
    recap_parser.add_argument(
        "--fallback",
        action="store_true",
        help="Build a source list without calling DeepSeek",
    )

    subparsers.add_parser("serve", help="Run forever and send the digest every day")
    subparsers.add_parser("get-chat-id", help="Print chat ids from recent Telegram bot updates")

    args = parser.parse_args(argv)

    if args.command == "run-once":
        run_once(dry_run=args.dry_run, fallback=args.fallback, report_type=args.report)
    elif args.command == "market-recap":
        run_once(dry_run=args.dry_run, fallback=args.fallback, report_type=REPORT_TYPE_MARKET_RECAP)
    elif args.command == "serve":
        serve()
    elif args.command == "get-chat-id":
        print_chat_ids()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
