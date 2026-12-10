#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import email.utils
import html
import json
import os
import re
import smtplib
import sys
import urllib.request
import xml.etree.ElementTree as ET
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

from build_podcast import build_podcast
from prepare_dispatch import build_email_payload, update_latest_pointer
from publish_site import publish_episode, resolve_base_url
from synthesize_segments import build_segments
from validate_briefing import parse_briefing, validate

WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

RSS_FEEDS: dict[str, list[tuple[str, str]]] = {
    "全球 (World News — pick 3)": [
        ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
        ("UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml"),
    ],
    "英国 (UK — pick 4)": [
        ("BBC News", "https://feeds.bbci.co.uk/news/uk/rss.xml"),
        ("The Guardian", "https://www.theguardian.com/uk/rss"),
        ("Sky News", "https://feeds.skynews.com/feeds/rss/uk.xml"),
    ],
    "中国 (China full-scope incl. sensitive/political/major incidents — pick 3)": [
        ("BBC中文", "https://feeds.bbci.co.uk/zhongwen/simp/rss.xml"),
        ("BBC News", "https://feeds.bbci.co.uk/news/world/asia/china/rss.xml"),
        ("The Guardian", "https://www.theguardian.com/world/china/rss"),
        ("Reuters/International", "https://news.google.com/rss/search?q=China+politics+OR+government+OR+incident+OR+economy+when:2d&hl=en-GB&gl=GB&ceid=GB:en"),
    ],
    "马来西亚（古晋·砂拉越） (Kuching & Sarawak ONLY — pick 3)": [
        ("The Borneo Post", "https://www.theborneopost.com/feed/"),
        ("DayakDaily", "https://dayakdaily.com/feed/"),
        ("Sarawak Tribune", "https://www.newsarawaktribune.com.my/feed/"),
        ("Malay Mail / Local", "https://news.google.com/rss/search?q=Kuching+OR+Sarawak+when:2d&hl=en-MY&gl=MY&ceid=MY:en"),
    ],
}

GEMINI_FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
]


def get_london_now() -> dt.datetime:
    return dt.datetime.now(ZoneInfo("Europe/London"))


def clean_html(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def fetch_rss_items(source_name: str, url: str, cutoff_utc: dt.datetime, limit: int = 8) -> list[dict[str, str]]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; KelvinDailyBriefing/1.0)"})
    items: list[dict[str, str]] = []
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
        root = ET.fromstring(raw)
        for el in root.findall(".//item")[:25]:
            title = clean_html(el.findtext("title") or "")
            link = (el.findtext("link") or "").strip()
            desc = clean_html(el.findtext("description") or "")[:360]
            pub_raw = (el.findtext("pubDate") or "").strip()
            if pub_raw:
                try:
                    pub_dt = email.utils.parsedate_to_datetime(pub_raw)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=dt.timezone.utc)
                    if pub_dt.astimezone(dt.timezone.utc) < cutoff_utc:
                        continue
                except Exception:
                    pass
            if title and link.startswith("http"):
                items.append({"source": source_name, "title": title, "summary": desc, "url": link})
            if len(items) >= limit:
                break
    except Exception as exc:
        print(f"  [WARN] RSS fetch skipped for {source_name} ({url}): {exc}")
    return items


def gather_live_news() -> str:
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=54)
    blocks: list[str] = []
    for region_label, feeds in RSS_FEEDS.items():
        region_items: list[dict[str, str]] = []
        for src_name, url in feeds:
            region_items.extend(fetch_rss_items(src_name, url, cutoff, limit=7))
        print(f"Fetched {len(region_items)} live RSS candidates for {region_label}")
        lines = [f"=== {region_label} ==="]
        for idx, it in enumerate(region_items[:20], start=1):
            lines.append(f"{idx}. [{it['source']}] {it['title']}\n   Summary: {it['summary']}\n   URL: {it['url']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def call_groq(prompt: str, temperature: float = 0.35) -> str:
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    model = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    payload = json.dumps(
        {
            "model": model,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "KelvinDailyBriefing/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (data["choices"][0]["message"]["content"] or "").strip()


def call_gemini(prompt: str, preferred_model: str | None, temperature: float = 0.35) -> str:
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    client = genai.Client(api_key=api_key)

    models_to_try: list[str] = []
    if preferred_model:
        models_to_try.append(preferred_model)
    for m in GEMINI_FALLBACK_MODELS:
        if m not in models_to_try:
            models_to_try.append(m)

    last_err: Exception | None = None
    for model_name in models_to_try:
        try:
            print(f"  Trying Gemini model: {model_name} ...")
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=temperature),
            )
            text = (resp.text or "").strip()
            if text:
                print(f"  Success with Gemini model: {model_name}")
                return text
        except Exception as exc:
            print(f"  [WARN] Gemini {model_name} failed: {exc}")
            last_err = exc
    raise RuntimeError(f"All Gemini models failed. Last error: {last_err}")


def call_llm(prompt: str, preferred_model: str | None, temperature: float = 0.35) -> str:
    has_groq = bool(os.environ.get("GROQ_API_KEY", "").strip())
    has_gemini = bool(os.environ.get("GEMINI_API_KEY", "").strip())

    if has_gemini:
        try:
            return call_gemini(prompt, preferred_model, temperature=temperature)
        except Exception as exc:
            if has_groq:
                print(f"Gemini unavailable ({exc}); falling back to Groq...")
                return call_groq(prompt, temperature=temperature)
            raise
    if has_groq:
        return call_groq(prompt, temperature=temperature)
    raise RuntimeError("Missing API key: set GEMINI_API_KEY (or free GROQ_API_KEY) in GitHub Secrets.")


def strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    return text.strip()


def generate_briefing_and_script(date_str: str, weekday_zh: str, model: str | None) -> tuple[str, str]:
    d = dt.date.fromisoformat(date_str)
    title_date = f"{d.year}年{d.month}月{d.day}日（{weekday_zh}）"
    spoken_date = f"{d.year}年{d.month}月{d.day}日，{weekday_zh}"

    live_news = gather_live_news()

    briefing_prompt = f"""You are a senior bilingual news editor producing today's 「速报」 (daily-newsletter) briefing for {title_date} (Europe/London).
Select ONLY from the real live RSS news items provided below (never invent headlines, figures, or URLs — copy the exact URLs verbatim).

Produce a Simplified Chinese Markdown document in this EXACT 4-region sequence (13 stories total):

# 速报 — {title_date}

## 全球
(Select the 3 most important World News stories)

## 英国
(Select the 4 most important UK stories)

## 中国
(Select the 3 most significant China stories — FULL SCOPE, UNCENSORED: prioritize politically sensitive news, leadership/policy developments, geopolitics, major incidents/disasters, and major economy/tech stories)

## 马来西亚（古晋·砂拉越）
(Select 3 stories STRICTLY about Kuching and Sarawak, Malaysia)

STRICT FORMAT FOR EVERY ITEM (13 items total):
### <number>. <Simplified Chinese headline>
<ONE single paragraph of STRICTLY 185 to 230 Chinese characters covering background, key actors, facts/numbers from the feed, significance, and watchpoints>
**来源：** <Source Name> | [原文链接](<Exact URL copied from the feed below>)

Output ONLY the raw Markdown starting with `# 速报 — {title_date}`.

LIVE RSS NEWS FEED CANDIDATES:
{live_news}
"""
    briefing_md = strip_fences(call_llm(briefing_prompt, model, temperature=0.3))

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
3. Open `## 速报·全球篇` IMMEDIATELY with today's date, weekday, and a warm 21:00 evening welcome — the VERY FIRST line by **小云：** MUST announce `{spoken_date}` (e.g. `**小云：** 晚上好，今天是{spoken_date}，欢迎收听每日速报。`), followed by **小晓：** greeting listeners and briefly previewing today's four regions (全球、英国、中国、古晋砂拉越). Close `## 速报·古晋砂拉越篇` with a warm sign-off ("感谢收听今天的每日速报，我们明晚九点再见！").
4. Discuss EVERY ONE of the 13 stories naturally in back-and-forth conversation (background, core figures, implications) — never dry headline reading.
5. Keep total spoken length balanced (~500–600 Chinese characters per chapter) so the final 1.0x MP3 with light chapter music lands smoothly between 8 and 10 minutes.
6. Output ONLY the Markdown script starting with `# 速报播客脚本 — {date_str}`.

VERIFIED BRIEFING:
{briefing_md}
"""
    script_md = strip_fences(call_llm(script_prompt, model, temperature=0.5))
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
    parser.add_argument("--enforce-london-hour", type=int, default=None, help="Exit 0 early if Europe/London hour < N or today is already published (handles GMT/BST and cron delays)")
    parser.add_argument("--model", default=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    parser.add_argument("--base-url", default=None, help="Public site base URL for RSS feed")
    args = parser.parse_args()

    now_uk = get_london_now()
    if args.enforce_london_hour is not None and now_uk.hour < args.enforce_london_hour:
        print(f"Current Europe/London time is {now_uk.strftime('%Y-%m-%d %H:%M %Z')} (waiting for hour >= {args.enforce_london_hour:02d}); skipping.")
        return 0

    date_str = args.date or now_uk.strftime("%Y-%m-%d")
    d_obj = dt.date.fromisoformat(date_str)
    weekday_zh = WEEKDAYS_ZH[d_obj.weekday()]
    weekday_en = WEEKDAYS_EN[d_obj.weekday()]

    base_dir = Path(__file__).resolve().parent.parent
    if args.enforce_london_hour is not None:
        existing_mp3 = base_dir / "docs" / "episodes" / f"subao-{date_str}.mp3"
        if existing_mp3.exists():
            print(f"Episode for {date_str} already published ({existing_mp3.name}); skipping.")
            return 0
    config_path = base_dir / "config" / "sources.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    out_dir = base_dir / "output"
    out_dir.mkdir(parents=True, exist_ok=True)

    briefing_path = out_dir / f"速报-{date_str}.md"
    script_path = out_dir / f"速报播客脚本-{date_str}.md"
    seg_dir = out_dir / f"segments-{date_str}"
    mp3_path = out_dir / f"速报播客-{date_str}.mp3"

    print(f"[{date_str} {weekday_en}] Fetching live RSS news & generating conversational script...")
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
    headlines_part = email_payload["body_text"].split("Today's 13 Headlines:", 1)[-1].lstrip()
    email_payload["body_text"] = (
        f"Hi,\n\n"
        f"Today's Kelvin Daily Briefing (「速报」) for {date_str} ({weekday_en}) is live!\n"
        f"Ask Google Home: \"OK Google, play today's briefing\" — or tap below:\n\n"
        f"- Click & Play (Web Player): {pub_report['player_url']}\n"
        f"- Podcast RSS Feed: {pub_report['rss_url']}\n"
        f"- Direct MP3: {pub_report['mp3_url']}\n\n"
        f"Today's 13 Headlines:\n{headlines_part}"
    )
    send_gmail_smtp(email_payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
