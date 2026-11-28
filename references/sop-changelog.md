# Daily Newsletter (「速报」) Pipeline — Design Rationale & Revision History

## 1. Verified Technical Notes (Preserve Across All Environments)

1. **TTS Engine Choice & Uncensored Full-Scope China Coverage**
   - Historical failure (2026-11-06): A legacy mainland Chinese cloud TTS engine rejected political/leadership segments 4 consecutive times with moderation errors, prompting a temporary non-political restriction in early SOP versions.
   - Resolution (2026-11-27 / 2026-11-28): Migrated dual-host synthesis to `edge-tts` (`zh-CN-YunxiNeural` + `zh-CN-XiaoxiaoNeural`) via `scripts/synthesize_segments.py`, permanently removed the non-political restriction, and expanded approved China sources to include reputable international China desks (`Reuters`, `BBC News`/`BBC中文`, `Financial Times`, `AP News`) alongside Chinese outlets (`财新`, `新华社`, `央视新闻`, `中新网`) so politically sensitive, censored, or major incident stories are accurately reported and verified.

2. **Audio Speed & Chapter Music Mixing**
   - Default playback speed is **`1.0x` normal speed** (no `atempo=0.95` slowdown). `scripts/build_podcast.py` still enforces `0.5 <= speed <= 1.0` to prevent accidental reciprocal speedup bugs (`1/0.95 ≈ 1.053`) if a slower tempo is ever explicitly requested.
   - `scripts/podcast_music.py` generates warm, royalty-free Rhodes/marimba/pad light background music cues at **every chapter start and end**: intro lead-in for Chapter 1 (World), 3 smooth chapter-end/chapter-start transition bridges (World→UK, UK→China, China→Kuching), and a resolving outro bed at the close of Chapter 4 (Kuching).

3. **Durable Storage & Email Delivery**
   - Always synthesize audio locally, assemble the single final MP3 (`libmp3lame -qscale:a 3`), and upload it to Google Drive (`速报` folder) before emailing the durable link to `kelvinbongcn100@gmail.com`. No Google Doc is required.

---

## 2. Parameter Evolution Timeline

- **2026-10-27 – 2026-11-08**: Iterated from 09:00 WAV briefing to 21:00 `Europe/London` 13-item MP3 pipeline with 180–240 char summaries, non-destructive file policy, zero task-manager alerts, and concise English email to `kelvinbongcn100@gmail.com`.
- **2026-11-27**:
  - Switched to **MP3-only deliverable** (removed Google Doc requirement).
  - Raised speed `0.95x → 1.0x` normal speed.
  - Added warm light background music cues (`scripts/podcast_music.py`).
  - Scoped Malaysia strictly to **Kuching & Sarawak, Malaysia**.
- **2026-11-28 (Current — `daily-newsletter`)**:
  - **Renamed skill** from `daily-subao` to **`daily-newsletter`**.
  - **Reordered chapters** to fixed sequence: **World News (全球 3) → UK (英国 4) → China (中国 3) → Kuching, Malaysia (马来西亚·古晋砂拉越 3)**.
  - **Expanded China coverage** explicitly to include sensitive / potentially censored political news, leadership/policy developments, and major incidents/disasters, backed by reputable international + Chinese sources.
  - **Enhanced chapter music** so gentle light background music cues smoothly mark both the **ending and starting of every chapter** (intro, all 3 inter-chapter bridges, and outro).
  - Confirmed **daily 21:00 (`Europe/London`)** schedule in conversational dual-host Chinese podcast format.
