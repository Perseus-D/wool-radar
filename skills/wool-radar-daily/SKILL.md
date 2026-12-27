---
name: wool-radar-daily
description: Run daily WoolRadar curation, verification, AI summary generation, and static dashboard rebuild using subscription AI quota (zero external LLM API cost).
---

# WoolRadar Daily Subscription Hosting Skill

Use this skill whenever asked to run a daily update of the WoolRadar repository.

## Workflow

1. Run `python3 radar.py agent-pack` in the repository root.
2. Read `data/agent_inbox.md` (compact summary of expiring perks + top 30 leads from 24 live sources).
3. Exclude all US credit card / US bank signup bonuses.
4. Select 2-5 high-signal new perks (and optionally verify expiring perks via web search), write a temporary JSON file conforming to `radar/schema.py`, and run:
   ```bash
   python3 radar.py ingest /tmp/wool_delta.json
   ```
5. Write `data/ai_summary.json` with `generated_by`, `generated_at`, `headline`, and `bullets`.
6. Build and test:
   ```bash
   python3 radar.py run --mode agent --skip-collect
   python3 -m unittest discover -s tests -v
   ```
7. Summarize today's expiring alerts, newly added perks, and debunked warnings for the user.
