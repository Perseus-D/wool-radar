"""Zero-dependency OpenAI-compatible LLM summarizer & perk extractor for WoolRadar (--mode api).

Supports any OpenAI-compatible endpoint via environment variables:
  - LLM_API_KEY (or OPENAI_API_KEY / OPENROUTER_API_KEY / DEEPSEEK_API_KEY)
  - LLM_BASE_URL (default: https://api.openai.com/v1)
  - LLM_MODEL (default: gpt-4o-mini)

Gracefully falls back to pure-Python mode when no API key is configured or on network errors.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from .schema import CATEGORIES, PERK_TYPES, REGIONS, Perk, day_label

SYSTEM_PROMPT = """你是 WoolRadar（全网薅羊毛雷达）的资深羊毛精编编辑。
任务：从今日抓取的 24 源实时线索中，剔除纯新闻/水帖/美国银行卡开卡优惠，做两件事：
1. 写一段简洁、直接给结论的中文「今日羊毛速览总结」（3-5 个要点，突出最急、最值钱、最容易领的）。
2. 从线索中最多提炼 3 条真正高价值、可立刻领取且不在已有主库中的新羊毛，严格按给定 JSON Schema 输出。

严格约束：
- 严禁收录任何美国信用卡 / 美国银行开户奖励。
- 必须返回合法 JSON 对象，不要包含 markdown 代码块以外的废话。
格式如下：
{
  "headline": "一句话总结今天最值得关注的变化",
  "bullets": ["要点1", "要点2", "要点3"],
  "new_perks": [
    {
      "id": "kebab-case-unique-id",
      "title": "中文精炼标题",
      "summary": "一句话说明核心价值",
      "category": "ai_cloud | software_media | finance_cn | hardware_deals",
      "perk_type": "hidden_benefit | free_credit | limited_drop | cashback_bonus | stack_discount",
      "regions": ["global_us", "cn", "edu"],
      "value_label": "短价值标签如 100%免费 / 直降¥500",
      "estimated_value_usd": 20,
      "status": "new",
      "difficulty": "easy | medium | hard",
      "prerequisites": ["门槛说明"],
      "stack_triggers": ["pc_gamer"],
      "claim_steps": ["步骤1", "步骤2"],
      "anti_trap_warning": "防坑或防反薅提醒",
      "expires_at": null,
      "source_name": "来源名",
      "source_url": "https://...",
      "hot_score": 85,
      "tags": ["标签1"],
      "change_note": "今日由 API 自动提炼"
    }
  ]
}"""


def resolve_api_config() -> dict[str, str] | None:
    """Resolve OpenAI-compatible API settings from environment variables."""
    api_key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("OPENROUTER_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or ""
    ).strip()
    if not api_key:
        return None

    base_url = (os.environ.get("LLM_BASE_URL") or "").strip()
    model = (os.environ.get("LLM_MODEL") or "").strip()

    if not base_url:
        if os.environ.get("OPENROUTER_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            base_url = "https://openrouter.ai/api/v1"
            model = model or "google/gemma-4-31b-it:free"
        elif os.environ.get("DEEPSEEK_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            base_url = "https://api.deepseek.com/v1"
            model = model or "deepseek-chat"
        else:
            base_url = "https://api.openai.com/v1"
            model = model or "gpt-4o-mini"

    return {
        "api_key": api_key,
        "base_url": base_url.rstrip("/"),
        "model": model or "gpt-4o-mini",
    }


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def _call_chat_completions(
    config: dict[str, str],
    messages: list[dict[str, str]],
    timeout: int = 35,
) -> str:
    url = f"{config['base_url']}/chat/completions"
    body = json.dumps(
        {
            "model": config["model"],
            "temperature": 0.2,
            "messages": messages,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config['api_key']}",
            "User-Agent": "WoolRadar/2.2",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def summarize_and_extract(
    candidates: list[dict[str, Any]],
    existing_perks: list[Perk],
    today_str: str | None = None,
    config: dict[str, str] | None = None,
    timeout: int = 35,
) -> dict[str, Any]:
    """Call configured LLM API to generate daily summary and extract validated new perks.

    Returns dict with keys: ok, mode, model, summary (dict|None), new_perks (list[Perk]), error (str).
    """
    cfg = config or resolve_api_config()
    if not cfg:
        return {
            "ok": False,
            "mode": "python",
            "model": "",
            "summary": None,
            "new_perks": [],
            "error": "No LLM_API_KEY / OPENAI_API_KEY / OPENROUTER_API_KEY configured",
        }

    today = today_str or day_label()
    existing_titles = [f"- {p.id}: {p.title}" for p in existing_perks[:45]]
    lead_lines = [
        f"[{i+1}] ({c.get('source_name','')}) {c.get('title','')} | {c.get('value_hint','')} | {c.get('snippet','')[:120]} | {c.get('url','')}"
        for i, c in enumerate(candidates[:35])
    ]

    user_prompt = (
        f"日期：{today}\n\n"
        f"已有主库条目（请勿重复提炼）：\n" + "\n".join(existing_titles) + "\n\n"
        f"今日 24 源实时抓回的高分候选线索：\n" + "\n".join(lead_lines)
    )

    try:
        raw_reply = _call_chat_completions(
            cfg,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            timeout=timeout,
        )
        parsed = _extract_json_block(raw_reply)
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        return {
            "ok": False,
            "mode": "python",
            "model": cfg["model"],
            "summary": None,
            "new_perks": [],
            "error": str(exc),
        }

    valid_new: list[Perk] = []
    existing_ids = {p.id for p in existing_perks}
    for raw_p in parsed.get("new_perks") or []:
        if not isinstance(raw_p, dict):
            continue
        raw_p.setdefault("verified_at", today)
        raw_p.setdefault("first_seen_date", today)
        raw_p.setdefault("status", "new")
        raw_p.setdefault("difficulty", "easy")
        raw_p.setdefault("category", "ai_cloud")
        raw_p.setdefault("perk_type", "limited_drop")
        raw_p.setdefault("regions", ["global_us"])
        raw_p.setdefault("prerequisites", ["请查看原链接确认适用条件"])
        raw_p.setdefault("stack_triggers", [])
        raw_p.setdefault("claim_steps", ["点击来源链接按页面说明领取"])
        raw_p.setdefault("anti_trap_warning", "由 LLM API 自动提炼，操作前请核对官方页面最新条款。")
        if raw_p["category"] not in CATEGORIES:
            raw_p["category"] = "software_media"
        if raw_p["perk_type"] not in PERK_TYPES:
            raw_p["perk_type"] = "limited_drop"
        raw_p["regions"] = [r for r in raw_p["regions"] if r in REGIONS] or ["global_us"]
        perk = Perk.from_dict(raw_p)
        if perk.id not in existing_ids and not perk.validate():
            valid_new.append(perk)
            existing_ids.add(perk.id)

    summary_obj = {
        "generated_by": f"api:{cfg['model']}",
        "generated_at": today,
        "headline": str(parsed.get("headline") or "").strip(),
        "bullets": [str(b).strip() for b in (parsed.get("bullets") or []) if str(b).strip()][:6],
    }

    return {
        "ok": True,
        "mode": "api",
        "model": cfg["model"],
        "summary": summary_obj,
        "new_perks": valid_new,
        "error": "",
    }
