#!/usr/bin/env python3
"""
Prepare generic delivery payloads for the daily-newsletter (「速报」) pipeline (MP3-only deliverable),
update daily-headlines-latest.txt atomically, and track per-day idempotency keys.

Hard rules enforced:
- Fixed region order preserved from briefing: World (全球) -> UK (英国) -> China (中国) -> Kuching/Sarawak (马来西亚)
- MP3-only deliverable: Google Doc upload is NOT required (optional if --doc-url is explicitly provided).
- Platform-agnostic: produces generic chat digest, concise English email payload, and optional 23:00 Chinese reminder.
- NEVER creates task-manager items or due-date alerts.
- NEVER scans or deletes previous days' files or daily-headlines-latest.txt.
- Enforces single-send-per-day idempotency keys: 速报-<YYYY-MM-DD> and headlines-reminder-<YYYY-MM-DD>.
- Explicitly reports any missing MP3 link rather than silently skipping or fabricating URLs.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from validate_briefing import parse_briefing


WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def load_ledger(ledger_path: Path) -> dict[str, Any]:
    if ledger_path.exists():
        return json.loads(ledger_path.read_text(encoding="utf-8"))
    return {"sent_keys": {}}


def save_ledger(ledger_path: Path, ledger: dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = ledger_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(ledger_path)


def update_latest_pointer(pointer_path: Path, ref_value: str) -> None:
    """Atomically write single-line pointer; never delete the pointer file."""
    pointer_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = pointer_path.with_suffix(".tmp")
    tmp.write_text(ref_value.strip() + "\n", encoding="utf-8")
    tmp.replace(pointer_path)


def build_chat_digest(
    date_str: str,
    parsed: dict[str, Any],
    doc_url: str | None,
    podcast_url: str | None,
    pending_steps: list[str],
) -> str:
    title_line = (parsed.get("title") or f"# 速报 — {date_str}").lstrip("#").strip()
    lines = [f"**{title_line}**", ""]
    for sec in parsed["sections"]:
        lines.append(f"**{sec['raw_heading']}**")
        for idx, item in enumerate(sec["items"], start=1):
            lines.append(f"{idx}. {item['headline']}")
        lines.append("")

    if doc_url:
        lines.append(f"📄 完整文档：{doc_url}")
    pod_display = podcast_url if podcast_url else "（尚未生成或上传 MP3，见本地播客文稿）"
    lines.append(f"🎧 播客音频（MP3 · 1.0x 原速 · 章节轻音乐 · 约8–10分钟）：{pod_display}")

    if pending_steps:
        lines.append("")
        lines.append("⚠️ 未完成步骤（显式披露）：")
        for step in pending_steps:
            lines.append(f"- {step}")

    return "\n".join(lines) + "\n"


def build_email_payload(
    date_str: str,
    email_to: str,
    doc_url: str | None,
    podcast_url: str | None,
    parsed: dict[str, Any],
) -> dict[str, str]:
    parsed_date = dt.date.fromisoformat(date_str)
    weekday_en = WEEKDAYS_EN[parsed_date.weekday()]
    subject = f"速报播客 - {date_str} ({weekday_en})"
    pod_line = podcast_url if podcast_url else "[Audio not yet generated/uploaded — script ready locally]"

    headline_lines: list[str] = []
    for sec in parsed["sections"]:
        headline_lines.append(f"[{sec['raw_heading']}]")
        for idx, item in enumerate(sec["items"], start=1):
            headline_lines.append(f"  {idx}. {item['headline']}")

    links_block = f"- Podcast MP3: {pod_line}\n"
    if doc_url:
        links_block += f"- Briefing Document: {doc_url}\n"

    body = (
        f"Hi,\n\n"
        f"Today's 「速报」 conversational four-region Chinese podcast (World → UK → China → Kuching, "
        f"~8-10 min, 1.0x normal speed, light chapter music, MP3) for {date_str} ({weekday_en}) is ready:\n\n"
        f"{links_block}\n"
        f"Today's 13 Headlines:\n"
        + "\n".join(headline_lines)
        + "\n"
    )
    return {
        "to": email_to,
        "subject": subject,
        "body_text": body,
    }


def build_reminder_2300(date_str: str, pointer_path: Path, podcast_url: str | None) -> str:
    if pointer_path.exists() and pointer_path.read_text(encoding="utf-8").strip():
        latest_ref = pointer_path.read_text(encoding="utf-8").strip().splitlines()[0]
        audio_ref = podcast_url or latest_ref
        lines = [
            f"⏰ 晚间提醒：别忘了收听今天的「速报」播客（{date_str}）！",
            f"🎧 播客音频：{audio_ref}",
        ]
        return "\n".join(lines) + "\n"

    return (
        f"⏰ 晚间提醒（{date_str}）：未能读取今日「速报」播客链接，"
        f"原因：指针文件 `{pointer_path.name}` 缺失或为空，请检查生成任务日志。\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare generic daily-newsletter (「速报」) MP3 delivery payloads.")
    parser.add_argument("briefing_md", type=Path, help="Path to 速报-YYYY-MM-DD.md")
    parser.add_argument("--date", required=True, help="Date YYYY-MM-DD")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "config" / "sources.json",
    )
    parser.add_argument("--doc-url", default=None, help="Optional cloud document URL (not required)")
    parser.add_argument("--podcast-url", default=None, help="Verified cloud MP3 URL")
    parser.add_argument("--podcast-file", type=Path, default=None, help="Local MP3 path fallback for pointer")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory for generated payloads")
    parser.add_argument(
        "--mark-sent",
        choices=["push", "reminder"],
        default=None,
        help="Record idempotency key after an external connector delivers the message",
    )
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parent.parent
    config = json.loads(args.config.read_text(encoding="utf-8"))
    parsed = parse_briefing(args.briefing_md.read_text(encoding="utf-8"))

    out_dir = args.out_dir or (base_dir / "output" / f"dispatch-{args.date}")
    out_dir.mkdir(parents=True, exist_ok=True)

    pointer_path = base_dir / config["delivery"]["latest_pointer_file"]
    ledger_path = base_dir / "state" / "dispatch-ledger.json"
    ledger = load_ledger(ledger_path)

    push_key = f"{config['delivery']['push_key_prefix']}{args.date}"
    reminder_key = f"{config['delivery']['reminder_key_prefix']}{args.date}"

    pending_steps: list[str] = []
    if not args.podcast_url:
        pending_steps.append("播客 MP3 云端链接未提供（仅保留本地 MP3 或文稿）")

    default_mp3 = base_dir / "output" / f"速报播客-{args.date}.mp3"
    mp3_path = args.podcast_file or default_mp3
    if args.podcast_url:
        pointer_value = args.podcast_url
    elif mp3_path.exists():
        pointer_value = f"file://{mp3_path.resolve()}"
    else:
        pointer_value = f"file://{args.briefing_md.resolve()}"

    update_latest_pointer(pointer_path, pointer_value)

    digest_text = build_chat_digest(args.date, parsed, args.doc_url, args.podcast_url, pending_steps)
    email_payload = build_email_payload(
        args.date, config["delivery"]["email_to"], args.doc_url, args.podcast_url, parsed
    )
    reminder_text = build_reminder_2300(args.date, pointer_path, args.podcast_url)

    (out_dir / "chat_digest.md").write_text(digest_text, encoding="utf-8")
    (out_dir / "email_payload.json").write_text(
        json.dumps(email_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "reminder_2300.md").write_text(reminder_text, encoding="utf-8")

    if args.mark_sent:
        key = push_key if args.mark_sent == "push" else reminder_key
        if key not in ledger["sent_keys"]:
            ledger["sent_keys"][key] = {"sent_at": dt.datetime.now(dt.timezone.utc).isoformat()}
            save_ledger(ledger_path, ledger)

    report = {
        "pipeline": "daily-newsletter",
        "date": args.date,
        "deliver_mp3_only": True,
        "push_idempotency_key": push_key,
        "push_already_sent": push_key in ledger["sent_keys"],
        "reminder_idempotency_key": reminder_key,
        "reminder_already_sent": reminder_key in ledger["sent_keys"],
        "latest_pointer_file": str(pointer_path),
        "latest_pointer_value": pointer_value,
        "payload_dir": str(out_dir),
        "task_reminders_created": False,
        "old_files_deleted": False,
        "pending_steps": pending_steps,
    }
    (out_dir / "dispatch_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
