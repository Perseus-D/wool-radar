"""Deduplication, daily snapshot diffing, pure-Python auto-promotion, agent inbox packing, and reports."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from .schema import CATEGORIES, PERK_TYPES, REGIONS, STATUSES, Perk, day_label, normalize_timestamp


def load_perks(path: Path) -> list[Perk]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("perks", raw) if isinstance(raw, dict) else raw
    return [Perk.from_dict(item) for item in items]


def save_perks(path: Path, perks: list[Perk], snapshot_date: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "date": snapshot_date or day_label(),
        "updated_at": normalize_timestamp(),
        "count": len(perks),
        "perks": [p.to_dict() for p in perks],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def refresh_expiration_statuses(perks: list[Perk], today: date | None = None, soon_days: int = 7) -> list[Perk]:
    """Auto-promote active perks nearing expiration to expiring_soon, or mark past-due ones expired."""
    ref = today or date.today()
    updated: list[Perk] = []
    for p in perks:
        item = Perk.from_dict(p.to_dict())
        if item.expires_at:
            exp = date.fromisoformat(item.expires_at)
            delta = (exp - ref).days
            if delta < 0:
                item.status = "expired"
            elif delta <= soon_days and item.status != "expired":
                item.status = "expiring_soon"
        updated.append(item)
    return updated


def merge_and_dedupe(existing: list[Perk], incoming: list[Perk]) -> tuple[list[Perk], dict[str, int]]:
    """Merge incoming perks into existing catalog by stable ID, preserving first_seen_date."""
    by_id: dict[str, Perk] = {p.id: p for p in existing}
    stats = {"added": 0, "updated": 0}
    for inc in incoming:
        if inc.id in by_id:
            prev = by_id[inc.id]
            if not inc.first_seen_date:
                inc.first_seen_date = prev.first_seen_date
            by_id[inc.id] = inc
            stats["updated"] += 1
        else:
            by_id[inc.id] = inc
            stats["added"] += 1
    merged = sorted(
        by_id.values(),
        key=lambda p: (
            {"expiring_soon": 0, "new": 1, "active": 2, "expired": 3}.get(p.status, 9),
            -p.hot_score,
            -p.estimated_value_usd,
        ),
    )
    return merged, stats


def auto_promote_structured_leads(
    candidates: list[dict[str, Any]],
    existing: list[Perk],
    today_str: str,
) -> list[Perk]:
    """Pure-Python deterministic rule promoter (no LLM required).

    Automatically turns verified zero-cost Epic Official API drops into structured Perks
    when not already tracked by URL or normalized title.
    """
    existing_urls = {(p.source_url or "").strip().lower() for p in existing if p.source_url}
    existing_titles = " ".join(p.title.lower() for p in existing)
    promoted: list[Perk] = []

    for c in candidates:
        if c.get("source_id") != "epic_official_api":
            continue
        title = c.get("title") or ""
        if not title.startswith("[Epic 当前免费]"):
            continue
        game_name = title.replace("[Epic 当前免费]", "").strip()
        url = (c.get("url") or "").strip()
        if (url and url.lower() in existing_urls) or (game_name and game_name.lower() in existing_titles):
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", game_name.lower()).strip("-") or "drop"
        promoted.append(
            Perk(
                id=f"epic-auto-{today_str}-{slug}"[:64],
                title=f"Epic 官方实时免费领：《{game_name}》（限时永久入库）",
                summary=c.get("snippet") or f"Epic Games 商店当前限时 0 元免费领取《{game_name}》。",
                category="software_media",
                perk_type="limited_drop",
                regions=["global_us", "cn"],
                value_label=c.get("value_hint") or "100% 免费入库",
                estimated_value_usd=20.0,
                status="new",
                difficulty="easy",
                prerequisites=["免费 Epic Games 账号（免绑卡）"],
                stack_triggers=["pc_gamer"],
                claim_steps=["打开 Epic Games 商店页面 0 元下单永久入库"],
                anti_trap_warning="限时免费，过期恢复原价；完全免费无需绑卡。",
                source_name="Epic 官方 API (纯 Python 自动同步)",
                source_url=url or "https://store.epicgames.com/zh-CN/free-games",
                verified_at=today_str,
                first_seen_date=today_str,
                hot_score=94,
                tags=["Epic喜加一", "自动同步"],
                change_note="纯 Python 规则引擎从 Epic 官方 API 自动收录。",
            )
        )
    return promoted


def compute_daily_diff(
    previous: list[Perk],
    current: list[Perk],
    prev_date: str,
    curr_date: str,
) -> dict[str, Any]:
    """Compute structured day-over-day changes: new, expiring soon, newly expired, updated."""
    prev_map = {p.id: p for p in previous}
    curr_map = {p.id: p for p in current}

    added: list[dict[str, Any]] = []
    newly_expired: list[dict[str, Any]] = []
    expiring_soon: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []

    for pid, curr in curr_map.items():
        prev = prev_map.get(pid)
        if prev is None:
            if curr.status == "expired":
                newly_expired.append(
                    {
                        "id": curr.id,
                        "title": curr.title,
                        "value_label": curr.value_label,
                        "note": curr.change_note or "今日新增失效/辟谣预警",
                    }
                )
            else:
                added.append(
                    {
                        "id": curr.id,
                        "title": curr.title,
                        "value_label": curr.value_label,
                        "category": curr.category,
                        "status": curr.status,
                        "note": curr.change_note or "今日新收录",
                    }
                )
        else:
            if prev.status != "expired" and curr.status == "expired":
                newly_expired.append(
                    {
                        "id": curr.id,
                        "title": curr.title,
                        "value_label": curr.value_label,
                        "note": curr.change_note or "权益已关闭或过期",
                    }
                )
            elif (
                prev.value_label != curr.value_label
                or prev.status != curr.status
                or prev.estimated_value_usd != curr.estimated_value_usd
            ):
                changed.append(
                    {
                        "id": curr.id,
                        "title": curr.title,
                        "from_value": prev.value_label,
                        "to_value": curr.value_label,
                        "from_status": prev.status,
                        "to_status": curr.status,
                        "note": curr.change_note or "规则/状态更新",
                    }
                )

        if curr.status == "expiring_soon":
            expiring_soon.append(
                {
                    "id": curr.id,
                    "title": curr.title,
                    "value_label": curr.value_label,
                    "expires_at": curr.expires_at,
                    "note": curr.change_note or "临近截止，抓紧上车",
                }
            )

    for pid, prev in prev_map.items():
        if pid not in curr_map:
            newly_expired.append(
                {
                    "id": prev.id,
                    "title": prev.title,
                    "value_label": prev.value_label,
                    "note": "已从今日清单下架",
                }
            )

    active_perks = [p for p in current if p.status != "expired"]
    total_estimated_usd = round(sum(p.estimated_value_usd for p in active_perks), 2)

    return {
        "previous_date": prev_date,
        "current_date": curr_date,
        "generated_at": normalize_timestamp(),
        "summary": {
            "active_count": len(active_perks),
            "expired_count": len(current) - len(active_perks),
            "added_count": len(added),
            "expiring_soon_count": len(expiring_soon),
            "newly_expired_count": len(newly_expired),
            "changed_count": len(changed),
            "total_estimated_usd": total_estimated_usd,
        },
        "added": added,
        "expiring_soon": expiring_soon,
        "newly_expired": newly_expired,
        "changed": changed,
    }


def build_agent_inbox(
    perks: list[Perk],
    candidates: list[dict[str, Any]],
    curr_date: str,
) -> str:
    """Create a token-efficient Markdown briefing for subscription-based AI agents (Antigravity / Claude Code / Codex)."""
    active = [p for p in perks if p.status != "expired"]
    expiring = [p for p in active if p.status == "expiring_soon"]
    lines = [
        f"# WoolRadar 订阅制 AI 托管任务包（{curr_date}）",
        "",
        "## 当前状态概览",
        f"- 有效主库：{len(active)} 条 ｜ 即将过期：{len(expiring)} 条 ｜ 今日新抓线索：{len(candidates)} 条",
        "- **红线规则**：严禁收录美国银行卡 / 美国信用卡开户奖励。",
        "",
        "## 需要核验时效的条目（临近截止或需复查）",
    ]
    for p in expiring:
        lines.append(f"- `{p.id}` | 截止 `{p.expires_at}` | {p.title} ({p.source_url})")
    if not expiring:
        lines.append("- 今日暂无临近截止条目")

    lines.extend(["", "## 今日 24 源高分新线索（Top 30，请择优提炼入库）"])
    for idx, c in enumerate(candidates[:30], 1):
        lines.append(
            f"{idx}. **[{c.get('source_name','')}]** {c.get('title','')} "
            f"(`{c.get('value_hint','')}`, 分数 {c.get('signal_score',0)}) — {c.get('url','')}"
        )

    lines.extend(
        [
            "",
            "## 托管执行步骤",
            "1. 挑出 2–5 条真正高价值的新羊毛（外加联网核验 1–2 个隐性羊毛或辟谣），保存为增量 JSON 后执行 `python3 radar.py ingest <file.json>`；",
            "2. 可选：写入今日精编总结到 `data/ai_summary.json`（含 `headline` 与 `bullets` 字段）；",
            "3. 执行 `python3 radar.py run --mode agent --skip-collect` 完成每日差分、日报与 `dist/index.html` 构建。",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def render_daily_markdown_report(
    perks: list[Perk],
    diff: dict[str, Any],
    candidates: list[dict[str, Any]] | None = None,
    ai_summary: dict[str, Any] | None = None,
    run_mode: str = "python",
) -> str:
    """Render a concise, actionable daily Chinese perk intelligence report."""
    s = diff["summary"]
    mode_label = {
        "python": "纯 Python 零成本模式（无 API 总结）",
        "api": "LLM API 自动总结模式",
        "agent": "订阅制 AI 托管模式",
    }.get(run_mode, run_mode)

    lines = [
        f"# 🐑 全网薅羊毛雷达日报（{diff['current_date']}）",
        "",
        f"> 运行模式：**{mode_label}** ｜ 更新时间：{diff['generated_at']} ｜ 对比基线：`{diff['previous_date']}`",
        f"> 在库有效羊毛 **{s['active_count']}** 条（估算总值约 **\\${s['total_estimated_usd']:,.0f}**）｜"
        f"今日新增 **{s['added_count']}** ｜即将过期 **{s['expiring_soon_count']}** ｜失效避坑 **{s['expired_count']}**",
        "",
    ]

    if ai_summary and (ai_summary.get("headline") or ai_summary.get("bullets")):
        lines.append(f"## 🤖 今日 AI 精编总结（`{ai_summary.get('generated_by', 'ai')}`）")
        if ai_summary.get("headline"):
            lines.append(f"**{ai_summary['headline']}**")
        for b in ai_summary.get("bullets") or []:
            lines.append(f"- {b}")
        lines.append("")

    if diff["expiring_soon"]:
        lines.append("## 🔥 今日急薅（即将过期）")
        for item in diff["expiring_soon"]:
            exp = f"（截止 `{item['expires_at']}`）" if item.get("expires_at") else ""
            lines.append(f"- **{item['title']}** — `{item['value_label']}` {exp}：{item['note']}")
        lines.append("")

    if diff["added"]:
        lines.append("## 🆕 今日新增高价值羊毛")
        for item in diff["added"]:
            cat = CATEGORIES.get(item["category"], item["category"])
            lines.append(f"- **[{cat}] {item['title']}** — `{item['value_label']}`：{item['note']}")
        lines.append("")

    if diff["changed"]:
        lines.append("## 🔄 权益变动 / 缩水预警")
        for item in diff["changed"]:
            lines.append(
                f"- **{item['title']}** (`{item['from_value']}` → `{item['to_value']}`)：{item['note']}"
            )
        lines.append("")

    if candidates:
        lines.append("## 📡 今日 24 源实时抓取精选线索（Top 12）")
        for c in candidates[:12]:
            vh = f" `{c['value_hint']}`" if c.get("value_hint") else ""
            lines.append(f"- **[{c['source_name']}]** {c['title']}{vh} — {c['url']}")
        lines.append("")

    expired_perks = [p for p in perks if p.status == "expired"]
    if expired_perks:
        lines.append("## 💀 已失效 / 辟谣避坑")
        for p in expired_perks:
            lines.append(f"- ~~{p.title}~~：{p.anti_trap_warning}")
        lines.append("")

    lines.append("## 📦 分类完整清单（有效项）")
    for cat_key, cat_name in CATEGORIES.items():
        cat_items = [p for p in perks if p.category == cat_key and p.status != "expired"]
        if not cat_items:
            continue
        lines.append(f"### {cat_name}")
        for p in cat_items:
            reg = " / ".join(REGIONS[r] for r in p.regions)
            ptype = PERK_TYPES.get(p.perk_type, p.perk_type)
            st = STATUSES.get(p.status, p.status)
            lines.append(f"- **[{st}] {p.title}**（`{p.value_label}` · {ptype} · {reg}）")
            lines.append(f"  - 防坑：{p.anti_trap_warning}")
            if p.source_url:
                lines.append(f"  - 直达：{p.source_url}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"
