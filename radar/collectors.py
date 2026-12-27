"""Concurrent modular collectors for Epic Official API, GamerPower, CheapShark, HN, and RSS/Atom."""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from .sources import SOURCES

USER_AGENT = "Mozilla/5.0 (compatible; WoolRadar/2.1; +https://github.com/wool-radar)"
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


@dataclass
class RawCandidate:
    source_id: str
    source_name: str
    title: str
    url: str
    snippet: str
    value_hint: str
    published_at: str
    category_hint: str
    regions: list[str]
    matched_keywords: list[str]
    signal_score: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean_text(raw: str, max_len: int = 200) -> str:
    text = html.unescape(TAG_RE.sub(" ", raw or ""))
    text = WS_RE.sub(" ", text).strip()
    return text[:max_len] + ("…" if len(text) > max_len else "")


def _http_get_bytes(url: str, timeout: int = 8) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _match_keywords(text: str, keywords: list[str]) -> list[str]:
    if not keywords:
        return ["all"]
    low = text.lower()
    return [kw for kw in keywords if kw.lower() in low]


def _score_candidate(title: str, snippet: str, matched: list[str], bonus: int = 0) -> int:
    score = 46 + min(len(matched) * 9, 30) + bonus
    high_value_tokens = [
        "$10", "$20", "$50", "$100", "$200", "$300", "100%", "史低", "白嫖", "喜加一",
        "立减", "国补", "限免", "免费", "credit", "student", "free", "giveaway", "gemini", "openrouter",
    ]
    combined = f"{title} {snippet}".lower()
    hits = sum(1 for tok in high_value_tokens if tok in combined)
    return min(99, score + hits * 4)


def _collect_epic_official(source: dict[str, Any], timeout: int) -> list[RawCandidate]:
    data = json.loads(_http_get_bytes(source["url"], timeout=timeout).decode("utf-8"))
    elements = data.get("data", {}).get("Catalog", {}).get("searchStore", {}).get("elements", [])
    out: list[RawCandidate] = []
    for el in elements:
        title = el.get("title") or ""
        price_info = (el.get("price") or {}).get("totalPrice") or {}
        discount_price = price_info.get("discountPrice")
        orig_fmt = (price_info.get("fmtPrice") or {}).get("originalPrice") or ""
        promos = el.get("promotions") or {}
        current_promos = promos.get("promotionalOffers") or []
        upcoming_promos = promos.get("upcomingPromotionalOffers") or []

        slug = el.get("productSlug") or el.get("urlSlug") or ""
        if not slug and el.get("catalogNs", {}).get("mappings"):
            slug = el["catalogNs"]["mappings"][0].get("pageSlug", "")
        url = f"https://store.epicgames.com/zh-CN/p/{slug}" if slug else "https://store.epicgames.com/zh-CN/free-games"

        if discount_price == 0 and current_promos:
            offer = (current_promos[0].get("promotionalOffers") or [{}])[0]
            end_dt = (offer.get("endDate") or "")[:10]
            out.append(
                RawCandidate(
                    source_id=source["id"],
                    source_name=source["name"],
                    title=f"[Epic 当前免费] {title}",
                    url=url,
                    snippet=_clean_text(f"正在免费领取（原价 {orig_fmt}，截止 {end_dt}）· {el.get('description') or ''}", 180),
                    value_hint=f"原价 {orig_fmt} → ¥0" if orig_fmt else "100% 免费",
                    published_at=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                    category_hint="software_media",
                    regions=["global_us", "cn"],
                    matched_keywords=["epic", "free"],
                    signal_score=96,
                )
            )
        elif upcoming_promos:
            offer = (upcoming_promos[0].get("promotionalOffers") or [{}])[0]
            start_dt = (offer.get("startDate") or "")[:10]
            out.append(
                RawCandidate(
                    source_id=source["id"],
                    source_name=source["name"],
                    title=f"[Epic 即将免费] {title}",
                    url=url,
                    snippet=_clean_text(f"预计 {start_dt} 开放免费领取 · {el.get('description') or ''}", 180),
                    value_hint=f"{start_dt} 解锁免费",
                    published_at=start_dt,
                    category_hint="software_media",
                    regions=["global_us", "cn"],
                    matched_keywords=["epic", "upcoming"],
                    signal_score=86,
                )
            )
    return out


def _collect_gamerpower(source: dict[str, Any], timeout: int) -> list[RawCandidate]:
    data = json.loads(_http_get_bytes(source["url"], timeout=timeout).decode("utf-8"))
    out: list[RawCandidate] = []
    for item in (data if isinstance(data, list) else [])[:10]:
        if item.get("status") != "Active":
            continue
        title = item.get("title") or ""
        worth = item.get("worth") or "Free"
        platforms = item.get("platforms") or ""
        end_date = item.get("end_date") or ""
        gtype = item.get("type") or "Game"
        worth_txt = f"原价 {worth} → 免费" if worth != "N/A" else f"{gtype} 免费领"
        snippet = _clean_text(
            f"[{platforms}] {item.get('description') or ''}"
            + (f"（截止 {end_date[:10]}）" if end_date and end_date != "N/A" else ""),
            180,
        )
        bonus = 14 if gtype.lower() == "game" else 7
        out.append(
            RawCandidate(
                source_id=source["id"],
                source_name=source["name"],
                title=title,
                url=item.get("open_giveaway_url") or item.get("gamerpower_url") or "",
                snippet=snippet,
                value_hint=worth_txt,
                published_at=(item.get("published_date") or "")[:10],
                category_hint=source["category_hint"],
                regions=source["regions"],
                matched_keywords=[gtype.lower(), "free"],
                signal_score=_score_candidate(title, snippet, ["free"], bonus=bonus),
            )
        )
    return out


def _collect_cheapshark(source: dict[str, Any], timeout: int) -> list[RawCandidate]:
    data = json.loads(_http_get_bytes(source["url"], timeout=timeout).decode("utf-8"))
    out: list[RawCandidate] = []
    for item in (data if isinstance(data, list) else [])[:8]:
        savings = float(item.get("savings") or 0)
        if savings < 80:
            continue
        title = f"[Steam -{int(round(savings))}%] {item.get('title', '')}"
        sale = item.get("salePrice") or "0"
        normal = item.get("normalPrice") or ""
        rating = item.get("steamRatingPercent") or ""
        deal_id = item.get("dealID") or ""
        url = f"https://www.cheapshark.com/redirect?dealID={deal_id}" if deal_id else ""
        value_hint = f"${sale}（原价 ${normal}，-{int(round(savings))}%）"
        snippet = f"Steam 深度史低，好评率 {rating}% · 现价 ${sale}" if rating else f"Steam 深度折扣，现价 ${sale}"
        out.append(
            RawCandidate(
                source_id=source["id"],
                source_name=source["name"],
                title=title,
                url=url,
                snippet=snippet,
                value_hint=value_hint,
                published_at=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                category_hint=source["category_hint"],
                regions=source["regions"],
                matched_keywords=["steam", "史低"],
                signal_score=min(92, 60 + int(savings // 4)),
            )
        )
    return out


def _collect_hn(source: dict[str, Any], timeout: int) -> list[RawCandidate]:
    data = json.loads(_http_get_bytes(source["url"], timeout=timeout).decode("utf-8"))
    out: list[RawCandidate] = []
    for hit in data.get("hits", []):
        title = hit.get("title") or ""
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
        snippet = _clean_text(hit.get("story_text") or title, 180)
        matched = _match_keywords(f"{title} {snippet}", source["keywords"])
        if not matched:
            continue
        out.append(
            RawCandidate(
                source_id=source["id"],
                source_name=source["name"],
                title=title,
                url=url,
                snippet=snippet,
                value_hint="HN 线索",
                published_at=(hit.get("created_at") or "")[:10],
                category_hint=source["category_hint"],
                regions=source["regions"],
                matched_keywords=matched,
                signal_score=_score_candidate(title, snippet, matched),
            )
        )
    return out[:8]


def _collect_rss(source: dict[str, Any], timeout: int) -> list[RawCandidate]:
    raw_xml = _http_get_bytes(source["url"], timeout=timeout)
    root = ET.fromstring(raw_xml)
    atom_ns = "{http://www.w3.org/2005/Atom}"
    items = root.findall(".//item") or root.findall(f".//{atom_ns}entry")
    out: list[RawCandidate] = []
    for elem in items[:25]:
        title = _clean_text(elem.findtext("title") or elem.findtext(f"{atom_ns}title") or "", 140)
        link = (elem.findtext("link") or "").strip()
        if not link:
            for link_el in elem.findall(f"{atom_ns}link"):
                href = link_el.attrib.get("href", "")
                rel = link_el.attrib.get("rel", "alternate")
                if href and rel == "alternate":
                    link = href.strip()
                    break
                if href and not link:
                    link = href.strip()
        desc = _clean_text(
            elem.findtext("description")
            or elem.findtext(f"{atom_ns}summary")
            or elem.findtext(f"{atom_ns}content")
            or "",
            180,
        )
        pub = (
            elem.findtext("pubDate")
            or elem.findtext(f"{atom_ns}updated")
            or elem.findtext(f"{atom_ns}published")
            or ""
        ).strip()[:16]
        matched = _match_keywords(f"{title} {desc}", source["keywords"])
        if not matched:
            continue
        out.append(
            RawCandidate(
                source_id=source["id"],
                source_name=source["name"],
                title=title,
                url=link,
                snippet=desc or title,
                value_hint=matched[0].upper() if matched else "线索",
                published_at=pub,
                category_hint=source["category_hint"],
                regions=source["regions"],
                matched_keywords=matched,
                signal_score=_score_candidate(title, desc, matched),
            )
        )
    return out[:8]


COLLECTOR_DISPATCH = {
    "epic_official_api": _collect_epic_official,
    "gamerpower_api": _collect_gamerpower,
    "cheapshark_api": _collect_cheapshark,
    "hn_algolia": _collect_hn,
    "rss": _collect_rss,
}


def _fetch_one(src: dict[str, Any], timeout: int) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    fn = COLLECTOR_DISPATCH.get(src["kind"])
    if not fn:
        return ({"source_id": src["id"], "name": src["name"], "ok": False, "count": 0, "error": f"unknown kind {src['kind']}"}, [])
    try:
        items = fn(src, timeout=timeout)
        return (
            {"source_id": src["id"], "name": src["name"], "ok": True, "count": len(items)},
            [item.to_dict() for item in items],
        )
    except (urllib.error.URLError, TimeoutError, ValueError, ET.ParseError, OSError) as exc:
        return (
            {"source_id": src["id"], "name": src["name"], "ok": False, "count": 0, "error": str(exc)},
            [],
        )


def collect_all(
    source_ids: list[str] | None = None,
    timeout: int = 8,
) -> dict[str, Any]:
    """Concurrently fetch live daily perk leads from all configured non-US-card sources."""
    selected = [s for s in SOURCES if not source_ids or s["id"] in source_ids]
    candidates: list[dict[str, Any]] = []
    status_by_id: dict[str, dict[str, Any]] = {}

    with ThreadPoolExecutor(max_workers=10) as pool:
        futs = {pool.submit(_fetch_one, src, timeout): src["id"] for src in selected}
        for fut in as_completed(futs):
            st, items = fut.result()
            status_by_id[st["source_id"]] = st
            candidates.extend(items)

    statuses = [status_by_id[s["id"]] for s in selected if s["id"] in status_by_id]

    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for c in sorted(candidates, key=lambda x: x["signal_score"], reverse=True):
        key = (c.get("url") or c.get("title") or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(c)

    return {
        "collected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source_statuses": statuses,
        "candidate_count": len(unique),
        "candidates": unique,
    }
