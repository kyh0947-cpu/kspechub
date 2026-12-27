"""K-SpecHub 유입 통계 — SQLite 경량 로깅(/stats).

기록 원칙
---------
- IP 주소·User-Agent 원문은 저장하지 않는다. User-Agent 는 **봇 그룹**으로만 분류해 저장한다.
- 기록 대상 표면: `/compare/*`, `/item/*`, `/llms.txt`, `/llms-full.txt`, `/mcp`
  (MCP 는 요청 method 와 `tools/call` 툴 이름별로 집계).
- 저장 위치: 기본 `logs/stats.sqlite3` (환경변수 `STATS_DB_PATH` 로 변경 가능).
  Render 무료 플랜은 파일시스템이 임시(ephemeral)이므로 재배포·재시작 시 통계가 초기화된다.
  → `data/stats_seed.json`(누적 시드, 환경변수 `STATS_SEED_PATH` 로 변경 가능)을 읽어 /stats 에
    '이번 배포 세션(현재 DB)' vs '누적 기준(시드 + 현재 DB)'을 함께 표기한다.

집계 결과는 `GET /stats` (HTML) · `GET /stats?format=json` (JSON) 으로 볼 수 있다.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from normalizer import iso, now_kst

ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = ROOT / "logs" / "stats.sqlite3"
DEFAULT_SEED_PATH = ROOT / "data" / "stats_seed.json"

# User-Agent 부분 문자열 → 봇 그룹 (위에서부터 먼저 일치하는 그룹 채택)
BOT_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("OAI-SearchBot", ("oai-searchbot",)),
    ("ChatGPT-User", ("chatgpt-user",)),
    ("GPTBot", ("gptbot",)),
    ("PerplexityBot", ("perplexitybot",)),
    ("Perplexity-User", ("perplexity-user",)),
    ("Claude-SearchBot", ("claude-searchbot",)),
    ("ClaudeBot", ("claudebot",)),
    ("Claude-User", ("claude-user",)),
    ("Googlebot", ("googlebot", "google-inspectiontool", "googleother")),
    ("Bingbot", ("bingbot",)),
    ("Yeti", ("yeti",)),
    ("Daumoa", ("daumoa",)),
    ("Applebot", ("applebot",)),
    ("MCP_Client", ("mcp", "claude-code", "modelcontextprotocol")),
]

_API_CLI_HINTS = ("curl", "python", "httpx", "wget", "okhttp", "go-http-client", "node-fetch", "axios", "java")
_BROWSER_HINTS = ("mozilla", "chrome", "safari", "firefox", "edg/", "applewebkit")

# item_id 접두의 카테고리 약어(CATEGORY_SHORT) → 카테고리 slug
_SHORT_TO_SLUG = {
    "breaker": "circuit-breaker",
    "cable": "cable",
    "panel": "distribution-panel",
    "smps": "smps",
    "terminal": "terminal-block",
    "contactor": "magnetic-contactor",
    "relay": "relay-timer",
    "prelay": "protective-relay",
    "inverter": "inverter",
    "spd": "spd",
    "notice": "gov-support",
}

TRACKED_SURFACES = ("compare", "item", "llms", "llms_full", "mcp", "api")


def classify_bot(user_agent: str | None, path: str = "") -> str:
    """User-Agent 문자열을 봇 그룹 이름으로 분류한다(원문은 저장하지 않음)."""
    ua = (user_agent or "").lower()
    for label, needles in BOT_RULES:
        if any(n in ua for n in needles):
            return label
    is_browser = any(h in ua for h in _BROWSER_HINTS)
    if path.startswith("/mcp") and ua and not is_browser:
        return "MCP_Client"
    if any(h in ua for h in _API_CLI_HINTS):
        return "API/CLI"
    if is_browser:
        return "Human/Browser"
    return "Other"


def classify_surface(path: str) -> tuple[str | None, str | None, str | None]:
    """경로 → (표면, 카테고리, item_id). 추적 대상이 아니면 (None, None, None)."""
    if path.startswith("/compare/"):
        rest = path[len("/compare/"):]
        if rest.endswith(".md"):
            rest = rest[:-3]
        if rest and "/" not in rest:
            return "compare", rest, None
        return None, None, None
    if path.startswith("/item/"):
        rest = path[len("/item/"):]
        if rest.endswith(".md"):
            rest = rest[:-3]
        if rest:
            return "item", None, rest
        return None, None, None
    if path == "/llms.txt":
        return "llms", None, None
    if path == "/llms-full.txt":
        return "llms_full", None, None
    if path == "/mcp":
        return "mcp", None, None
    if path == "/api" or path.startswith("/api/"):
        return "api", None, None
    return None, None, None


def category_from_item_id(item_id: str | None) -> str | None:
    if not item_id:
        return None
    parts = item_id.split(":")
    if len(parts) >= 4 and parts[0] == "kspec":
        return _SHORT_TO_SLUG.get(parts[2])
    return None


class StatsStore:
    """SQLite 기반 유입 통계 저장소 (가벼운 append-only)."""

    def __init__(self, db_path: str | Path | None = None, seed_path: str | Path | None = None):
        env_path = os.environ.get("STATS_DB_PATH", "").strip()
        self.db_path = Path(db_path or env_path or DEFAULT_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        seed_env = os.environ.get("STATS_SEED_PATH", "").strip()
        self.seed_path = Path(seed_path or seed_env or DEFAULT_SEED_PATH)
        self.seed: dict[str, Any] | None = self._load_seed()
        self._lock = threading.Lock()
        self._init_schema()

    def _load_seed(self) -> dict[str, Any] | None:
        """data/stats_seed.json — 재배포로 DB 가 초기화되기 전 마지막 누적 스냅샷."""
        try:
            if self.seed_path and self.seed_path.exists():
                raw = json.loads(self.seed_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return raw
        except (OSError, json.JSONDecodeError):
            pass
        return None

    def _cumulative(self, total: int, mcp_total: int) -> dict[str, Any]:
        seed = self.seed or {}
        base = seed.get("cumulative") if isinstance(seed.get("cumulative"), dict) else {}
        try:
            seed_total = int(base.get("total_hits") or 0)
        except (TypeError, ValueError):
            seed_total = 0
        try:
            seed_mcp = int(base.get("mcp_requests") or 0)
        except (TypeError, ValueError):
            seed_mcp = 0
        return {
            "seed_loaded": bool(base), "seed_as_of": seed.get("as_of"),
            "total_hits": seed_total + int(total or 0),
            "mcp_requests": seed_mcp + int(mcp_total or 0),
            "note": "누적 기준 = data/stats_seed.json(시드) + 현재 DB(이번 배포 세션). 재배포 사이 유실 구간은 시드에 없으면 빠집니다.",
        }

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    date TEXT NOT NULL,
                    bot TEXT NOT NULL,
                    surface TEXT NOT NULL,
                    path TEXT NOT NULL,
                    category TEXT,
                    item_id TEXT,
                    status INTEGER,
                    mcp_method TEXT,
                    mcp_tool TEXT
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_hits_date ON hits(date)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_hits_bot ON hits(bot)")

    def record(self, *, ts: str, bot: str, surface: str, path: str, category: str | None = None,
               item_id: str | None = None, status: int | None = None,
               mcp_method: str | None = None, mcp_tool: str | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO hits (ts, date, bot, surface, path, category, item_id, status, mcp_method, mcp_tool) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ts, ts[:10], bot, surface, path[:300], category, (item_id or None) and item_id[:300],
                 status, mcp_method, mcp_tool),
            )

    def reset(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM hits")

    def summary(self, days: int | None = None, recent: int = 25) -> dict[str, Any]:
        where, params = "", []
        if days and days > 0:
            from datetime import timedelta

            cutoff = (now_kst() - timedelta(days=days - 1)).date().isoformat()
            where = " WHERE date >= ?"
            params = [cutoff]
        with self._connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM hits{where}", params).fetchone()[0]
            by_bot = [dict(r) for r in conn.execute(
                f"SELECT bot, COUNT(*) AS hits FROM hits{where} GROUP BY bot ORDER BY hits DESC, bot", params)]
            by_surface = [dict(r) for r in conn.execute(
                f"SELECT surface, COUNT(*) AS hits FROM hits{where} GROUP BY surface ORDER BY hits DESC", params)]
            by_day_rows = [dict(r) for r in conn.execute(
                f"SELECT date, bot, COUNT(*) AS hits FROM hits{where} GROUP BY date, bot ORDER BY date DESC", params)]
            top_categories = [dict(r) for r in conn.execute(
                f"SELECT category, COUNT(*) AS hits FROM hits{where}"
                f"{' AND' if where else ' WHERE'} category IS NOT NULL AND category != '' "
                "GROUP BY category ORDER BY hits DESC, category LIMIT 30", params)]
            top_items = [dict(r) for r in conn.execute(
                f"SELECT item_id, category, COUNT(*) AS hits FROM hits{where}"
                f"{' AND' if where else ' WHERE'} item_id IS NOT NULL AND item_id != '' "
                "GROUP BY item_id ORDER BY hits DESC, item_id LIMIT 25", params)]
            mcp_total = conn.execute(f"SELECT COUNT(*) FROM hits{where}{' AND' if where else ' WHERE'} surface = 'mcp'",
                                     params).fetchone()[0]
            mcp_methods = [dict(r) for r in conn.execute(
                f"SELECT COALESCE(mcp_method, '(none)') AS method, COUNT(*) AS hits FROM hits{where}"
                f"{' AND' if where else ' WHERE'} surface = 'mcp' GROUP BY method ORDER BY hits DESC", params)]
            mcp_tools = [dict(r) for r in conn.execute(
                f"SELECT mcp_tool AS tool, COUNT(*) AS hits FROM hits{where}"
                f"{' AND' if where else ' WHERE'} surface = 'mcp' AND mcp_tool IS NOT NULL AND mcp_tool != '' "
                "GROUP BY tool ORDER BY hits DESC", params)]
            recent_rows = [dict(r) for r in conn.execute(
                f"SELECT ts, bot, surface, path, category, item_id, status, mcp_method, mcp_tool FROM hits{where}"
                " ORDER BY id DESC LIMIT ?", [*params, recent])]
        by_day: dict[str, dict[str, Any]] = {}
        for r in by_day_rows:
            d = by_day.setdefault(r["date"], {"date": r["date"], "total": 0, "by_bot": {}})
            d["total"] += r["hits"]
            d["by_bot"][r["bot"]] = r["hits"]
        mcp = {"requests": mcp_total, "by_method": {m["method"]: m["hits"] for m in mcp_methods},
               "tools": {t["tool"]: t["hits"] for t in mcp_tools}}
        return {
            "generated_at": iso(),
            "days": days,
            "total_hits": total,
            "by_bot": {r["bot"]: r["hits"] for r in by_bot},
            "by_surface": {r["surface"]: r["hits"] for r in by_surface},
            "by_day": [by_day[d] for d in sorted(by_day.keys())],
            "top_categories": top_categories,
            "top_items": top_items,
            "mcp": mcp,
            "cumulative": self._cumulative(total, mcp_total),
            "recent": list(reversed(recent_rows)),
            "tracked_paths": ["/compare/*", "/item/*", "/llms.txt", "/llms-full.txt", "/mcp"],
            "privacy_note": "IP 주소·User-Agent 원문은 저장하지 않고 봇 그룹·경로·시각만 집계합니다.",
        }


def parse_days(value: Any) -> int | None:
    """쿼리 파라미터 days 를 안전하게 해석(1~365)."""
    if value is None or value == "":
        return None
    try:
        n = int(str(value))
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    return min(n, 365)


def classify_request(user_agent: str | None, path: str) -> dict[str, Any]:
    """미들웨어용 헬퍼: 표면 분류 + 봇 분류 + 카테고리 보정."""
    surface, category, item_id = classify_surface(path)
    bot = classify_bot(user_agent, path)
    if surface and category is None and item_id:
        category = category_from_item_id(item_id)
    return {"surface": surface, "category": category, "item_id": item_id, "bot": bot}
