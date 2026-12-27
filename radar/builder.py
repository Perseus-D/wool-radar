"""Build self-contained static dashboard bundle from web templates, live perks, leads, and optional AI summary."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schema import CATEGORIES, PERK_TYPES, REGIONS, STATUSES, USER_STACK_OPTIONS, Perk


def build_dashboard(
    web_dir: Path,
    dist_dir: Path,
    perks: list[Perk],
    diff: dict[str, Any],
    sources_meta: list[dict[str, Any]],
    live_leads: dict[str, Any] | None = None,
    ai_summary: dict[str, Any] | None = None,
    run_mode: str = "python",
) -> Path:
    """Compile web/index.html + styles.css + app.js + embedded JSON into a portable dist/index.html."""
    html_tpl = (web_dir / "index.html").read_text(encoding="utf-8")
    css_src = (web_dir / "styles.css").read_text(encoding="utf-8")
    js_src = (web_dir / "app.js").read_text(encoding="utf-8")

    leads_obj = live_leads or {"collected_at": "", "source_statuses": [], "candidate_count": 0, "candidates": []}

    raw_cands = leads_obj.get("candidates", [])
    per_source: dict[str, list[dict[str, Any]]] = {}
    for c in raw_cands:
        sid = c.get("source_id", "other")
        per_source.setdefault(sid, [])
        if len(per_source[sid]) < 4:
            per_source[sid].append(c)
    balanced_leads = sorted(
        [item for grp in per_source.values() for item in grp],
        key=lambda x: x.get("signal_score", 0),
        reverse=True,
    )[:80]

    payload = {
        "meta": {
            "run_mode": run_mode,
            "categories": CATEGORIES,
            "regions": REGIONS,
            "perk_types": PERK_TYPES,
            "statuses": STATUSES,
            "stack_options": USER_STACK_OPTIONS,
            "sources": sources_meta,
        },
        "ai_summary": ai_summary if run_mode in {"api", "agent"} else None,
        "diff": diff,
        "perks": [p.to_dict() for p in perks],
        "live_leads": {
            "collected_at": leads_obj.get("collected_at", ""),
            "source_statuses": leads_obj.get("source_statuses", []),
            "candidate_count": leads_obj.get("candidate_count", 0),
            "candidates": balanced_leads,
        },
    }
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    out_html = (
        html_tpl.replace("/*__INLINE_CSS__*/", css_src)
        .replace("__WOOL_RADAR_DATA__", payload_json)
        .replace("/*__INLINE_JS__*/", js_src)
    )

    dist_dir.mkdir(parents=True, exist_ok=True)
    out_path = dist_dir / "index.html"
    out_path.write_text(out_html, encoding="utf-8")
    (dist_dir / "data.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return out_path
