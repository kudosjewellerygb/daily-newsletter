# Daily Newsletter (`daily-newsletter` · 「速报」) Four-Region News & Podcast Pipeline — Final Generic SOP

**Purpose:** Single source of truth for any AI agent or automated runner executing the daily **「速报」** (`daily-newsletter`) four-region conversational news podcast routine. Platform-agnostic, self-contained, and free of vendor lock-in.

---

## 1. Quick-Reference Spec

| Parameter | Value |
|---|---|
| **Skill / Pipeline Name** | `daily-newsletter` |
| **Schedule** | Daily **21:00 (9:00 PM)** generate & deliver (`0 21 * * *`, `Europe/London`); optional **23:00** listening reminder (`0 23 * * *`) |
| **Freshness Window** | Past **48 hours** only, ranked by importance |
| **Fixed Region Sequence & Quotas** | **13 items total** in exact order: **1. World News (`全球`) 3 → 2. UK (`英国`) 4 → 3. China (`中国`) 3 → 4. Kuching, Malaysia (`马来西亚·古晋砂拉越`) 3** |
| **China Editorial Scope** | **Full-scope, uncensored** — explicitly includes politically sensitive or domestically censored news (national politics, leadership, policy/strategy, geopolitics, major incidents, disasters, social/rights events) alongside economy & tech |
| **Malaysia Editorial Scope** | **Strictly Kuching & Sarawak, Malaysia news only** |
| **Briefing & Script Language** | Simplified Chinese (source media names may keep original spelling) |
| **Summary Length (Internal Fact Draft)** | **180–240 Chinese characters** (~200 chars) per item |
| **Briefing Title** | `# 速报 — <YYYY年M月D日（星期X）>` |
| **Local Draft & Script Files** | `速报-<YYYY-MM-DD>.md` & `速报播客脚本-<YYYY-MM-DD>.md` (internal validation/synthesis inputs; **no Google Doc upload required**) |
| **Primary Deliverable** | **Single MP3 file only** — `速报播客-<YYYY-MM-DD>.mp3` (`libmp3lame`, VBR `-qscale:a 3`) uploaded to Google Drive (`速报` folder) |
| **Latest Pointer File** | `daily-headlines-latest.txt` (single line: latest Podcast MP3 URL or local path; **never delete**) |
| **Podcast Style** | **Dual-host conversational Chinese podcast** (`小云` / `小晓`) discussing background, numbers, and implications in lively dialogue — never dry headline reading |
| **Podcast Segment Order** | Fixed 4-segment sequence: **`速报·全球篇` → `速报·英国篇` → `速报·中国篇` → `速报·古晋砂拉越篇`** |
| **Podcast Speed & Duration** | **`1.0x` normal speed** (no slowdown); ~110–140s raw/segment → **~8–10 minutes** final MP3 |
| **Background Music** | **Warm light background music at every chapter starting and ending**: intro bed for Chapter 1 (World), smooth chapter-end/chapter-start transition bridges between every chapter (`World→UK`, `UK→China`, `China→Kuching`), and resolving outro bed at the close of Chapter 4 (Kuching) |
| **Email Recipient & Format** | `kelvinbongcn100@gmail.com` — concise **English** body with Google Drive MP3 link + 13 grouped Simplified Chinese headlines |
| **Email Subject** | `速报播客 - <YYYY-MM-DD> (<Weekday in English>)` |
| **Idempotency Keys** | Daily delivery: `速报-<YYYY-MM-DD>` · Optional 23:00 reminder: `headlines-reminder-<YYYY-MM-DD>` |

> **Scheduling Note:** Automated daily execution at `21:00 Europe/London` requires an active external scheduler (e.g., platform Scheduled Tasks / Routines, always-on server `cron`, or cloud runner). In paused-VM chat sessions without an external trigger, run via a platform automation or on-demand prompt invoking `daily-newsletter`.

---

## 2. Hard Rules (MUST / NEVER)

### 2.1 No Fabrication — Verify Every Source
- **MUST** select only real, genuinely significant events published within the past 48 hours.
- **MUST** open/fetch primary articles to verify exact facts, figures, names, dates, and working URLs.
- **NEVER** invent headlines, statistics, quotes, URLs, or image links.

### 2.2 China Full-Scope & Sensitive/Uncensored Coverage
- **MUST** select the **3 most significant China stories** across **all domains**, explicitly including **politically sensitive news or major incidents that may be censored or downplayed in mainland China** (national politics, leadership moves, policy/strategy shifts, cross-strait/geopolitical flashpoints, major accidents/disasters, public health/safety crises, social unrest, human rights/censorship, as well as major economic, energy, and AI/tech developments).
- **MUST** check reputable international China desks (**Reuters, BBC News / BBC中文, Financial Times, AP News**) alongside Chinese outlets (**财新, 新华社, 央视新闻, 中新网**) so sensitive or censored events are accurately verified from primary reporting.
- **TTS Engine Rule:** Use a neutral, non-censoring neural TTS engine such as **`edge-tts`** (`zh-CN-YunxiNeural` + `zh-CN-XiaoxiaoNeural`) so sensitive China stories synthesize cleanly without moderation errors. If a TTS call fails transiently, retry up to 3 times; if a specific third-party TTS service blocks a line, switch TTS engine or rephrase neutrally rather than dropping a major story.

### 2.3 Kuching & Sarawak Scope (Malaysia Chapter)
- **MUST** restrict all 3 Malaysia stories strictly to **Kuching and Sarawak, Malaysia** (local infrastructure, Sarawak state policy/economy, Kuching city news, local energy/tech/community developments, Borneo/Sarawak major events).
- **NEVER** pad the chapter with unrelated West Malaysia / Kuala Lumpur stories unless they have a direct, concrete impact on Kuching or Sarawak.

### 2.4 In-Depth Summaries (180–240 Chinese Characters Each)
Every item in the internal validation draft **MUST** include:
1. One Simplified Chinese headline
2. A **180–240 character** Simplified Chinese analytical summary covering background, timeline, key people/institutions, core numbers, direct impact, and watchpoints
3. Source media name + verified clickable article URL (`**来源：** <Media> | [原文链接](<URL>)`)

### 2.5 MP3-Only Deliverable (No Google Doc Required)
- **Do NOT** create or upload a Google Doc unless explicitly requested by the user.
- Upload only the final **MP3** (`速报播客-<YYYY-MM-DD>.mp3`) to Google Drive (`速报` folder, sharing `reader` access with `--notify=false` to `kelvinbongcn100@gmail.com` if owned by a different Google account).

### 2.6 Conversational Podcast, 1.0x Speed & Chapter Start/End Light Music
- **Conversational Style:** Two hosts (`小云` / `小晓`) engage in natural, insightful Chinese back-and-forth conversation covering every single story's context, numbers, and implications — never monotonous headline-reading.
- **Playback Speed:** Default **`1.0x` normal speed** (no `atempo=0.95` slowdown). Never speed audio above `1.0x`. Always verify final MP3 duration via `ffprobe` targeting **~8–10 minutes** total.
- **Light Background Music at Every Chapter Start & End:**
  - **Chapter 1 (World News) Start:** Warm light intro bed (~2.2s solo Rhodes/marimba arpeggio lead-in, ducking smoothly under the hosts' welcome and fading out).
  - **Every Chapter End → Next Chapter Start (`World → UK`, `UK → China`, `China → Kuching`):** Subtle harmonic light-music bridge cues that gently fade in under the closing words of the ending chapter, bloom across the ~2.15s chapter transition break, and duck smoothly under the opening words of the next chapter.
  - **Chapter 4 (Kuching) End:** Warm resolving outro bed fading in under the hosts' sign-off and resolving cleanly after the final word.

### 2.7 No Task-Manager Alerts & Non-Destructive File Policy
- **NEVER** create reading tasks, to-do items, or due-date alerts in any external task manager.
- **NEVER** scan, archive, or delete previous days' drafts, scripts, podcast MP3s, cloud uploads, or `daily-headlines-latest.txt`. Old files are cleaned up manually by the user.

### 2.8 Idempotency & Explicit Failure Disclosure
- Send at most one daily delivery (`速报-<YYYY-MM-DD>`) and one optional 23:00 reminder (`headlines-reminder-<YYYY-MM-DD>`) per calendar day.
- If any external step (TTS, cloud upload, email) fails, retry once. If it still fails — or if a connector/tool is unavailable — explicitly disclose which step was skipped/failed and why. Never fail silently or insert placeholder links.

---

## 3. Approved News Sources & Quotas (Fixed Sequence)

| Order | Region Heading | Segment Title | Quota | Approved Whitelist Sources | Special Scope Rule |
|---:|---|---|---:|---|---|
| **1** | `全球` (World News) | `速报·全球篇` | **3** | BBC World, Reuters, UN News, Al Jazeera, AFP, AP News | Top global stories |
| **2** | `英国` (UK) | `速报·英国篇` | **4** | BBC News, The Guardian, Sky News, Financial Times (FT) | Top UK stories |
| **3** | `中国` (China) | `速报·中国篇` | **3** | Reuters, BBC News / BBC中文, Financial Times (FT), AP News, 财新, 新华社, 央视新闻, 中国新闻网 | **Full-scope uncensored** (incl. sensitive political & major incident news) |
| **4** | `马来西亚（古晋·砂拉越）` (Kuching, Malaysia) | `速报·古晋砂拉越篇` | **3** | The Borneo Post, DayakDaily, Sarawak Tribune, The Star, Bernama, Malay Mail, The Edge Malaysia | **Kuching & Sarawak only** |

---

## 4. Exact Output Formats

### 4.1 Internal Validation Draft (`output/速报-<YYYY-MM-DD>.md`)
```markdown
# 速报 — <YYYY年M月D日（星期X）>

## 全球

### 1. <简体中文标题>
<180–240字简体中文深度简介：背景、时间线、关键人物/机构、核心数据、直接影响与后续看点。>
**来源：** <Media> | [原文链接](https://verified-article-url)

... (全球 3 → 英国 4 → 中国 3 → 马来西亚（古晋·砂拉越） 3 = 13 items total)
```
*(Optional: up to 1 verified real image URL per region formatted as `![简短中文说明](https://...)` directly beneath the region heading; omit if unavailable.)*

### 4.2 Conversational Podcast Script (`output/速报播客脚本-<YYYY-MM-DD>.md`)
- Two hosts (`**小云：**` / `**小晓：**`) in natural conversational Chinese discussing all 13 stories in depth.
- Split into 4 clearly labeled chapters in exact fixed order:
  1. `## 速报·全球篇` (~115–135s raw) — includes opening welcome & World News
  2. `## 速报·英国篇` (~125–140s raw)
  3. `## 速报·中国篇` (~115–130s raw, full-scope incl. sensitive/major incidents)
  4. `## 速报·古晋砂拉越篇` (~115–130s raw) — Kuching & Sarawak news + closing sign-off

### 4.3 Email Notification (to `kelvinbongcn100@gmail.com`)
- **Subject:** `速报播客 - <YYYY-MM-DD> (<Weekday in English>)`
- **Body (concise English):**
  - Brief intro noting conversational four-region Chinese podcast (**World → UK → China → Kuching**, ~8–10 min, `1.0x` normal speed, light chapter music, MP3)
  - Verified Google Drive **Podcast MP3** link
  - Grouped list of the **13 Simplified Chinese headlines** in exact order (`[全球]`, `[英国]`, `[中国]`, `[马来西亚（古晋·砂拉越）]`)
- **Confirmation Policy:** In interactive chat runs, preview before sending unless the user pre-authorized immediate sending; in unattended 21:00 scheduled runs, send directly.

### 4.4 Optional 23:00 Listening Reminder
- Read the single line from `daily-headlines-latest.txt` (never delete it).
- Send one short Simplified Chinese reminder with the Podcast MP3 link using idempotency key `headlines-reminder-<YYYY-MM-DD>`.
- If `daily-headlines-latest.txt` is missing or empty, explicitly report the missing pointer — never fabricate a link.

---

## 5. Step-by-Step Execution Workflow

1. **Resolve Date (`Europe/London`):** Determine `<YYYY-MM-DD>`, `<YYYY年M月D日（星期X）>`, and English weekday.
2. **Parallel News Retrieval (48h Window):** Search all 4 regions in parallel using approved sources:
   - World (3), UK (4), China (3 — actively check international China desks for sensitive/censored stories + Chinese outlets), Kuching & Sarawak (3).
3. **Primary Verification:** Open/fetch each chosen article to confirm exact facts, figures, dates, and working URLs.
4. **Draft & Validate Facts:**
   - Write `output/速报-<YYYY-MM-DD>.md` in exact order (`全球` → `英国` → `中国` → `马来西亚（古晋·砂拉越）`).
   - Run `scripts/validate_briefing.py` until 100% PASS (13 items `3/4/3/3`, every summary strictly 180–240 chars, valid URLs).
5. **Write Conversational Podcast Script & Build MP3:**
   - Write `output/速报播客脚本-<YYYY-MM-DD>.md` (4 chapters in exact order `global → uk → cn → my`).
   - Synthesize dual-host segments via `scripts/synthesize_segments.py` (`edge-tts`: `zh-CN-YunxiNeural` + `zh-CN-XiaoxiaoNeural`).
   - Mix & encode single MP3 via `scripts/build_podcast.py` (`global → uk → cn → my`, `1.0x` normal speed, warm light music cues at every chapter start and end, `libmp3lame -qscale:a 3`) and verify ~8–10 min duration with `ffprobe`.
6. **Upload MP3 to Google Drive (No Google Doc):**
   - Upload `output/速报播客-<YYYY-MM-DD>.mp3` (`audio/mpeg`) into the `速报` folder on Google Drive; share `reader` (`--notify=false`) with `kelvinbongcn100@gmail.com` if owned by another account.
7. **Update Pointer, Deliver & Record Idempotency:**
   - Run `scripts/prepare_dispatch.py` to atomically update `daily-headlines-latest.txt` with the verified Drive MP3 URL and generate chat/email payloads.
   - Send the concise English email to `kelvinbongcn100@gmail.com` and record idempotency (`--mark-sent push`).
   - Output the grouped 13-headline Simplified Chinese digest + MP3 link (explicitly disclosing any failed/unavailable step).
8. **Stop Cleanly:** Never delete old files and never create external task-manager reminders.

---

## 6. Pre-Delivery Verification Checklist

- [ ] **Exact Order & Quotas:** 13 items — **World (`全球`) 3 → UK (`英国`) 4 → China (`中国`) 3 → Kuching (`马来西亚·古晋砂拉越`) 3**; all within past 48 hours
- [ ] **China Uncensored Scope:** Most significant China stories selected without self-censorship (politically sensitive / major incidents included when top news), verified from reputable primary sources
- [ ] **Kuching Focus:** All 3 Malaysia stories strictly relevant to Kuching & Sarawak
- [ ] **Language & Depth:** Simplified Chinese throughout briefing & podcast; every draft summary strictly 180–240 chars; concise English email
- [ ] **Accuracy:** Zero fabricated facts, figures, URLs, or images
- [ ] **Conversational Audio & Music:** Dual-host Chinese dialogue in fixed order (`World → UK → China → Kuching`), **`1.0x` normal speed**, light background music at **every chapter start & end**, verified ~8–10 min single MP3
- [ ] **MP3-Only & Pointer:** Single MP3 uploaded to Google Drive (no Google Doc created); `daily-headlines-latest.txt` updated atomically and preserved
- [ ] **Clean Scope & Transparency:** Daily 21:00 `Europe/London` schedule; zero task-manager items created; zero old files deleted; any unavailable connector explicitly disclosed
