# CLAUDE.md

This repository (`WoolRadar`) supports **Subscription AI Hosting Mode**.
Please follow the exact 4-step daily hosting workflow documented in `AGENTS.md`:

1. Run `python3 radar.py agent-pack` to fetch all 24 sources and build the compact `data/agent_inbox.md`.
2. Curate high-value non-US-card perks and verify expiring items.
3. Ingest new/updated perks via `python3 radar.py ingest <json_file>` and optionally write `data/ai_summary.json`.
4. Run `python3 radar.py run --mode agent --skip-collect` and `python3 -m unittest discover -s tests -v`.

Never add US credit card or US bank account signup bonuses.
