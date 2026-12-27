"""Core data schema and validation for WoolRadar (全网薅羊毛雷达 - 每日版)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

CATEGORIES = {
    "ai_cloud": "AI / 云服务 / 开发者",
    "software_media": "软件 / 流媒体 / 游戏喜加一",
    "finance_cn": "国内银行 / 支付立减金",
    "hardware_deals": "数码硬件 / 国补神价",
}

REGIONS = {
    "global_us": "全球 / 海外区",
    "cn": "中国大陆",
    "edu": "学生 / 教育优惠",
}

PERK_TYPES = {
    "hidden_benefit": "隐藏联动权益",
    "free_credit": "免费额度 / 白嫖",
    "limited_drop": "限时喜加一",
    "cashback_bonus": "立减金 / 返现",
    "stack_discount": "叠加神价",
}

STATUSES = {
    "new": "今日新增",
    "expiring_soon": "即将过期",
    "active": "持续有效",
    "expired": "已失效/避坑",
}

USER_STACK_OPTIONS = [
    {"id": "google_ai_pro", "label": "Google AI Pro / Ultra", "group": "已有订阅"},
    {"id": "edu_email", "label": "高校学生 / .edu 邮箱", "group": "身份认证"},
    {"id": "github", "label": "GitHub 账号", "group": "开发者"},
    {"id": "cn_bank_pay", "label": "国内银行卡 / 微信支付宝", "group": "支付与地区"},
    {"id": "global_account", "label": "海外区账号（Google/Apple）", "group": "账号环境"},
    {"id": "taobao_88vip", "label": "淘宝 88VIP", "group": "已有订阅"},
    {"id": "apple_user", "label": "Apple 生态 / 京东账号", "group": "已有订阅"},
    {"id": "pc_gamer", "label": "Epic / Steam 游戏账号", "group": "已有订阅"},
]


@dataclass
class Perk:
    id: str
    title: str
    summary: str
    category: str
    perk_type: str
    regions: list[str]
    value_label: str
    estimated_value_usd: float
    status: str  # new | expiring_soon | active | expired
    difficulty: str  # easy | medium | hard
    prerequisites: list[str]
    stack_triggers: list[str]
    claim_steps: list[str]
    anti_trap_warning: str
    needs_cancel_reminder: bool = False
    default_cancel_days: int | None = None
    expires_at: str | None = None  # YYYY-MM-DD or None
    source_name: str = ""
    source_url: str = ""
    verified_at: str = ""  # YYYY-MM-DD
    first_seen_date: str = ""  # YYYY-MM-DD
    hot_score: int = 80
    tags: list[str] = field(default_factory=list)
    change_note: str = ""

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.id or not self.title:
            errors.append("id and title are required")
        if self.category not in CATEGORIES:
            errors.append(f"invalid category: {self.category}")
        if self.perk_type not in PERK_TYPES:
            errors.append(f"invalid perk_type: {self.perk_type}")
        if self.status not in STATUSES:
            errors.append(f"invalid status: {self.status}")
        if not self.regions or any(r not in REGIONS for r in self.regions):
            errors.append(f"invalid regions: {self.regions}")
        if self.difficulty not in {"easy", "medium", "hard"}:
            errors.append(f"invalid difficulty: {self.difficulty}")
        if self.expires_at:
            try:
                date.fromisoformat(self.expires_at)
            except ValueError:
                errors.append(f"invalid expires_at date: {self.expires_at}")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Perk":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        if "first_seen_date" not in filtered and "first_seen_week" in raw:
            filtered["first_seen_date"] = raw.get("verified_at") or ""
        return cls(**filtered)


def day_label(dt: date | None = None) -> str:
    return (dt or date.today()).isoformat()


def normalize_timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
