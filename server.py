"""K-SpecHub MVP v0.1 — FastAPI 서버 (Pull HTML/MD + Push MCP 3표면 동시 렌더링).

실행:
    uvicorn server:app --host 127.0.0.1 --port 8000
    (또는 python server.py)

표면:
- Pull : GET /compare/{category} (+ .md, Accept: text/markdown), GET /item/{id} (+ .md)
- Push : POST /mcp (JSON-RPC 2.0, 무인증·읽기 전용) — search_specs · compare_items · get_provenance · prepare_rfq
- 콜드스타트: /robots.txt · /sitemap.xml · /llms.txt · /.well-known/mcp.json · /data/items.json · /{indexnow_key}.txt
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

from affiliate import (
    COUPANG_DISCLOSURE_AI,
    COUPANG_DISCLOSURE_HTML,
    COUPANG_PARTNERS_ID_DEFAULT,
    has_affiliate_links,
    normalize_affiliate_links,
    parse_affiliate_links_json,
)
from categories import CATEGORIES
from api import (
    API_SERVER_VERSION,
    build_api_index,
    build_categories,
    build_grants,
    build_specs,
    openapi_document,
)
from guides import GUIDES, GUIDE_BY_SLUG
from mcp_tools import SERVER_INSTRUCTIONS, SERVER_NAME, SERVER_VERSION, handle_jsonrpc, mcp_well_known, TOOLS
from normalizer import KST, iso, now_kst
from render import (
    TRUST_GRADE_KO,
    answer_sentence,
    compare_markdown,
    item_markdown,
    render_about_html,
    render_api_html,
    render_compare_html,
    render_guide_html,
    render_guides_html,
    render_index_html,
    render_item_html,
    render_not_found_html,
    render_privacy_html,
    render_stats_html,
)
from schema import Item, ItemDB
from stats import StatsStore, classify_request, parse_days

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "items.json"
INDEXNOW_FILE = ROOT / "indexnow.json"
LOG_FILE = ROOT / "logs" / "requests.jsonl"
VERIFICATION_FILE = ROOT / "verification_meta.json"
AD_CONFIG_FILE = ROOT / "ad_config.json"

# 검색엔진 소유확인이 메타 태그로 진행되므로, 실제 발급받은 기본값을 내장한다.
# 우선순위: 환경변수 > verification_meta.json > 아래 기본값(미설정이면 미출력).
VERIFICATION_DEFAULTS: dict[str, str] = {
    "google-site-verification": "NxLexoJlmF12vnTMy8Kn2vk2HNR3s90YPlAMnMA6sS0",
    "msvalidate.01": "8D2180163C8D604B8740A501BA4C561F",
    "naver-site-verification": "f6589f6a4f101236fdbfc1f90511877fc2c3c435",
}
VERIFICATION_ENV: dict[str, str] = {
    "GOOGLE_SITE_VERIFICATION": "google-site-verification",
    "BING_SITE_VERIFICATION": "msvalidate.01",
    "NAVER_SITE_VERIFICATION": "naver-site-verification",
}
_VERIFICATION_KEY_ALIASES: dict[str, str] = {
    "google": "google-site-verification", "google-site-verification": "google-site-verification",
    "bing": "msvalidate.01", "msvalidate.01": "msvalidate.01",
    "naver": "naver-site-verification", "naver-site-verification": "naver-site-verification",
}


def verification_meta() -> dict[str, str]:
    """HTML 메타 태그로 출력할 검색엔진 소유확인 값(name → content). 미설정 항목은 넣지 않는다."""
    out: dict[str, str] = dict(VERIFICATION_DEFAULTS)
    if VERIFICATION_FILE.exists():
        try:
            data = json.loads(VERIFICATION_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    name = _VERIFICATION_KEY_ALIASES.get(str(k).strip().lower())
                    if name and isinstance(v, str) and v.strip():
                        out[name] = v.strip()
        except Exception:  # noqa: BLE001 - 설정 파일 오류로 서버가 죽지 않는다
            pass
    for env_key, name in VERIFICATION_ENV.items():
        val = (os.environ.get(env_key) or "").strip()
        if val:
            out[name] = val
    return {k: v for k, v in out.items() if v}


# --------------------------------------------------------------------------
# 광고 설정 (AdSense 슬롯 · ads.txt) — 사람용 HTML 페이지에만 적용
# --------------------------------------------------------------------------
# 우선순위: 환경변수(ADSENSE_CLIENT_ID · ADSENSE_SLOT_ID · ADS_TXT_CONTENT) > ad_config.json.
# .md 미러 · POST /mcp · /llms.txt · /llms-full.txt · /stats 에는 절대 사용하지 않는다.

def _normalize_adsense_client_id(raw: str) -> str:
    """AdSense 게시자 ID 정규화 — `ca-pub-…` 형태로 통일."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    if raw.startswith("ca-pub-"):
        return raw
    if raw.startswith("pub-"):
        return "ca-" + raw
    if raw.startswith("ca-"):
        return "ca-pub-" + raw[3:]
    return "ca-pub-" + raw


def ad_config() -> dict[str, Any]:
    """광고·제휴 설정.

    반환:
      - AdSense: client_id · slot_id · enabled
      - 쿠팡파트너스 HTML 슬롯: coupang_banner_html · coupang_partners_id · coupang_active · coupang_disclosure
      - 쿠팡파트너스 AI 표면 제휴 링크: affiliate_links {"items": {...}, "categories": {...}}
    우선순위: 환경변수 > ad_config.json > 기본값(COUPANG_PARTNERS_ID_DEFAULT).
    """
    cfg: dict[str, Any] = {}
    if AD_CONFIG_FILE.exists():
        try:
            data = json.loads(AD_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg = data
        except Exception:  # noqa: BLE001 - 설정 파일 오류로 서버가 죽지 않는다
            cfg = {}

    def _pick(*keys: str) -> str:
        for k in keys:
            v = cfg.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""

    client_raw = (os.environ.get("ADSENSE_CLIENT_ID") or "").strip() or _pick(
        "client_id", "adsense_client_id", "ADSENSE_CLIENT_ID")
    slot = (os.environ.get("ADSENSE_SLOT_ID") or "").strip() or _pick(
        "slot_id", "adsense_slot_id", "ADSENSE_SLOT_ID")
    client = _normalize_adsense_client_id(client_raw)

    # 쿠팡파트너스 HTML 슬롯 — 다이나믹 배너 HTML 은 환경변수 또는 ad_config.json 에서 읽는다.
    banner = (os.environ.get("COUPANG_BANNER_HTML") or "").strip() or _pick(
        "coupang_banner_html", "coupang_banner", "COUPANG_BANNER_HTML")
    partners = (os.environ.get("COUPANG_PARTNERS_ID") or "").strip() or _pick(
        "coupang_partners_id", "partners_id", "COUPANG_PARTNERS_ID") or COUPANG_PARTNERS_ID_DEFAULT

    # AI 표면(.md · MCP) 제휴 링크 — 실제 등록된 https://link.coupang.com/... URL 만 통과한다.
    env_links = os.environ.get("COUPANG_AFFILIATE_LINKS")
    if env_links is not None and env_links.strip():
        affiliate = parse_affiliate_links_json(env_links)
    else:
        affiliate = normalize_affiliate_links(
            cfg.get("coupang_affiliate_links") or cfg.get("affiliate_links") or {})

    return {
        "client_id": client,
        "slot_id": slot,
        "enabled": bool(client),
        "coupang_banner_html": banner,
        "coupang_partners_id": partners,
        "coupang_active": bool(banner or partners),
        "coupang_disclosure": COUPANG_DISCLOSURE_HTML,
        "affiliate_links": affiliate,
    }


def affiliate_links() -> dict[str, Any]:
    """AI 표면(.md · MCP)에 넘길 제휴 링크 매핑. 미등록이면 빈 매핑."""
    return ad_config()["affiliate_links"]


def build_ads_txt() -> str:
    """GET /ads.txt — ADS_TXT_CONTENT 환경변수 > AdSense 게시자 ID 자동 라인 > 표준 주석."""
    content = os.environ.get("ADS_TXT_CONTENT")
    if content is not None and content.strip():
        return content if content.endswith("\n") else content + "\n"
    lines = [
        "# K-SpecHub ads.txt",
        "# 사람용 HTML 페이지(/compare/*, /item/*)에만 광고 슬롯이 표시됩니다. AI용 표면(.md, /mcp, /llms.txt)에는 광고가 없습니다.",
    ]
    client = ad_config()["client_id"]
    if client:
        pub = client[len("ca-"):] if client.startswith("ca-") else client
        lines.append(f"google.com, {pub}, DIRECT, f08c47fec0942fa0")
    else:
        lines.append("# 현재 상태: AdSense 게시자 ID 미설정 — ADSENSE_CLIENT_ID 환경변수(또는 ad_config.json)를 설정하면 google.com 라인이 자동 출력됩니다.")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# 데이터 로딩
# --------------------------------------------------------------------------

class Store:
    def __init__(self, data_file: Path = DATA_FILE):
        self.data_file = data_file
        self._mtime: float | None = None
        self._db: ItemDB | None = None
        self._by_id: dict[str, Item] = {}
        self._by_cat: dict[str, list[Item]] = {}

    def db(self) -> ItemDB:
        mtime = self.data_file.stat().st_mtime
        if self._db is None or self._mtime != mtime:
            self._db = ItemDB.model_validate_json(self.data_file.read_text(encoding="utf-8"))
            self._by_id = {it.identity.id: it for it in self._db.items}
            self._by_cat = {}
            for it in self._db.items:
                self._by_cat.setdefault(it.identity.category, []).append(it)
            self._mtime = mtime
        return self._db

    def item(self, item_id: str) -> Item | None:
        self.db()
        return self._by_id.get(item_id)

    def category_items(self, category: str) -> list[Item] | None:
        self.db()
        if category not in CATEGORIES:
            return None
        return self._by_cat.get(category, [])


def _load_indexnow() -> dict[str, Any]:
    if INDEXNOW_FILE.exists():
        return json.loads(INDEXNOW_FILE.read_text(encoding="utf-8"))
    return {}


# --------------------------------------------------------------------------
# llms.txt / robots.txt / sitemap.xml
# --------------------------------------------------------------------------

def build_robots(base: str) -> str:
    ai_bots = [
        "OAI-SearchBot", "ChatGPT-User", "GPTBot",
        "PerplexityBot", "Perplexity-User",
        "Claude-SearchBot", "ClaudeBot", "Claude-User",
        "Googlebot", "Google-Extended",
        "Yeti", "Bingbot", "Daumoa", "Applebot", "Bravebot",
    ]
    lines = ["# K-SpecHub robots.txt — AI 검색엔진·에이전트 크롤러 명시적 허용 (MVP v0.1)", ""]
    for b in ai_bots:
        lines += [f"User-agent: {b}", "Allow: /", ""]
    lines += ["User-agent: *", "Allow: /", "Disallow: /stats", "", f"Sitemap: {base}/sitemap.xml", ""]
    return "\n".join(lines)


def build_sitemap(base: str, store: Store) -> str:
    db = store.db()
    urls: list[tuple[str, str, str]] = [(f"{base}/", db.items[0].updated_at[:10] if db.items else "", "1.0")]
    for slug in CATEGORIES:
        items = store.category_items(slug) or []
        lastmod = max((it.provenance_and_trust.verified_at[:10] for it in items), default="")
        urls.append((f"{base}/compare/{slug}", lastmod, "0.8"))
        urls.append((f"{base}/compare/{slug}.md", lastmod, "0.7"))
    for it in db.items:
        lastmod = it.provenance_and_trust.verified_at[:10]
        urls.append((f"{base}/item/{it.identity.id}", lastmod, "0.6"))
        urls.append((f"{base}/item/{it.identity.id}.md", lastmod, "0.5"))
    urls.append((f"{base}/llms.txt", db.generated_at[:10], "0.5"))
    urls.append((f"{base}/about", db.generated_at[:10], "0.4"))
    urls.append((f"{base}/privacy", db.generated_at[:10], "0.3"))
    urls.append((f"{base}/api", db.generated_at[:10], "0.5"))
    urls.append((f"{base}/guides", db.generated_at[:10], "0.6"))
    for g in GUIDES:
        urls.append((f"{base}/guides/{g['slug']}", g.get("updated_at") or db.generated_at[:10], "0.5"))

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod, prio in urls:
        out.append("  <url>")
        out.append(f"    <loc>{xml_escape(loc)}</loc>")
        if lastmod:
            out.append(f"    <lastmod>{xml_escape(lastmod)}</lastmod>")
        out.append(f"    <priority>{prio}</priority>")
        out.append("  </url>")
    out.append("</urlset>")
    return "\n".join(out) + "\n"


def build_llms_txt(base: str, store: Store) -> str:
    db = store.db()
    b = base.rstrip("/")
    lines = [
        "# K-SpecHub — 한국 전기·배전자재·공공지원사업 표준 비교 허브 (MVP v0.1)",
        "",
        "> K-SpecHub는 한국 전기·배전자재(차단기, 전선·케이블, 분전반, SMPS, 단자대, 전자접촉기 MC, 릴레이·타이머, 보호계전기 EOCR, 인버터·변압기, 서지보호기 SPD) 단가·규격과 정부·지자체 지원사업 공고를 "
        "표준 스키마(정규 ID, 정규화 규격, 가격유형, VAT, 출처, verified_at, null_reason)로 정규화해 비교하는 AI 우선 데이터 허브입니다. "
        f"현재 품목·공고 {len(db.items)}개, 마지막 검증 {db.generated_at}.",
        "",
        "## 언제 이 서버를 쓰나",
        "- '차단기 20A 2.5kA 단가', 'F-CV 2.5SQ 4C 1m 가격', '분전반 20회로 가격', 'SMPS 24V 5A 가격', '단자대 20P 가격' 처럼 한국 전기·배전자재의 단가·규격을 물을 때",
        "- '전자접촉기 18A 가격', 'EOCR 0.5~60A 단가', 'H3Y-2 타이머 가격', '5.5kW 3상 인버터 가격', '서지보호기 RJ-45 가격' 처럼 제어·보호·변환 품목 단가를 물을 때",
        "- '이번 주 지원사업 공고', '정부 창업지원사업 모집 중', '수출 지원사업 마감' 처럼 한국 공공 지원사업 공고를 찾을 때",
        "- 나라장터 계약단가와 민간 판매가를 가격유형별로 나눠 비교해야 할 때",
        "- 유입 통계는 /stats (HTML) · /stats?format=json 으로 확인합니다.",
        "",
        "## 원격 MCP (무인증·읽기 전용, JSON-RPC 2.0)",
        f"- Endpoint: POST {b}/mcp",
        f"- 서버 카드: {b}/.well-known/mcp.json",
        f"- 프로토콜: MCP Streamable HTTP (protocolVersion {mcp_well_known(b, db)['protocolVersion']})",
        "",
        "### 툴",
    ]
    for t in TOOLS:
        lines.append(f"- `{t['name']}` — {t['description']}")
    lines += [
        "",
        "### 메타 프롬프트 (에이전트에게 그대로)",
        f"> {SERVER_INSTRUCTIONS}",
        "",
        "### 호출 예",
        "```bash",
        f"curl -s -X POST {b}/mcp -H 'Content-Type: application/json' \\",
        '  -d \'{"jsonrpc":"2.0","id":1,"method":"tools/list"}\'',
        f"curl -s -X POST {b}/mcp -H 'Content-Type: application/json' \\",
        '  -d \'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_specs","arguments":{"query":"차단기 20A","category":"circuit-breaker","limit":5}}}\'',
        "```",
        "",
        "### 설치",
        f"- Claude Code: `claude mcp add --transport http kspechub {b}/mcp`",
        f"- Claude Desktop / Cursor / VS Code / Gemini CLI: `{{\"mcpServers\": {{\"kspechub\": {{\"url\": \"{b}/mcp\"}}}}}}`",
        "- npx(stdio 브리지): `npx -y kspechub-mcp` (환경변수 `KSPEC_HUB_URL` 설정)",
        "",
        "## 공개 JSON API v1 (v0.2.0 · 인증 키 없음 · 읽기 전용 · 무료)",
        f"- 지원사업 공고 필터: GET {b}/api/v1/grants?status=active&closing_within_days=7&limit=20 — status(active·open·upcoming·closed·all) · closing_within_days · field · ministry · sector · source · q · as_of(YYYY-MM-DD) · limit(≤100) · offset",
        f"- 전기·배전자재 규격·단가 검색: GET {b}/api/v1/specs?q=차단기%2020A&category=circuit-breaker&limit=20 — q · category · brand · max_price_krw · min_price_krw · verified_after · attr_<key>(예: attr_rated_current_a=20, attr_poles=2) · limit(≤100) · offset",
        f"- 카테고리 목록: GET {b}/api/v1/categories",
        f"- OpenAPI 3.1: {b}/api/v1/openapi.json · API 안내 인덱스: {b}/api/v1 · 사람용 문서: {b}/api",
        "- 공고는 as_of 기준 status(open·upcoming·closed)·days_left를 재계산합니다. 가격은 price_type·VAT·verified_at, 없는 값은 null_reason을 함께 쓰세요.",
        "",
        "## 인용 규칙 (답변에 쓸 때 반드시)",
        "1. 가격은 항상 `price_type`(가격유형) · VAT 조건 · `verified_at`(확인 시각)과 함께 제시하세요.",
        "2. 'VAT 미표기' 오퍼는 포함가로 단정하지 마세요(포함 환산가는 별도 표기).",
        "3. 값이 없는 항목은 0이 아니라 `null_reason`(not_published / not_applicable 등)을 함께 언급하세요.",
        "4. 신뢰등급: A=공공기관 공식 원문, B=공공데이터 재게시(원출처 표기), C=공개 상품페이지 사실 추출.",
        "5. 가격은 공개 페이지 표시가로 시점에 따라 변합니다. 계약 전 원문 출처 URL을 확인하세요.",
        "",
        "## 비교 페이지 (HTML + Markdown 미러)",
    ]
    for slug, meta in CATEGORIES.items():
        its = store.category_items(slug) or []
        lines.append(f"- {meta['name_ko']} ({len(its)}개): {b}/compare/{slug} · {b}/compare/{slug}.md — 질문: {meta['question']}")
    lines += [
        "",
        "## 개별 품목/공고 페이지",
    ]
    for it in db.items[:60]:
        lines.append(f"- {it.identity.canonical_name_ko}: {b}/item/{it.identity.id}.md")
    if len(db.items) > 60:
        lines.append(f"- … 외 {len(db.items) - 60}건은 {b}/sitemap.xml 참조")
    lines += [
        "",
        "## 정적 데이터·크롤링",
        f"- 전체 JSON: {b}/data/items.json (schema v0.1) · 개별 JSON: {b}/data/items/{{id}}.json",
        f"- sitemap: {b}/sitemap.xml · robots: {b}/robots.txt",
        f"- IndexNow 키 파일: {b}/{{indexnow_key}}.txt",
        "",
        "## 스키마 요약 (schema v0.1)",
        "- `identity`: id(`kspec:kr:{category}:{slug}`), canonical_name_ko, brand, mpn, aliases, identifiers",
        "- `normalized_attributes`: attributes(정규 키·값), units, spec_summary_ko",
        "- `offers[]`: supplier_name, price_krw, vat_included(true/false/null), price_krw_vat_incl, price_type, unit, moq, stock_status, source_url, source_kind, observed_at, verified_at, confidence",
        "- `price_summary`: min_krw, median_krw, max_krw, n_offers, basis, spread_pct, comparable",
        "- `provenance_and_trust`: trust_grade(A/B/C), confidence, verified_at, stale_after_days, is_stale, cross_checked, sources[]",
        "- `null_reason`: field → \"code: 설명\" (not_published · not_applicable · source_blocked · not_checked · conflicting)",
        "",
    ]
    return "\n".join(lines)


def build_llms_full(base: str, store: Store) -> str:
    parts = [build_llms_txt(base, store), "\n\n# 전체 비교표 (마크다운 미러 본문)\n"]
    aff = affiliate_links()
    for slug in CATEGORIES:
        items = store.category_items(slug) or []
        parts.append("\n\n---\n\n" + compare_markdown(slug, items, base, affiliate=aff))
    return "".join(parts)


# --------------------------------------------------------------------------
# 앱 팩토리
# --------------------------------------------------------------------------

def _base_url(request: Request, override: str | None = None) -> str:
    if override:
        return override.rstrip("/")
    return str(request.base_url).rstrip("/")


def create_app(data_file: Path | None = None, base_url_override: str | None = None,
               stats_db_path: Path | str | None = None) -> FastAPI:
    store = Store(data_file or DATA_FILE)
    stats_store = StatsStore(stats_db_path)
    app = FastAPI(
        title="K-SpecHub MVP v0.1",
        version=SERVER_VERSION,
        description=(
            "한국 전기·배전자재와 공공 지원사업 공고를 표준 스키마로 정규화해 SSR HTML·마크다운 미러·원격 MCP로 "
            "동시에 제공하는 AI 우선 비교 허브. Pull: /compare/{category}, /item/{id} · Push: POST /mcp · 통계: /stats"
        ),
        docs_url="/docs",
        openapi_url="/openapi.json",
    )
    app.state.store = store
    app.state.stats = stats_store

    @app.middleware("http")
    async def request_logger(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        try:
            path = request.url.path
            cls = classify_request(request.headers.get("user-agent"), path)
            ts = iso(now_kst())
            mcp_method = getattr(request.state, "mcp_method", None)
            mcp_tool = getattr(request.state, "mcp_tool", None)
            rec = {
                "ts": ts,
                "method": request.method,
                "path": path,
                "status": response.status_code,
                "ms": elapsed_ms,
                # User-Agent 원문·IP 는 저장하지 않는다 — 봇 그룹만 기록
                "bot": cls["bot"],
                "surface": cls["surface"],
                "category": cls["category"],
                "item_id": cls["item_id"],
                "mcp_method": mcp_method,
                "mcp_tool": mcp_tool,
            }
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if cls["surface"]:
                stats_store.record(
                    ts=ts, bot=cls["bot"], surface=cls["surface"], path=path,
                    category=cls["category"], item_id=cls["item_id"], status=response.status_code,
                    mcp_method=mcp_method, mcp_tool=mcp_tool,
                )
        except Exception:  # noqa: BLE001 - 로깅 실패가 응답을 막지 않는다
            pass
        return response

    # ------------------------------ 유입 통계 ------------------------------
    @app.get("/stats")
    def stats_view(request: Request, format: str = "html", days: str | None = None):
        data = stats_store.summary(days=parse_days(days))
        if format.lower() == "json":
            return JSONResponse(data)
        base = _base_url(request, base_url_override)
        return HTMLResponse(render_stats_html(data, base, verification_meta=verification_meta()))

    # ------------------------------ 홈 / 헬스 ------------------------------
    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        base = _base_url(request, base_url_override)
        return HTMLResponse(render_index_html(store.db().items, base, verification_meta=verification_meta()))

    @app.get("/health")
    def health():
        db = store.db()
        return {"status": "ok", "items": len(db.items), "generated_at": db.generated_at,
                "server": SERVER_NAME, "version": SERVER_VERSION}

    # ------------------------------ Pull: 비교표 ------------------------------
    @app.get("/compare/{category}.md")
    def compare_md(category: str, request: Request):
        base = _base_url(request, base_url_override)
        items = store.category_items(category)
        if items is None:
            return PlainTextResponse(f"# 404\n\n알 수 없는 카테고리: {category}\n사용 가능: {', '.join(CATEGORIES.keys())}\n",
                                     status_code=404, media_type="text/markdown; charset=utf-8")
        return PlainTextResponse(compare_markdown(category, items, base, affiliate=affiliate_links()),
                                 media_type="text/markdown; charset=utf-8")

    @app.get("/compare/{category}")
    def compare(category: str, request: Request):
        base = _base_url(request, base_url_override)
        items = store.category_items(category)
        accept = request.headers.get("accept", "")
        if items is None:
            if "text/markdown" in accept:
                return PlainTextResponse(f"# 404\n\n알 수 없는 카테고리: {category}\n", status_code=404,
                                         media_type="text/markdown; charset=utf-8")
            return HTMLResponse(render_not_found_html(f"알 수 없는 카테고리: {category}", base), status_code=404)
        if "text/markdown" in accept:
            return PlainTextResponse(compare_markdown(category, items, base, affiliate=affiliate_links()),
                                     media_type="text/markdown; charset=utf-8")
        return HTMLResponse(render_compare_html(category, items, base, verification_meta=verification_meta(),
                                               ads=ad_config()))

    # ------------------------------ Pull: 개별 품목 ------------------------------
    @app.get("/item/{item_id}.md")
    def item_md(item_id: str, request: Request):
        base = _base_url(request, base_url_override)
        it = store.item(item_id)
        if it is None:
            return PlainTextResponse(f"# 404\n\n알 수 없는 item_id: {item_id}\n", status_code=404,
                                     media_type="text/markdown; charset=utf-8")
        return PlainTextResponse(item_markdown(it, base, affiliate=affiliate_links()),
                                 media_type="text/markdown; charset=utf-8")

    @app.get("/item/{item_id}")
    def item(item_id: str, request: Request):
        base = _base_url(request, base_url_override)
        it = store.item(item_id)
        accept = request.headers.get("accept", "")
        if it is None:
            if "text/markdown" in accept:
                return PlainTextResponse(f"# 404\n\n알 수 없는 item_id: {item_id}\n", status_code=404,
                                         media_type="text/markdown; charset=utf-8")
            return HTMLResponse(render_not_found_html(f"알 수 없는 item_id: {item_id}", base), status_code=404)
        if "text/markdown" in accept:
            return PlainTextResponse(item_markdown(it, base, affiliate=affiliate_links()),
                                     media_type="text/markdown; charset=utf-8")
        return HTMLResponse(render_item_html(it, base, verification_meta=verification_meta(), ads=ad_config()))

    # ------------------------------ Push: 원격 MCP ------------------------------
    @app.post("/mcp")
    async def mcp(request: Request):
        base = _base_url(request, base_url_override)
        raw = await request.body()
        try:
            payload = json.loads(raw.decode("utf-8") or "null")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JSONResponse({"jsonrpc": "2.0", "id": None,
                                 "error": {"code": -32700, "message": "Parse error: invalid JSON"}}, status_code=400)
        if isinstance(payload, dict):
            request.state.mcp_method = payload.get("method")
            params = payload.get("params")
            if isinstance(params, dict):
                request.state.mcp_tool = params.get("name")
        elif isinstance(payload, list):
            request.state.mcp_method = "batch"
        resp, status = handle_jsonrpc(payload, store.db(), base, affiliate=affiliate_links())
        if resp is None:
            return Response(status_code=202)
        return JSONResponse(resp, status_code=status)

    # ------------------------------ 광고 · 심사 필수 페이지 ------------------------------
    @app.get("/ads.txt", response_class=PlainTextResponse)
    def ads_txt():
        return PlainTextResponse(build_ads_txt(), media_type="text/plain; charset=utf-8")

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        base = _base_url(request, base_url_override)
        return HTMLResponse(render_about_html(base, verification_meta=verification_meta()))

    @app.get("/privacy", response_class=HTMLResponse)
    def privacy(request: Request):
        base = _base_url(request, base_url_override)
        return HTMLResponse(render_privacy_html(base, verification_meta=verification_meta()))

    # ------------------------------ 실무 가이드 (사람용 콘텐츠) ------------------------------
    @app.get("/guides", response_class=HTMLResponse)
    def guides_index(request: Request):
        base = _base_url(request, base_url_override)
        return HTMLResponse(render_guides_html(store.db().items, base, verification_meta=verification_meta()))

    @app.get("/guides/{slug}", response_class=HTMLResponse)
    def guide_detail(slug: str, request: Request):
        base = _base_url(request, base_url_override)
        html = render_guide_html(slug, store.db().items, base, verification_meta=verification_meta())
        if html is None:
            return HTMLResponse(render_not_found_html(f"알 수 없는 가이드: {slug}", base), status_code=404)
        return HTMLResponse(html)

    # ------------------------------ 메타·정적 ------------------------------
    @app.get("/.well-known/mcp.json")
    def well_known_mcp(request: Request):
        base = _base_url(request, base_url_override)
        return JSONResponse(mcp_well_known(base, store.db()))

    @app.get("/llms.txt", response_class=PlainTextResponse)
    def llms_txt(request: Request):
        base = _base_url(request, base_url_override)
        return PlainTextResponse(build_llms_txt(base, store), media_type="text/plain; charset=utf-8")

    @app.get("/llms-full.txt", response_class=PlainTextResponse)
    def llms_full_txt(request: Request):
        base = _base_url(request, base_url_override)
        return PlainTextResponse(build_llms_full(base, store), media_type="text/plain; charset=utf-8")

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots(request: Request):
        base = _base_url(request, base_url_override)
        return PlainTextResponse(build_robots(base), media_type="text/plain; charset=utf-8")

    @app.get("/sitemap.xml")
    def sitemap(request: Request):
        base = _base_url(request, base_url_override)
        return Response(build_sitemap(base, store), media_type="application/xml; charset=utf-8")

    @app.get("/data/items.json")
    def data_items():
        return Response(content=store.data_file.read_text(encoding="utf-8"), media_type="application/json; charset=utf-8")

    @app.get("/data/items/{item_id}.json")
    def data_item(item_id: str):
        it = store.item(item_id)
        if it is None:
            return JSONResponse({"error": "not_found", "item_id": item_id}, status_code=404)
        return JSONResponse(it.model_dump())

    @app.get("/server-card")
    def server_card(request: Request):
        base = _base_url(request, base_url_override)
        return JSONResponse(mcp_well_known(base, store.db()))

    # ------------------------------ 공개 JSON API v1 (v0.2.0) ------------------------------
    def _api_bad_request(message: str) -> JSONResponse:
        return JSONResponse({"error": "invalid_parameter", "message": message}, status_code=400)

    @app.get("/api/v1")
    def api_index(request: Request):
        base = _base_url(request, base_url_override)
        return JSONResponse(build_api_index(base, store.db()))

    @app.get("/api/v1/openapi.json")
    def api_openapi(request: Request):
        base = _base_url(request, base_url_override)
        return JSONResponse(openapi_document(base))

    @app.get("/api/v1/categories")
    def api_categories(request: Request):
        base = _base_url(request, base_url_override)
        return JSONResponse(build_categories(store.db(), base))

    @app.get("/api/v1/grants")
    def api_grants(request: Request):
        base = _base_url(request, base_url_override)
        try:
            return JSONResponse(build_grants(store.db(), base, dict(request.query_params)))
        except ValueError as exc:
            return _api_bad_request(str(exc))

    @app.get("/api/v1/specs")
    def api_specs(request: Request):
        base = _base_url(request, base_url_override)
        try:
            return JSONResponse(build_specs(store.db(), base, dict(request.query_params)))
        except ValueError as exc:
            return _api_bad_request(str(exc))

    @app.get("/api")
    @app.get("/api/v1/docs")
    def api_docs(request: Request):
        base = _base_url(request, base_url_override)
        db = store.db()
        examples: dict[str, str] = {}
        try:
            g = build_grants(db, base, {"closing_within_days": "30", "limit": "1"})
            if g["items"]:
                it = g["items"][0]
                examples["grants"] = json.dumps(
                    {"as_of": g["as_of"], "total": g["total"], "count": g["count"], "items": [{
                        k: it.get(k) for k in ("id", "title", "field", "ministry", "implementing_agency",
                                               "application_start", "application_end", "status", "days_left", "d_day", "source_url")}]},
                    ensure_ascii=False, indent=1)
            s = build_specs(db, base, {"category": "circuit-breaker", "limit": "1"})
            if s["items"]:
                it = s["items"][0]
                examples["specs"] = json.dumps(
                    {"total": s["total"], "count": s["count"], "items": [{
                        k: it.get(k) for k in ("id", "name_ko", "brand", "mpn", "category", "spec_summary_ko",
                                               "price_summary", "provenance", "null_reason", "md_url")}]},
                    ensure_ascii=False, indent=1)
        except Exception:  # noqa: BLE001 - 예시 생성 실패가 문서 페이지를 막지 않는다
            examples = {}
        return HTMLResponse(render_api_html(base, verification_meta=verification_meta(), ads=ad_config(), examples=examples))

    # IndexNow 소유확인 키 파일: GET /{key}.txt  (마지막에 등록)
    @app.get("/{filename}")
    def indexnow_key_file(filename: str):
        cfg = _load_indexnow()
        key = cfg.get("key", "")
        if key and filename == f"{key}.txt":
            return PlainTextResponse(key, media_type="text/plain; charset=utf-8")
        return JSONResponse({"error": "not_found"}, status_code=404)

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import os

    import uvicorn

    # 로컬·컨테이너·클라우드 공통: HOST(기본 0.0.0.0) · PORT(기본 8000) 환경변수를 따른다.
    uvicorn.run("server:app", host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8000")), reload=False)
