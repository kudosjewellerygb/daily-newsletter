#!/usr/bin/env python3
"""
Autonomous daily 21:00 (Europe/London) runner for GitHub Actions (or any always-on server).
Uses Google Gemini API with Google Search grounding (free tier available via Google AI Studio)
to gather & verify the 13 stories in exact order (World 3 -> UK 4 -> China uncensored 3 -> Kuching 3),
generates the conversational dual-host Chinese script, synthesizes audio via edge-tts, mixes 1.0x MP3
with warm light chapter start/end music, publishes to `docs/feed.xml` & `docs/index.html` (GitHub Pages),
and optionally sends the concise English email via Gmail SMTP.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types

from build_podcast import build_podcast
from prepare_dispatch import build_email_payload, update_latest_pointer
from publish_site import publish_episode, resolve_base_url
from synthesize_segments import build_segments
from validate_briefing import parse_briefing, validate

WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def get_london_now() -> dt.datetime:
    return dt.datetime.now(ZoneInfo("Europe/London"))


def generate_briefing_and_script(date_str: str, weekday_zh: str, model: str) -> tuple[str, str]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY environment variable.")

    client = genai.Client(api_key=api_key)
    d = dt.date.fromisoformat(date_str)
    title_date = f"{d.year}年{d.month}月{d.day}日（{weekday_zh}）"

    briefing_prompt = f"""You are a senior bilingual news editor producing today's 「速报」 (daily-newsletter) briefing for {title_date} (Europe/London).
Use Google Search to gather ONLY real, verified news published within the past 48 hours. Never fabricate facts, numbers, or URLs.

Produce a Simplified Chinese Markdown document following this EXACT format and EXACT 4-region order (13 stories total):

# 速报 — {title_date}

## 全球
(3 most important world stories from BBC World, Reuters, UN News, Al Jazeera, AFP, or AP News)

## 英国
(4 most important UK stories from BBC News, The Guardian, Sky News, or Financial Times)

## 中国
(3 most significant China stories — FULL SCOPE, UNCENSORED: actively check Reuters, BBC News/BBC中文, Financial Times, AP News, 财新, 新华社, 央视新闻, 中新网; explicitly include politically sensitive news, leadership/policy shifts, geopolitics, or major incidents/disasters that may be censored domestically alongside economy/tech)

## 马来西亚（古晋·砂拉越）
(3 stories STRICTLY about Kuching and Sarawak, Malaysia from The Borneo Post, DayakDaily, Sarawak Tribune, The Star, Bernama, Malay Mail, or The Edge Malaysia)

STRICT FORMATTING FOR EVERY SINGLE ITEM (13 items total):
### <number>. <Simplified Chinese headline>
<ONE single paragraph of STRICTLY 185 to 230 Chinese characters covering background, timeline, key actors, core figures, direct impact, and watchpoints>
**来源：** <Source Name> | [原文链接](<Exact verified https URL>)

Output ONLY the raw Markdown starting with `# 速报 — {title_date}` and nothing else."""

    resp1 = client.models.generate_content(
        model=model,
        contents=briefing_prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.3,
        ),
    )
    briefing_md = (resp1.text or "").strip()
    if briefing_md.startswith("```"):
        briefing_md = briefing_md.strip("`").lstrip("markdown").lstrip("md").strip()

    script_prompt = f"""You are a top Chinese podcast writer turning the verified 「速报」 briefing below into a lively, natural, dual-host conversational Chinese podcast script (~8.5 to 9.5 minutes at normal 1.0x speaking speed, roughly 2,000–2,350 Chinese characters total).

Hosts:
- **小云：** (male host, calm analytical anchor)
- **小晓：** (female co-host, sharp conversational commentator)

STRICT RULES:
1. Exactly 4 chapters in this FIXED order using these EXACT markdown H2 headings:
   ## 速报·全球篇
   ## 速报·英国篇
   ## 速报·中国篇
   ## 速报·古晋砂拉越篇
2. Every dialogue line MUST start with `**小云：** ` or `**小晓：** `.
3. Open `## 速报·全球篇` with a warm 21:00 evening welcome ("晚上好，欢迎收听今天的每日速报……") and close `## 速报·古晋砂拉越篇` with a warm sign-off ("感谢收听今天的每日速报，我们明晚九点再见！").
4. Discuss EVERY ONE of the 13 stories naturally in back-and-forth conversation (background, core numbers, implications) — never dry headline reading.
5. Keep total spoken length balanced (~500–600 Chinese characters per chapter) so the final 1.0x MP3 with light chapter music lands smoothly between 8 and 10 minutes.
6. Output ONLY the Markdown script starting with `# 速报播客脚本 — {date_str}`.

VERIFIED BRIEFING:
{briefing_md}
"""
    resp2 = client.models.generate_content(
        model=model,
        contents=script_prompt,
        config=types.GenerateContentConfig(temperature=0.5),
    )
    script_md = (resp2.text or "").strip()
    if script_md.startswith("```"):
        script_md = script_md.strip("`").lstrip("markdown").lstrip("md").strip()

    return briefing_md + "\n", script_md + "\n"


def send_gmail_smtp(email_payload: dict[str, str]) -> bool:
    gmail_user = os.environ.get("GMAIL_USER", "").strip()
    gmail_pass = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    if not gmail_user or not gmail_pass:
        print("Skipping email notification: GMAIL_USER / GMAIL_APP_PASSWORD not set.")
        return False

    msg = EmailMessage()
    msg["From"] = gmail_user
    msg["To"] = email_payload["to"]
    msg["Subject"] = email_payload["subject"]
    msg.set_content(email_payload["body_text"])

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(gmail_user, gmail_pass)
        smtp.send_message(msg)
    print(f"Email sent to {email_payload['to']} via Gmail SMTP.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Autonomous 21:00 UK daily-newsletter runner.")
    parser.add_argument("--date", default=None, help="Override date YYYY-MM-DD (default: today in Europe/London)")
    parser.add_argument("--enforce-london-hour", type=int, default=None, help="Exit 0 early if Europe/London hour != N (handles GMT/BST)")
    parser.add_argument("--model", default=os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"))
    parser.add_argument("--base-url", default=None, help="Public site base URL for RSS feed")
    args = parser.parse_args()

    now_uk = get_london_now()
    if args.enforce_london_hour is not None and now_uk.hour != args.enforce_london_hour:
        print(f"Current Europe/London time is {now_uk.strftime('%Y-%m-%d %H:%M %Z')} (waiting for hour {args.enforce_london_hour:02d}); skipping.")
        return 0

    date_str = args.date or now_uk.strftime("%Y-%m-%d")
    d_obj = dt.date.fromisoformat(date_str)
    weekday_zh = WEEKDAYS_ZH[d_obj.weekday()]
    weekday_en = WEEKDAYS_EN[d_obj.weekday()]

    base_dir = Path(__file__).resolve().parent.parent
    config_path = base_dir / "config" / "sources.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    out_dir = base_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    briefing_path = out_dir / f"速报-{date_str}.md"
    script_path = out_dir / f"速报播客脚本-{date_str}.md"
    seg_dir = out_dir / f"segments-{date_str}"
    mp3_path = out_dir / f"速报播客-{date_str}.mp3"

    print(f"[{date_str} {weekday_en}] Generating verified briefing & conversational script via {args.model}...")
    briefing_md, script_md = generate_briefing_and_script(date_str, weekday_zh, args.model)
    briefing_path.write_text(briefing_md, encoding="utf-8")
    script_path.write_text(script_md, encoding="utf-8")

    passed, val_report = validate(briefing_path, config_path, expected_date=date_str)
    print(f"Validation passed={passed}, items={val_report['total_items']}, errors={len(val_report['errors'])}")
    if not passed:
        print("Validation notes:", json.dumps(val_report["errors"], ensure_ascii=False, indent=2))

    print("Synthesizing 4 dual-host conversational Chinese audio segments via edge-tts...")
    seg_durations = asyncio.run(build_segments(script_path, seg_dir, rate="+0%"))
    print("Raw segment durations:", seg_durations)

    print("Mixing 1.0x MP3 with warm light chapter start/end background music...")
    pod_report = build_podcast(
        global_seg=seg_dir / "global.wav",
        uk=seg_dir / "uk.wav",
        cn=seg_dir / "cn.wav",
        my=seg_dir / "my.wav",
        output_mp3=mp3_path,
        speed=1.0,
        qscale=3,
        with_music=True,
    )
    print("Podcast report:", json.dumps(pod_report, ensure_ascii=False, indent=2))

    base_url = resolve_base_url(args.base_url, config)
    pub_report = publish_episode(
        date_str=date_str,
        mp3_path=mp3_path,
        briefing_md=briefing_path,
        docs_dir=base_dir / "docs",
        base_url=base_url,
        config=config,
    )
    print("Published podcast site & RSS:", json.dumps(pub_report, ensure_ascii=False, indent=2))

    pointer_path = base_dir / config["delivery"]["latest_pointer_file"]
    update_latest_pointer(pointer_path, pub_report["player_url"])

    parsed = parse_briefing(briefing_md)
    email_payload = build_email_payload(
        date_str=date_str,
        email_to=config["delivery"]["email_to"],
        doc_url=pub_report["player_url"],
        podcast_url=pub_report["mp3_url"],
        parsed=parsed,
    )
    # Put Web Player + RSS prominently in email body
    email_payload["body_text"] = (
        f"Hi,\n\n"
        f"Today's Kelvin Daily Briefing (「速报」) for {date_str} ({weekday_en}) is live!\n"
        f"Ask Google Home: \"OK Google, play today's briefing\" — or tap below:\n\n"
        f"- Click & Play (Web Player): {pub_report['player_url']}\n"
        f"- Podcast RSS Feed: {pub_report['rss_url']}\n"
        f"- Direct MP3: {pub_report['mp3_url']}\n\n"
        + email_payload["body_text"].split("Today's 13 Headlines:", 1)[-1].lstrip()
    )
    email_payload["body_text"] = email_payload["body_text"].replace(
        f"- Direct MP3: {pub_report['mp3_url']}\n\n",
        f"- Direct MP3: {pub_report['mp3_url']}\n\nToday's 13 Headlines:\n",
    )
    send_gmail_smtp(email_payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
