#!/usr/bin/env python3
"""WoolRadar CLI — 支持三种运行模式的全网薅羊毛雷达：

1. --mode python : 纯 Python 零成本模式（不接 API、无 AI 总结，仅跑 24 源采集+规则同步+差分+看板）
2. --mode api    : 接入 OpenAI 兼容 LLM API 自动总结并提炼新羊毛（无 Key 自动降级为 python 模式）
3. --mode agent  : 订阅制 AI 托管模式（配合 `agent-pack` 生成低 Token 任务包，由 Antigravity/Claude Code/Codex 托管）
"""

from __future__ import annotations

import argparse
import http.server
import json
import socketserver
import sys
from datetime import date
from pathlib import Path

from radar.builder import build_dashboard
from radar.collectors import collect_all
from radar.engine import (
    auto_promote_structured_leads,
    build_agent_inbox,
    compute_daily_diff,
    load_perks,
    merge_and_dedupe,
    refresh_expiration_statuses,
    render_daily_markdown_report,
    save_perks,
)
from radar.llm_summarizer import resolve_api_config, summarize_and_extract
from radar.schema import Perk, day_label
from radar.sources import SOURCES

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
PERKS_FILE = DATA_DIR / "perks.json"
DIFF_FILE = DATA_DIR / "daily_diff.json"
CANDIDATES_FILE = DATA_DIR / "raw_candidates.json"
AI_SUMMARY_FILE = DATA_DIR / "ai_summary.json"
AGENT_INBOX_FILE = DATA_DIR / "agent_inbox.md"
REPORT_FILE = DATA_DIR / "DAILY_REPORT.md"
WEB_DIR = ROOT / "web"
DIST_DIR = ROOT / "dist"


def _latest_previous_snapshot(current_date: str) -> tuple[str, list[Perk]]:
    if not SNAPSHOT_DIR.exists():
        return ("none", [])
    files = sorted(f for f in SNAPSHOT_DIR.glob("20*.json") if len(f.stem) == 10 and f.stem < current_date)
    if not files:
        return ("none", [])
    target = files[-1]
    return (target.stem, load_perks(target))


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cmd_collect(args: argparse.Namespace) -> int:
    source_ids = args.sources.split(",") if args.sources else None
    result = collect_all(source_ids=source_ids, timeout=args.timeout)
    CANDIDATES_FILE.parent.mkdir(parents=True, exist_ok=True)
    CANDIDATES_FILE.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ok_count = sum(1 for s in result["source_statuses"] if s.get("ok"))
    print(
        f"[collect] {ok_count}/{len(result['source_statuses'])} sources reachable, "
        f"{result['candidate_count']} live leads saved to {CANDIDATES_FILE}"
    )
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    incoming_path = Path(args.file)
    incoming = load_perks(incoming_path)
    errors_found = 0
    for p in incoming:
        errs = p.validate()
        if errs:
            print(f"[error] {p.id}: {', '.join(errs)}", file=sys.stderr)
            errors_found += 1
    if errors_found:
        return 1

    existing = load_perks(PERKS_FILE)
    merged, stats = merge_and_dedupe(existing, incoming)
    ref_today = date.fromisoformat(args.today) if args.today else date.today()
    merged = refresh_expiration_statuses(merged, today=ref_today)
    curr_date = args.date or day_label(ref_today)
    save_perks(PERKS_FILE, merged, snapshot_date=curr_date)
    print(f"[ingest] added={stats['added']}, updated={stats['updated']}, total={len(merged)} ({curr_date})")
    return 0


def cmd_summarize(args: argparse.Namespace) -> int:
    """Call OpenAI-compatible LLM API to summarize today's leads and extract new perks."""
    ref_today = date.fromisoformat(args.today) if args.today else date.today()
    curr_date = args.date or day_label(ref_today)
    live_leads = _load_json(CANDIDATES_FILE) or {"candidates": []}
    existing = load_perks(PERKS_FILE)

    res = summarize_and_extract(
        candidates=live_leads.get("candidates", []),
        existing_perks=existing,
        today_str=curr_date,
        timeout=args.timeout,
    )
    if not res["ok"]:
        print(f"[summarize] skipped/fallback to pure-python mode: {res['error']}")
        return 0

    AI_SUMMARY_FILE.write_text(json.dumps(res["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if res["new_perks"]:
        merged, stats = merge_and_dedupe(existing, res["new_perks"])
        save_perks(PERKS_FILE, merged, snapshot_date=curr_date)
        print(f"[summarize] model={res['model']} added={stats['added']} new perks, summary -> {AI_SUMMARY_FILE}")
    else:
        print(f"[summarize] model={res['model']} summary -> {AI_SUMMARY_FILE} (no new perks added)")
    return 0


def cmd_agent_pack(args: argparse.Namespace) -> int:
    """Collect fresh leads (unless --skip-collect) and pack a token-saving Markdown inbox for subscription AI agents."""
    if not args.skip_collect:
        cmd_collect(args)
    ref_today = date.fromisoformat(args.today) if args.today else date.today()
    curr_date = args.date or day_label(ref_today)
    perks = refresh_expiration_statuses(load_perks(PERKS_FILE), today=ref_today)
    live_leads = _load_json(CANDIDATES_FILE) or {"candidates": []}
    inbox = build_agent_inbox(perks, live_leads.get("candidates", []), curr_date=curr_date)
    AGENT_INBOX_FILE.write_text(inbox, encoding="utf-8")
    print(f"[agent-pack] wrote subscription-AI hosting inbox -> {AGENT_INBOX_FILE} ({len(inbox):,} chars)")
    return 0


def _effective_mode(requested: str) -> str:
    if requested == "auto":
        return "api" if resolve_api_config() else "python"
    return requested


def cmd_diff(args: argparse.Namespace) -> int:
    ref_today = date.fromisoformat(args.today) if args.today else date.today()
    curr_date = args.date or day_label(ref_today)
    run_mode = _effective_mode(getattr(args, "mode", "python"))

    current = load_perks(PERKS_FILE)
    live_leads = _load_json(CANDIDATES_FILE)
    if live_leads:
        auto_new = auto_promote_structured_leads(live_leads.get("candidates", []), current, curr_date)
        if auto_new:
            current, _ = merge_and_dedupe(current, auto_new)
            print(f"[auto-sync] promoted {len(auto_new)} deterministic structured perk(s) from Epic Official API")

    current = refresh_expiration_statuses(current, today=ref_today)
    save_perks(PERKS_FILE, current, snapshot_date=curr_date)
    save_perks(SNAPSHOT_DIR / f"{curr_date}.json", current, snapshot_date=curr_date)

    prev_date, previous = _latest_previous_snapshot(curr_date)
    diff = compute_daily_diff(previous, current, prev_date=prev_date, curr_date=curr_date)
    DIFF_FILE.write_text(json.dumps(diff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ai_summary = _load_json(AI_SUMMARY_FILE) if run_mode in {"api", "agent"} else None
    md = render_daily_markdown_report(
        current,
        diff,
        candidates=(live_leads or {}).get("candidates"),
        ai_summary=ai_summary,
        run_mode=run_mode,
    )
    REPORT_FILE.write_text(md, encoding="utf-8")

    s = diff["summary"]
    print(
        f"[diff] mode={run_mode} | {prev_date} -> {curr_date} | active={s['active_count']} "
        f"added={s['added_count']} expiring={s['expiring_soon_count']} "
        f"expired={s['expired_count']} est_value=${s['total_estimated_usd']:,.0f}"
    )
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    ref_today = date.fromisoformat(args.today) if args.today else date.today()
    curr_date = args.date or day_label(ref_today)
    run_mode = _effective_mode(getattr(args, "mode", "python"))
    perks = refresh_expiration_statuses(load_perks(PERKS_FILE), today=ref_today)
    diff = _load_json(DIFF_FILE)
    if not diff:
        prev_date, previous = _latest_previous_snapshot(curr_date)
        diff = compute_daily_diff(previous, perks, prev_date=prev_date, curr_date=curr_date)
    sources_meta = [
        {"id": s["id"], "name": s["name"], "kind": s["kind"], "regions": s["regions"]} for s in SOURCES
    ]
    ai_summary = _load_json(AI_SUMMARY_FILE) if run_mode in {"api", "agent"} else None
    out_path = build_dashboard(
        WEB_DIR,
        DIST_DIR,
        perks,
        diff,
        sources_meta,
        live_leads=_load_json(CANDIDATES_FILE),
        ai_summary=ai_summary,
        run_mode=run_mode,
    )
    print(f"[build] mode={run_mode} -> {out_path} ({out_path.stat().st_size:,} bytes)")
    return 0


def cmd_run_all(args: argparse.Namespace) -> int:
    mode = _effective_mode(args.mode)
    args.mode = mode
    if not args.skip_collect:
        cmd_collect(args)
    if mode == "api":
        cmd_summarize(args)
    elif mode == "python" and AI_SUMMARY_FILE.exists():
        # Pure Python mode explicitly renders without AI summary
        pass
    cmd_diff(args)
    cmd_build(args)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    if not (DIST_DIR / "index.html").exists():
        cmd_build(args)
    handler = lambda *h_args, **h_kwargs: http.server.SimpleHTTPRequestHandler(
        *h_args, directory=str(DIST_DIR), **h_kwargs
    )
    with socketserver.TCPServer(("127.0.0.1", args.port), handler) as httpd:
        print(f"[serve] WoolRadar dashboard listening on http://127.0.0.1:{args.port}")
        httpd.serve_forever()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WoolRadar — 三模式全网薅羊毛雷达 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_col = sub.add_parser("collect", help="并发采集 24 个非美卡公开信源")
    p_col.add_argument("--sources", default="")
    p_col.add_argument("--timeout", type=int, default=8)
    p_col.set_defaults(func=cmd_collect)

    p_ing = sub.add_parser("ingest", help="校验并合并结构化羊毛 JSON 到主库")
    p_ing.add_argument("file")
    p_ing.add_argument("--date", default="")
    p_ing.add_argument("--today", default="")
    p_ing.set_defaults(func=cmd_ingest)

    p_sum = sub.add_parser("summarize", help="调用 OpenAI 兼容 LLM API 生成今日总结与提炼新羊毛")
    p_sum.add_argument("--date", default="")
    p_sum.add_argument("--today", default="")
    p_sum.add_argument("--timeout", type=int, default=35)
    p_sum.set_defaults(func=cmd_summarize)

    p_pack = sub.add_parser("agent-pack", help="生成低 Token 任务包 data/agent_inbox.md 供订阅制 AI 托管")
    p_pack.add_argument("--sources", default="")
    p_pack.add_argument("--timeout", type=int, default=8)
    p_pack.add_argument("--date", default="")
    p_pack.add_argument("--today", default="")
    p_pack.add_argument("--skip-collect", action="store_true")
    p_pack.set_defaults(func=cmd_agent_pack)

    p_diff = sub.add_parser("diff", help="生成今日快照、对比昨日差分并输出 DAILY_REPORT.md")
    p_diff.add_argument("--mode", choices=["auto", "python", "api", "agent"], default="auto")
    p_diff.add_argument("--date", default="")
    p_diff.add_argument("--today", default="")
    p_diff.set_defaults(func=cmd_diff)

    p_bld = sub.add_parser("build", help="构建单文件静态网页看板 dist/index.html")
    p_bld.add_argument("--mode", choices=["auto", "python", "api", "agent"], default="auto")
    p_bld.add_argument("--date", default="")
    p_bld.add_argument("--today", default="")
    p_bld.set_defaults(func=cmd_build)

    p_run = sub.add_parser("run", help="一键执行每日流水线（支持 --mode python | api | agent | auto）")
    p_run.add_argument("--mode", choices=["auto", "python", "api", "agent"], default="auto")
    p_run.add_argument("--sources", default="")
    p_run.add_argument("--timeout", type=int, default=8)
    p_run.add_argument("--date", default="")
    p_run.add_argument("--today", default="")
    p_run.add_argument("--skip-collect", action="store_true")
    p_run.set_defaults(func=cmd_run_all)

    p_srv = sub.add_parser("serve", help="启动本地静态预览服务")
    p_srv.add_argument("--port", type=int, default=8787)
    p_srv.add_argument("--mode", choices=["auto", "python", "api", "agent"], default="auto")
    p_srv.add_argument("--date", default="")
    p_srv.add_argument("--today", default="")
    p_srv.set_defaults(func=cmd_serve)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
