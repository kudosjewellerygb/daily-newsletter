#!/usr/bin/env python3
"""
Publish a daily-newsletter (「速报」) episode to the static podcast site (`docs/`):
- Copies MP3 to ASCII-safe `docs/episodes/subao-<YYYY-MM-DD>.mp3`
- Updates `docs/episodes.json` (non-destructive, newest first)
- Generates Apple Podcasts & YouTube Studio–compliant `docs/feed.xml` (RSS 2.0 + iTunes)
  with plain-text chapter timestamps (no raw HTML, per YouTube Studio RSS rules)
- Generates mobile-first Web Audio Player `docs/index.html` with clickable chapter jump buttons
  (World -> UK -> China -> Kuching), 13 headlines + source links, archive switcher, and RSS copy.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from validate_briefing import parse_briefing

WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAYS_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

CHAPTER_META = [
    ("global", "全球 · World News", "🌍 World"),
    ("uk", "英国 · UK", "🇬🇧 UK"),
    ("cn", "中国 · China", "🇨🇳 China"),
    ("my", "古晋·砂拉越 · Kuching", "🇲🇾 Kuching"),
]


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    )
    return float(out.strip())


def fmt_mmss(sec: float) -> str:
    total = max(0, int(round(sec)))
    m, s = divmod(total, 60)
    return f"{m:02d}:{s:02d}"


def resolve_base_url(cli_base_url: str | None, config: dict[str, Any]) -> str:
    if cli_base_url:
        return cli_base_url.rstrip("/")
    env_url = os.environ.get("SITE_BASE_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    gh_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if "/" in gh_repo:
        owner, repo = gh_repo.split("/", 1)
        return f"https://{owner}.github.io/{repo}"
    cfg_url = config.get("podcast_site", {}).get("base_url", "").strip()
    if cfg_url:
        return cfg_url.rstrip("/")
    return "https://YOUR_GITHUB_USERNAME.github.io/daily-newsletter"


def build_rss_xml(episodes: list[dict[str, Any]], base_url: str, site_cfg: dict[str, Any]) -> str:
    show_title = site_cfg.get("title", "Kelvin Daily Briefing")
    show_subtitle = site_cfg.get(
        "subtitle", "每日速报 · World, UK, China & Kuching Conversational News Podcast"
    )
    show_desc = site_cfg.get(
        "description",
        "Daily 21:00 UK conversational Chinese news briefing covering 13 verified stories in fixed order: "
        "World News (3), UK (4), China full-scope (3), and Kuching, Sarawak / Malaysia (3).",
    )
    author = site_cfg.get("author", "Kelvin Daily Briefing")
    owner_email = site_cfg.get("email", "kelvinbongcn100@gmail.com")
    language = site_cfg.get("language", "zh-cn")
    category = site_cfg.get("category", "News")
    subcategory = site_cfg.get("subcategory", "Daily News")

    ET.register_namespace("itunes", "http://www.itunes.com/dtds/podcast-1.0.dtd")
    ET.register_namespace("atom", "http://www.w3.org/2005/Atom")

    ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
    ATOM = "{http://www.w3.org/2005/Atom}"

    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = show_title
    ET.SubElement(channel, "link").text = f"{base_url}/"
    ET.SubElement(channel, "language").text = language
    ET.SubElement(channel, "description").text = show_desc
    ET.SubElement(channel, "lastBuildDate").text = email.utils.format_datetime(
        dt.datetime.now(dt.timezone.utc)
    )
    ET.SubElement(
        channel,
        f"{ATOM}link",
        {"href": f"{base_url}/feed.xml", "rel": "self", "type": "application/rss+xml"},
    )

    ET.SubElement(channel, f"{ITUNES}author").text = author
    ET.SubElement(channel, f"{ITUNES}subtitle").text = show_subtitle
    ET.SubElement(channel, f"{ITUNES}summary").text = show_desc
    ET.SubElement(channel, f"{ITUNES}explicit").text = "false"
    ET.SubElement(channel, f"{ITUNES}type").text = "episodic"
    owner = ET.SubElement(channel, f"{ITUNES}owner")
    ET.SubElement(owner, f"{ITUNES}name").text = author
    ET.SubElement(owner, f"{ITUNES}email").text = owner_email
    ET.SubElement(channel, f"{ITUNES}image", {"href": f"{base_url}/cover.jpg"})

    img = ET.SubElement(channel, "image")
    ET.SubElement(img, "url").text = f"{base_url}/cover.jpg"
    ET.SubElement(img, "title").text = show_title
    ET.SubElement(img, "link").text = f"{base_url}/"

    cat = ET.SubElement(channel, f"{ITUNES}category", {"text": category})
    ET.SubElement(cat, f"{ITUNES}category", {"text": subcategory})

    for ep in episodes:
        item = ET.SubElement(channel, "item")
        ep_url = f"{base_url}/episodes/{ep['mp3_filename']}"
        # Plain text description (no HTML tags, compliant with YouTube Studio RSS ingestion)
        desc_lines = [
            f"Daily 4-region Chinese news podcast ({ep['date']}, {ep['weekday_en']}) — World, UK, China & Kuching.",
            "",
            "Chapters:",
        ]
        ch = ep.get("chapter_starts_sec") or {}
        for key, label, _ in CHAPTER_META:
            if key in ch:
                desc_lines.append(f"{fmt_mmss(ch[key])} {label}")
        desc_lines.append("")
        desc_lines.append("Headlines:")
        for sec in ep.get("sections", []):
            desc_lines.append(f"[{sec['heading']}]")
            for idx, story in enumerate(sec.get("items", []), start=1):
                desc_lines.append(f"{idx}. {story['headline']}")
        plain_desc = "\n".join(desc_lines).replace("<", "").replace(">", "")

        ET.SubElement(item, "title").text = ep["title"]
        ET.SubElement(item, "link").text = f"{base_url}/?ep={ep['date']}"
        ET.SubElement(item, "guid", {"isPermaLink": "false"}).text = f"kelvin-daily-briefing-{ep['date']}"
        ET.SubElement(item, "pubDate").text = ep["pub_date_rfc2822"]
        ET.SubElement(item, "description").text = plain_desc
        ET.SubElement(
            item,
            "enclosure",
            {"url": ep_url, "length": str(ep["file_size_bytes"]), "type": "audio/mpeg"},
        )
        ET.SubElement(item, f"{ITUNES}duration").text = fmt_mmss(ep["duration_sec"])
        ET.SubElement(item, f"{ITUNES}explicit").text = "false"
        ET.SubElement(item, f"{ITUNES}episodeType").text = "full"
        ET.SubElement(item, f"{ITUNES}image", {"href": f"{base_url}/cover.jpg"})

    ET.indent(rss, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="unicode") + "\n"


def build_web_player_html(site_cfg: dict[str, Any]) -> str:
    show_title = site_cfg.get("title", "Kelvin Daily Briefing")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{show_title} — 每日速报播客</title>
  <link rel="alternate" type="application/rss+xml" title="{show_title}" href="./feed.xml" />
  <style>
    :root {{
      --bg: #0b1220;
      --surface: #111b2e;
      --surface-2: #17233a;
      --border: rgba(148, 163, 184, 0.18);
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-soft: rgba(56, 189, 248, 0.15);
      --amber: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "PingFang SC", "Noto Sans SC", sans-serif;
      background: radial-gradient(circle at 80% 0%, rgba(56, 189, 248, 0.12), transparent 45%), var(--bg);
      color: var(--text);
      line-height: 1.55;
      min-height: 100vh;
    }}
    .wrap {{ max-width: 820px; margin: 0 auto; padding: 24px 16px 64px; }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 20px;
      padding: 20px;
      box-shadow: 0 20px 50px rgba(2, 6, 23, 0.45);
    }}
    .hero {{ display: flex; gap: 18px; align-items: center; flex-wrap: wrap; }}
    .cover {{
      width: 112px; height: 112px; border-radius: 16px;
      object-fit: cover; border: 1px solid var(--border); flex-shrink: 0;
    }}
    .hero-meta {{ flex: 1; min-width: 220px; }}
    .badge {{
      display: inline-flex; align-items: center; gap: 6px;
      font-size: 12px; font-weight: 600; color: var(--accent);
      background: var(--accent-soft); padding: 4px 10px; border-radius: 999px;
      margin-bottom: 8px;
    }}
    h1 {{ margin: 0 0 4px; font-size: 22px; font-weight: 750; letter-spacing: -0.01em; }}
    .sub {{ margin: 0; font-size: 13.5px; color: var(--muted); }}
    .rss-row {{ display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; }}
    .btn {{
      appearance: none; border: 1px solid var(--border); background: var(--surface-2);
      color: var(--text); padding: 8px 14px; border-radius: 10px; font-size: 13px;
      font-weight: 600; cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
      transition: transform 0.12s ease, border-color 0.12s ease, background 0.12s ease;
    }}
    .btn:hover {{ border-color: var(--accent); background: rgba(56, 189, 248, 0.12); }}
    .btn-primary {{ background: var(--accent); color: #082f49; border-color: transparent; }}
    .btn-primary:hover {{ background: #7dd3fc; color: #082f49; }}

    .player {{ margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--border); }}
    .ep-title {{ font-size: 17px; font-weight: 700; margin: 0 0 12px; }}
    .controls {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .play-btn {{
      width: 52px; height: 52px; border-radius: 50%; border: none;
      background: var(--accent); color: #082f49; font-size: 20px; font-weight: 800;
      cursor: pointer; display: inline-flex; align-items: center; justify-content: center; flex-shrink: 0;
    }}
    .play-btn:hover {{ background: #7dd3fc; }}
    .seek-wrap {{ flex: 1; min-width: 180px; }}
    input[type="range"] {{ width: 100%; accent-color: var(--accent); cursor: pointer; }}
    .time-row {{ display: flex; justify-content: space-between; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }}

    .chapters {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; margin-top: 14px; }}
    .ch-btn {{
      text-align: left; padding: 10px 12px; border-radius: 12px;
      border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
      cursor: pointer; transition: border-color 0.15s, background 0.15s;
    }}
    .ch-btn.active {{ border-color: var(--accent); background: var(--accent-soft); }}
    .ch-name {{ font-size: 13.5px; font-weight: 650; display: block; }}
    .ch-time {{ font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }}

    .section-title {{ font-size: 14px; font-weight: 700; color: var(--accent); text-transform: uppercase; letter-spacing: 0.05em; margin: 26px 0 10px; }}
    .region-card {{
      background: var(--surface); border: 1px solid var(--border);
      border-radius: 14px; padding: 14px 16px; margin-bottom: 12px;
    }}
    .region-head {{ font-size: 15px; font-weight: 700; margin: 0 0 8px; display: flex; justify-content: space-between; align-items: center; }}
    .story-list {{ margin: 0; padding-left: 18px; }}
    .story-list li {{ margin-bottom: 8px; font-size: 14px; }}
    .story-src {{ font-size: 12px; color: var(--muted); margin-left: 6px; text-decoration: none; }}
    .story-src:hover {{ color: var(--accent); text-decoration: underline; }}

    .archive {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .ep-chip {{
      padding: 7px 12px; border-radius: 10px; border: 1px solid var(--border);
      background: var(--surface); color: var(--text); font-size: 13px; cursor: pointer;
    }}
    .ep-chip.active {{ border-color: var(--accent); background: var(--accent-soft); color: var(--accent); font-weight: 650; }}
    .toast {{ font-size: 12.5px; color: #34d399; margin-left: 4px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <div class="hero">
        <img class="cover" src="./cover.jpg" alt="{show_title}" />
        <div class="hero-meta">
          <div class="badge">● Daily 21:00 UK · 1.0x Conversational Podcast</div>
          <h1>{show_title}</h1>
          <p class="sub">每日速报 · World News → UK → China → Kuching (Sarawak)</p>
          <div class="rss-row">
            <button id="copyRssBtn" class="btn btn-primary" type="button">Copy RSS Feed URL</button>
            <a class="btn" href="./feed.xml" target="_blank" rel="noopener">Open feed.xml</a>
            <span id="toast" class="toast"></span>
          </div>
        </div>
      </div>

      <div class="player">
        <div id="epTitle" class="ep-title">Loading latest briefing…</div>
        <div class="controls">
          <button id="playBtn" class="play-btn" type="button" aria-label="Play / Pause">▶</button>
          <button id="backBtn" class="btn" type="button">-15s</button>
          <button id="fwdBtn" class="btn" type="button">+15s</button>
          <button id="speedBtn" class="btn" type="button">1.0x</button>
          <div class="seek-wrap">
            <input id="seekBar" type="range" min="0" max="100" value="0" step="0.5" />
            <div class="time-row">
              <span id="curTime">00:00</span>
              <span id="durTime">00:00</span>
            </div>
          </div>
        </div>
        <div id="chapters" class="chapters"></div>
        <audio id="audio" preload="metadata"></audio>
      </div>
    </div>

    <div class="section-title">Episodes</div>
    <div id="archive" class="archive"></div>

    <div class="section-title">Today's 13 Stories &amp; Sources</div>
    <div id="stories"></div>
  </div>

  <script>
    (async () => {{
      const CHAPTER_LABELS = [
        ['global', '🌍 World News · 全球'],
        ['uk', '🇬🇧 UK · 英国'],
        ['cn', '🇨🇳 China · 中国'],
        ['my', '🇲🇾 Kuching · 古晋'],
      ];
      const SPEEDS = [1.0, 1.15, 1.25, 1.5, 0.9];
      let speedIdx = 0;
      let episodes = [];
      let currentEp = null;

      const audio = document.getElementById('audio');
      const playBtn = document.getElementById('playBtn');
      const seekBar = document.getElementById('seekBar');
      const curTime = document.getElementById('curTime');
      const durTime = document.getElementById('durTime');
      const speedBtn = document.getElementById('speedBtn');

      const fmt = (s) => {{
        const t = Math.max(0, Math.floor(s || 0));
        return String(Math.floor(t / 60)).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0');
      }};

      document.getElementById('copyRssBtn').addEventListener('click', async () => {{
        const rssUrl = new URL('./feed.xml', window.location.href).href;
        try {{
          await navigator.clipboard.writeText(rssUrl);
          document.getElementById('toast').textContent = 'RSS URL copied!';
          setTimeout(() => (document.getElementById('toast').textContent = ''), 2500);
        }} catch {{
          window.prompt('Copy this RSS URL:', rssUrl);
        }}
      }});

      function loadEpisode(ep, autoplay = false) {{
        currentEp = ep;
        document.getElementById('epTitle').textContent = `${{ep.title}} (${{fmt(ep.duration_sec)}})`;
        audio.src = `./episodes/${{ep.mp3_filename}}`;
        audio.playbackRate = SPEEDS[speedIdx];
        durTime.textContent = fmt(ep.duration_sec);
        curTime.textContent = '00:00';
        seekBar.value = 0;
        playBtn.textContent = '▶';

        // Render chapter jump buttons
        const chWrap = document.getElementById('chapters');
        chWrap.innerHTML = '';
        const starts = ep.chapter_starts_sec || {{}};
        CHAPTER_LABELS.forEach(([key, label]) => {{
          if (starts[key] === undefined) return;
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'ch-btn';
          b.dataset.key = key;
          b.dataset.start = starts[key];
          b.innerHTML = `<span class="ch-name">${{label}}</span><span class="ch-time">${{fmt(starts[key])}}</span>`;
          b.addEventListener('click', () => {{
            audio.currentTime = starts[key];
            audio.play().catch(() => {{}});
          }});
          chWrap.appendChild(b);
        }});

        // Render archive active state
        document.querySelectorAll('.ep-chip').forEach((c) => {{
          c.classList.toggle('active', c.dataset.date === ep.date);
        }});

        // Render stories
        const storiesEl = document.getElementById('stories');
        storiesEl.innerHTML = '';
        (ep.sections || []).forEach((sec) => {{
          const box = document.createElement('div');
          box.className = 'region-card';
          const itemsHtml = (sec.items || []).map((it) => {{
            const link = it.source_url
              ? `<a class="story-src" href="${{it.source_url}}" target="_blank" rel="noopener">[${{it.source_media || 'Source'}} ↗]</a>`
              : '';
            return `<li>${{it.headline}}${{link}}</li>`;
          }}).join('');
          box.innerHTML = `<div class="region-head"><span>${{sec.heading}}</span></div><ol class="story-list">${{itemsHtml}}</ol>`;
          storiesEl.appendChild(box);
        }});

        if ('mediaSession' in navigator) {{
          navigator.mediaSession.metadata = new MediaMetadata({{
            title: ep.title,
            artist: '{show_title}',
            album: '每日速报 Daily Newsletter',
            artwork: [{{ src: new URL('./cover.jpg', window.location.href).href, sizes: '1400x1400', type: 'image/jpeg' }}],
          }});
        }}
        if (autoplay) audio.play().catch(() => {{}});
      }}

      playBtn.addEventListener('click', () => {{
        if (audio.paused) audio.play().catch(() => {{}});
        else audio.pause();
      }});
      document.getElementById('backBtn').addEventListener('click', () => {{
        audio.currentTime = Math.max(0, audio.currentTime - 15);
      }});
      document.getElementById('fwdBtn').addEventListener('click', () => {{
        audio.currentTime = Math.min(audio.duration || 0, audio.currentTime + 15);
      }});
      speedBtn.addEventListener('click', () => {{
        speedIdx = (speedIdx + 1) % SPEEDS.length;
        audio.playbackRate = SPEEDS[speedIdx];
        speedBtn.textContent = SPEEDS[speedIdx].toFixed(2).replace(/0$/, '') + 'x';
      }});

      audio.addEventListener('play', () => (playBtn.textContent = '⏸'));
      audio.addEventListener('pause', () => (playBtn.textContent = '▶'));
      audio.addEventListener('loadedmetadata', () => {{
        if (audio.duration && isFinite(audio.duration)) {{
          seekBar.max = audio.duration;
          durTime.textContent = fmt(audio.duration);
        }}
      }});
      audio.addEventListener('timeupdate', () => {{
        curTime.textContent = fmt(audio.currentTime);
        if (audio.duration && isFinite(audio.duration)) {{
          seekBar.max = audio.duration;
          seekBar.value = audio.currentTime;
        }}
        // Highlight current chapter
        const btns = Array.from(document.querySelectorAll('.ch-btn'));
        let activeBtn = btns[0];
        for (const b of btns) {{
          if (audio.currentTime >= parseFloat(b.dataset.start)) activeBtn = b;
        }}
        btns.forEach((b) => b.classList.toggle('active', b === activeBtn));
      }});
      seekBar.addEventListener('input', () => {{
        audio.currentTime = parseFloat(seekBar.value);
      }});

      const res = await fetch('./episodes.json', {{ cache: 'no-store' }});
      episodes = await res.json();
      const archiveEl = document.getElementById('archive');
      episodes.forEach((ep) => {{
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'ep-chip';
        chip.dataset.date = ep.date;
        chip.textContent = `${{ep.date}} (${{ep.weekday_en.slice(0, 3)}})`;
        chip.addEventListener('click', () => loadEpisode(ep, false));
        archiveEl.appendChild(chip);
      }});

      const params = new URLSearchParams(window.location.search);
      const requested = params.get('ep');
      const initial = episodes.find((e) => e.date === requested) || episodes[0];
      if (initial) loadEpisode(initial, false);
    }})();
  </script>
</body>
</html>
"""


def publish_episode(
    date_str: str,
    mp3_path: Path,
    briefing_md: Path | None,
    docs_dir: Path,
    base_url: str,
    config: dict[str, Any],
    keep_days: int | None = None,
) -> dict[str, Any]:
    if not mp3_path.exists():
        raise FileNotFoundError(f"MP3 file not found: {mp3_path}")

    episodes_dir = docs_dir / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)

    mp3_filename = f"subao-{date_str}.mp3"
    dest_mp3 = episodes_dir / mp3_filename
    if mp3_path.resolve() != dest_mp3.resolve():
        shutil.copy2(mp3_path, dest_mp3)

    file_size = dest_mp3.stat().st_size
    duration_sec = round(probe_duration(dest_mp3), 2)

    meta_path = mp3_path.with_suffix(".meta.json")
    chapter_starts: dict[str, float] = {"global": 0.0}
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if isinstance(meta.get("chapter_starts_sec"), dict):
            chapter_starts = meta["chapter_starts_sec"]

    sections_out: list[dict[str, Any]] = []
    if briefing_md and briefing_md.exists():
        parsed = parse_briefing(briefing_md.read_text(encoding="utf-8"))
        for sec in parsed["sections"]:
            sections_out.append(
                {
                    "heading": sec["raw_heading"],
                    "items": [
                        {
                            "headline": it["headline"],
                            "source_media": it.get("source_media"),
                            "source_url": it.get("source_url"),
                        }
                        for it in sec["items"]
                    ],
                }
            )

    d_obj = dt.date.fromisoformat(date_str)
    weekday_en = WEEKDAYS_EN[d_obj.weekday()]
    weekday_zh = WEEKDAYS_ZH[d_obj.weekday()]
    pub_dt = dt.datetime(d_obj.year, d_obj.month, d_obj.day, 21, 0, 0, tzinfo=ZoneInfo("Europe/London"))

    ep_record = {
        "date": date_str,
        "weekday_en": weekday_en,
        "weekday_zh": weekday_zh,
        "title": f"速报 {date_str} ({weekday_en}) — World, UK, China & Kuching",
        "mp3_filename": mp3_filename,
        "file_size_bytes": file_size,
        "duration_sec": duration_sec,
        "pub_date_rfc2822": email.utils.format_datetime(pub_dt.astimezone(dt.timezone.utc)),
        "chapter_starts_sec": chapter_starts,
        "sections": sections_out,
    }

    ledger_path = docs_dir / "episodes.json"
    if ledger_path.exists():
        episodes = json.loads(ledger_path.read_text(encoding="utf-8"))
    else:
        episodes = []

    episodes = [e for e in episodes if e.get("date") != date_str]
    episodes.append(ep_record)
    episodes.sort(key=lambda e: e["date"], reverse=True)

    # Rolling 14-day retention cleanup: keep only latest 2 weeks
    site_cfg = config.get("podcast_site", {})
    retention_days = keep_days if keep_days is not None else int(site_cfg.get("retention_days", 14))
    pruned_files: list[str] = []
    if retention_days > 0 and episodes:
        newest_date = dt.date.fromisoformat(episodes[0]["date"])
        cutoff_date = newest_date - dt.timedelta(days=retention_days - 1)
        kept: list[dict[str, Any]] = []
        for ep in episodes:
            try:
                ep_d = dt.date.fromisoformat(ep["date"])
            except Exception:
                continue
            if ep_d >= cutoff_date and len(kept) < retention_days:
                kept.append(ep)
        episodes = kept
        kept_filenames = {e["mp3_filename"] for e in episodes}
        for mp3_file in sorted(episodes_dir.glob("*.mp3")):
            if mp3_file.name not in kept_filenames:
                mp3_file.unlink(missing_ok=True)
                pruned_files.append(mp3_file.name)

    ledger_path.write_text(json.dumps(episodes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    rss_xml = build_rss_xml(episodes, base_url, site_cfg)
    (docs_dir / "feed.xml").write_text(rss_xml, encoding="utf-8")
    (docs_dir / "index.html").write_text(build_web_player_html(site_cfg), encoding="utf-8")
    (docs_dir / ".nojekyll").write_text("", encoding="utf-8")

    return {
        "ok": True,
        "date": date_str,
        "episode_count": len(episodes),
        "retention_days": retention_days,
        "pruned_mp3_files": pruned_files,
        "player_url": f"{base_url}/",
        "rss_url": f"{base_url}/feed.xml",
        "mp3_url": f"{base_url}/episodes/{mp3_filename}",
        "duration_sec": duration_sec,
        "chapter_starts_sec": chapter_starts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish MP3 episode to static podcast RSS + Web Player (`docs/`).")
    parser.add_argument("--date", required=True, help="Date YYYY-MM-DD")
    parser.add_argument("--mp3", type=Path, required=True, help="Path to final MP3 file")
    parser.add_argument("--briefing", type=Path, default=None, help="Path to 速报-YYYY-MM-DD.md")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "docs",
        help="Output static site folder (default: docs/)",
    )
    parser.add_argument("--base-url", default=None, help="Public HTTPS base URL (e.g. https://user.github.io/daily-newsletter)")
    parser.add_argument("--keep-days", type=int, default=None, help="Rolling retention window in days (default: 14 from config)")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "config" / "sources.json",
    )
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    base_url = resolve_base_url(args.base_url, config)
    report = publish_episode(args.date, args.mp3, args.briefing, args.docs_dir, base_url, config, keep_days=args.keep_days)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
