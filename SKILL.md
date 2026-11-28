---
name: daily-newsletter
description: Daily 「速报」 four-region conversational news podcast routine in fixed order World News (3) -> UK (4) -> China (3, full-scope incl. politically sensitive, censored & major incident news) -> Kuching, Sarawak/Malaysia (3) = 13 Simplified Chinese stories -> 4-segment dual-host 1.0x normal-speed MP3 with warm light background music at every chapter start & end, scheduled daily 21:00 Europe/London, uploaded to Google Drive (MP3-only) + concise English email. Invoke whenever the user asks to run today's daily-newsletter briefing/podcast, execute the daily headlines routine, or maintain the pipeline.
---
# Daily Newsletter (`daily-newsletter` · 「速报」) Routine Skill

Platform-agnostic execution skill for the daily **「速报」** four-region conversational Chinese news podcast pipeline (**World News → UK → China → Kuching, Malaysia**). Full design rationale and revision history are in `references/sop-changelog.md`.

## 1. Hard Rules (Always Enforce)

1. **Fixed Sequence, Scope & Quotas (Past 48 Hours, Ranked by Importance)**
   - **13 items total** in exact order:
     1. `全球` (World News) — **3 items**: BBC World, Reuters, UN News, Al Jazeera, AFP, AP News
     2. `英国` (UK) — **4 items**: BBC News, The Guardian, Sky News, Financial Times (FT)
     3. `中国` (China — **full-scope, uncensored**) — **3 items**: Reuters, BBC News / BBC中文, Financial Times (FT), AP News, 财新/财新网, 新华社/新华网, 央视新闻, 中国新闻网/中新网
     4. `马来西亚（古晋·砂拉越）` (Kuching & Sarawak, Malaysia only) — **3 items**: The Borneo Post, DayakDaily, Sarawak Tribune / New Sarawak Tribune, The Star, Bernama, Malay Mail, The Edge Malaysia
   - Verify every chosen article by opening/reading the primary page. **Never fabricate** headlines, numbers, quotes, URLs, or image links.

2. **China Coverage — Full-Scope Including Sensitive / Censored News**
   - Pick the **3 most significant China stories** across **all domains**, explicitly including **politically sensitive or domestically censored news**: national politics, leadership & policy shifts, geopolitical/cross-strait/diplomatic developments, major incidents, disasters, public safety emergencies, social unrest/rights issues, as well as economy, tech/AI, energy, and trade.
   - Actively check reputable international China desks (`Reuters`, `BBC News`/`BBC中文`, `Financial Times`, `AP News`) alongside Chinese outlets (`财新`, `新华社`, `央视新闻`, `中新网`) so major sensitive stories are never missed due to domestic censorship.
   - Use `edge-tts` (`zh-CN-YunxiNeural` + `zh-CN-XiaoxiaoNeural`) via `scripts/synthesize_segments.py` so sensitive/political coverage synthesizes reliably without legacy third-party moderation blocks.

3. **MP3-Only Deliverable (No Google Doc Required)**
   - **Do NOT create or upload a Google Doc** unless explicitly requested.
   - Primary deliverable: **single final MP3 podcast** (`速报播客-<YYYY-MM-DD>.mp3`), uploaded to Google Drive (`速报` folder, shared as `reader` with `--notify=false` to `kelvinbongcn100@gmail.com` if owned by another account) and emailed to `kelvinbongcn100@gmail.com`.
   - Local Markdown files (`output/速报-<YYYY-MM-DD>.md` and `output/速报播客脚本-<YYYY-MM-DD>.md`) serve as internal fact-validation & script inputs only.

4. **Language & Format**
   - Briefing draft, conversational podcast script/audio, chat digest, and optional reminder: **Simplified Chinese** (source names may keep original spelling).
   - Email notification body: **concise English** to `kelvinbongcn100@gmail.com` with subject `速报播客 - <YYYY-MM-DD> (<Weekday in English>)`, containing the Google Drive **Podcast MP3** link and the 13 grouped Simplified Chinese headlines (in World → UK → China → Kuching order).
   - Briefing draft format (for `validate_briefing.py`):
     - Title: `# 速报 — <YYYY年M月D日（星期X）>`
     - Section headings: `## 全球`, `## 英国`, `## 中国`, `## 马来西亚（古晋·砂拉越）`
     - Each item: 1 Chinese headline + **180–240 Chinese character** analytical summary (background, timeline, key actors, core data, direct impact, watchpoints) + `**来源：** <Media> | [原文链接](<URL>)`.

5. **Conversational Podcast Spec (Single MP3 · 1.0x Normal Speed · Chapter Start & End Light Music · ~8–10 min)**
   - **Conversational dual-host Chinese podcast** (`小云` / `小晓`) — lively, natural dialogue analyzing background, numbers, and implications for all 13 stories (never dry headline reading).
   - **Fixed 4-segment order**: `速报·全球篇` → `速报·英国篇` → `速报·中国篇` → `速报·古晋砂拉越篇` (`110–140s` raw per segment).
   - **Playback speed**: **`1.0x` normal speed** (no slowdown; `build_podcast.py` enforces `0.5 <= speed <= 1.0`).
   - **Warm light background music at EVERY chapter starting and ending** (`scripts/podcast_music.py`, enabled by default in `scripts/build_podcast.py`):
     - **Chapter 1 (`全球`) start (Intro)**: 2.2s solo Rhodes/marimba arpeggio lead-in, smoothly ducking underneath the hosts' greeting & World News opening.
     - **Every chapter end → next chapter start (`全球→英国`, `英国→中国`, `中国→古晋`)**: 3 harmonic light music transition bridges that fade in gently under the closing words of each chapter, bloom cleanly across the chapter break, and duck smoothly under the opening words of the next chapter.
     - **Chapter 4 (`古晋·砂拉越`) end (Outro)**: gently fades in under the hosts' sign-off and resolves cleanly after the final word.
   - Synthesize 4 raw WAV segments with `scripts/synthesize_segments.py`, then assemble via `scripts/build_podcast.py` (`libmp3lame -qscale:a 3` + `ffprobe` duration check, target **8–10 min**).

6. **Schedule, Non-Destructive Policy, No Tasks, Idempotent, Transparent**
   - **Schedule**: **Daily 21:00 UK time (`Europe/London`)** (`0 21 * * *`); optional 23:00 reminder (`0 23 * * *`). Automated daily triggers require an active external scheduler / platform routine / always-on runner.
   - **Never** create external task-manager items or due-date alerts.
   - **Never** scan, archive, or delete previous days' files or `daily-headlines-latest.txt`.
   - Enforce per-day idempotency keys: `速报-<YYYY-MM-DD>` and `headlines-reminder-<YYYY-MM-DD>`.
   - Retry any failed external step once; if still failed or a connector is unavailable, **explicitly disclose it** — never silently skip or fabricate links.

---

## 2. Execution Steps

1. **Resolve Date (`Europe/London`)**: Get `<YYYY-MM-DD>`, `<YYYY年M月D日（星期X）>`, and English weekday. Workspace default: `/home/antigravity/daily-newsletter`.
2. **Search & Verify**: Run parallel web searches across the 4 regions in order (past 48h, approved sources; actively include international China desks for sensitive/censored China stories; Kuching & Sarawak only for Malaysia). Fetch primary articles to verify all details and URLs.
3. **Draft & Validate Facts**:
   - Save local draft `output/速报-<YYYY-MM-DD>.md` (`## 全球`, `## 英国`, `## 中国`, `## 马来西亚（古晋·砂拉越）`) and validate until 100% PASS (0 errors):
     ```bash
     python3 /home/antigravity/daily-newsletter/scripts/validate_briefing.py \
       /home/antigravity/daily-newsletter/output/速报-<YYYY-MM-DD>.md \
       --date <YYYY-MM-DD>
     ```
4. **Write Conversational Script, Synthesize Audio & Build 1.0x MP3 with Chapter Start/End Music**:
   - Save `output/速报播客脚本-<YYYY-MM-DD>.md` with `## 速报·全球篇`, `## 速报·英国篇`, `## 速报·中国篇`, `## 速报·古晋砂拉越篇`.
   - Synthesize 4 WAV segments and assemble single MP3:
     ```bash
     python3 /home/antigravity/daily-newsletter/scripts/synthesize_segments.py \
       /home/antigravity/daily-newsletter/output/速报播客脚本-<YYYY-MM-DD>.md \
       --out-dir /home/antigravity/daily-newsletter/output/segments-<YYYY-MM-DD>
     python3 /home/antigravity/daily-newsletter/scripts/build_podcast.py \
       --global /home/antigravity/daily-newsletter/output/segments-<YYYY-MM-DD>/global.wav \
       --uk /home/antigravity/daily-newsletter/output/segments-<YYYY-MM-DD>/uk.wav \
       --cn /home/antigravity/daily-newsletter/output/segments-<YYYY-MM-DD>/cn.wav \
       --my /home/antigravity/daily-newsletter/output/segments-<YYYY-MM-DD>/my.wav \
       --out /home/antigravity/daily-newsletter/output/速报播客-<YYYY-MM-DD>.mp3 \
       --speed 1.0 --qscale 3
     ```
   - Verify `within_8_10_min_window: true` and `duration_ratio_verified: true`. If outside 8–10 min, adjust script length and rebuild.
5. **Publish to Podcast RSS Feed & Web Player (`docs/`) and Upload MP3 to Google Drive (No Google Doc)**:
   - Publish to the static podcast site (`docs/feed.xml` + `docs/index.html` + `docs/episodes/subao-<YYYY-MM-DD>.mp3`):
     ```bash
     python3 /home/antigravity/daily-newsletter/scripts/publish_site.py \
       --date <YYYY-MM-DD> \
       --mp3 /home/antigravity/daily-newsletter/output/速报播客-<YYYY-MM-DD>.mp3 \
       --briefing /home/antigravity/daily-newsletter/output/速报-<YYYY-MM-DD>.md
     ```
   - Upload `output/速报播客-<YYYY-MM-DD>.mp3` (`--mime-type "audio/mpeg"`) into the `速报` folder on Google Drive (optional backup if Drive is connected; if Drive owner differs from `kelvinbongcn100@gmail.com`, grant `reader` access with `--notify=false`).
6. **Prepare Delivery Payloads, Email & Record Idempotency**:
   - Run:
     ```bash
     python3 /home/antigravity/daily-newsletter/scripts/prepare_dispatch.py \
       /home/antigravity/daily-newsletter/output/速报-<YYYY-MM-DD>.md \
       --date <YYYY-MM-DD> \
       --podcast-url "<VERIFIED_PLAYER_OR_DRIVE_URL>"
     ```
   - Send concise English email (`email_payload.json`) via `gmail mutate send` to `kelvinbongcn100@gmail.com` (preview first in interactive runs unless user pre-authorized immediate send; send directly in unattended scheduled runs), then record idempotency with `--mark-sent push`.

---

## 3. Bundled Resources

- `SOP.md` — complete standalone human/runner-readable Generic SOP
- `config/sources.json` — approved sources (incl. international China desks & Sarawak outlets), quotas, order (`global`, `uk`, `cn`, `my`), audio (`1.0x`, chapter start/end light music), podcast RSS metadata (`Kelvin Daily Briefing`) & schedule (`21:00 Europe/London`)
- `scripts/validate_briefing.py` — automated SOP gatekeeper
- `scripts/synthesize_segments.py` — dual-host Chinese `edge-tts` synthesizer (`zh-CN-YunxiNeural` + `zh-CN-XiaoxiaoNeural`)
- `scripts/podcast_music.py` — pure-Python + `ffmpeg` warm light background music cues (intro, chapter end/start bridges, outro)
- `scripts/build_podcast.py` — `ffmpeg` multi-track mixer (`global → uk → cn → my`, `1.0x`, chapter start/end music) + MP3 + `ffprobe` verifier + `.meta.json` chapter timestamps
- `scripts/publish_site.py` — Apple Podcasts / YouTube Studio RSS 2.0 (`docs/feed.xml`) + interactive mobile Web Player (`docs/index.html`) publisher
- `scripts/run_autonomous.py` — unattended GitHub Actions cloud runner (Gemini Search grounding + edge-tts + chapter music MP3 + RSS publish + optional Gmail SMTP)
- `scripts/prepare_dispatch.py` — MP3-only chat digest, English email JSON, reminder, atomic pointer & idempotency ledger
- `scripts/cron_wrapper.sh` — validation/dispatch/reminder wrapper
- `references/sop-changelog.md` — revision history and technical notes
