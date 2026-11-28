# Kelvin Daily Briefing (`daily-newsletter` · 每日速报)

Automated daily **21:00 UK (`Europe/London`)** four-region conversational Chinese news podcast (**World News → UK → China (full-scope) → Kuching, Sarawak**), published automatically to:

- **Podcast RSS Feed** (`docs/feed.xml`) — works with **YouTube Studio / YouTube Music**, **Google Home ("OK Google, play today's briefing")**, **Apple Podcasts**, and **Pocket Casts**
- **Interactive Web Audio Player** (`docs/index.html`) — 1-tap play, clickable chapter jump buttons (`World` / `UK` / `China` / `Kuching`), episode archive, and source links
- **Optional 21:00 Email** via Gmail SMTP

## Quick Setup

1. Push this repository to GitHub (Public repo recommended so GitHub Pages + YouTube RSS ingestion work for free).
2. Enable **Settings → Pages → Deploy from a branch → `main` / `/docs`**.
3. Add repository secret **`GEMINI_API_KEY`** (free key from [Google AI Studio](https://aistudio.google.com/apikey)) under **Settings → Secrets and variables → Actions**.
   - Optional email secrets: `GMAIL_USER` and `GMAIL_APP_PASSWORD`.
4. Submit `https://<YOUR_USERNAME>.github.io/<REPO_NAME>/feed.xml` once in **YouTube Studio → Content → Podcasts → New Podcast → Submit an RSS feed**.
5. In the **Google Home app**, set **YouTube Music** as default podcast service and add a Personal Routine:
   - **When I say:** `"Play today's briefing"`
   - **Action:** `"Play the latest episode of Kelvin Daily Briefing on YouTube Music"`

See [SOP.md](SOP.md) for the complete pipeline specification.
