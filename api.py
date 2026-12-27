"""K-SpecHub 공개 읽기 전용 JSON API v1 (v0.2.0).

0원·무인 원칙의 리드/수익 기반:
- GET /api/v1/grants     — 지원사업 공고(활성·마감 예정·마감) 필터 API
- GET /api/v1/specs      — 전기·배전자재 규격·단가 검색 JSON API
- GET /api/v1/categories — 카테고리 목록
- GET /api/v1            — API 안내(엔드포인트 목록)
- GET /api/v1/openapi.json — OpenAPI 3.1 문서
- GET /api               — 사람용 API 문서 HTML (/api/v1/docs 동일)

인증 키 없음 · 읽기 전용 · 비용 없음. 데이터의 출처·검증시각·null_reason 규약은
MCP·HTML·마크다운 미러와 동일하다(schema v0.1).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from categories import CATEGORIES
from mcp_tools import _match_filter, _search_blob, _tokenize
from normalizer import KST
from schema import Item, ItemDB

API_VERSION = "v1"
API_SERVER_VERSION = "0.2.0"
MAX_LIMIT = 100
DEFAULT_LIMIT = 20
GRANT_STATUSES = ("active", "open", "upcoming", "closed", "all")

ATTRIBUTION = (
    "Data: K-SpecHub public API v1 (https://kspechub-5usd.onrender.com) — Korean electrical & distribution "
    "material specs/prices and public grant notices, normalized to schema v0.1. Quote price_type, VAT flag "
    "and verified_at together; null_reason explains missing values. Verify the original source URL before "
    "any purchase or application."
)

# 필드 설명(문서·OpenAPI 공용)
FIELD_NOTES: dict[str, str] = {
    "id": "정규 ID (kspec:kr:{category}:{slug})",
    "status": "as_of 기준으로 계산한 접수 상태: open(접수중) · upcoming(접수예정) · closed(마감) · unknown",
    "days_left": "as_of 기준 마감까지 남은 일수(음수 = 마감 후). 마감일 미표기면 null",
    "d_day": "D-{n} / D+{n} 표기",
    "application_start": "접수 시작일 (YYYY-MM-DD)",
    "application_end": "접수 마감일 (YYYY-MM-DD)",
    "verified_at": "마지막 확인 시각 (ISO-8601, +09:00)",
    "trust_grade": "A=공공기관 공식 원문 · B=공공데이터 재게시 · C=공개 상품페이지 사실 추출",
    "price_type": "종합쇼핑몰 단가 · 제3자단가계약 · MAS · 계약단가 · 민간 소매 표시가 등",
    "vat_included": "true면 표시가에 VAT 포함, false면 VAT 별도(price_krw_vat_incl 참고), null이면 VAT 미표기",
    "null_reason": "값이 없는 항목의 사유 (not_published · not_applicable · source_blocked · not_checked · conflicting)",
    "provenance": "출처 URL·관측/검증 시각·신뢰등급·신선도(stale_after_days, is_stale)",
}


def _parse_as_of(raw: str | None) -> date:
    if raw:
        try:
            return date.fromisoformat(raw.strip())
        except ValueError as exc:
            raise ValueError("as_of must be a date in YYYY-MM-DD format") from exc
    return datetime.now(KST).date()


def _parse_int(raw: Any, name: str, default: int | None = None, minimum: int | None = None,
               maximum: int | None = None) -> int | None:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = int(str(raw).strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if minimum is not None and v < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and v > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return v


def _date_or_none(raw: Any) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def grant_status(attrs: dict[str, Any], as_of: date) -> tuple[str, int | None]:
    """공고 접수 상태를 as_of 기준으로 다시 계산한다(원문 수집 시 D-day 표기에 의존하지 않음)."""
    start = _date_or_none(attrs.get("application_start"))
    end = _date_or_none(attrs.get("application_end"))
    if end is None:
        return "unknown", None
    days_left = (end - as_of).days
    if end < as_of:
        return "closed", days_left
    if start is not None and start > as_of:
        return "upcoming", days_left
    return "open", days_left


def _d_day(days_left: int | None) -> str | None:
    if days_left is None:
        return None
    return f"D-{days_left}" if days_left >= 0 else f"D+{-days_left}"


def serialize_grant(it: Item, as_of: date, base: str) -> dict[str, Any]:
    a = it.normalized_attributes.attributes
    ident = it.identity
    src = ident.identifiers or {}
    status, days_left = grant_status(a, as_of)
    sources = it.provenance_and_trust.sources
    src_url = next((s.url for s in sources if s.url), None)
    return {
        "id": ident.id,
        "notice_id": a.get("notice_id") or src.get("notice_id"),
        "source": src.get("source"),
        "title": ident.canonical_name_ko,
        "field": a.get("field"),
        "sector": a.get("sector"),
        "ministry": a.get("ministry"),
        "implementing_agency": a.get("implementing_agency"),
        "application_start": a.get("application_start"),
        "application_end": a.get("application_end"),
        "application_period": a.get("application_period"),
        "posted_date": a.get("posted_date"),
        "status": status,
        "days_left": days_left,
        "d_day": _d_day(days_left),
        "target": a.get("target"),
        "support_summary": a.get("support_summary"),
        "contact": a.get("contact"),
        "application_method": a.get("application_method"),
        "source_url": src_url,
        "url": f"{base}/item/{ident.id}",
        "md_url": f"{base}/item/{ident.id}.md",
        "verified_at": it.provenance_and_trust.verified_at,
        "trust_grade": it.provenance_and_trust.trust_grade,
        "null_reason": it.null_reason,
    }


def build_grants(db: ItemDB, base: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET /api/v1/grants — 활성/마감 예정 공고 필터."""
    as_of = _parse_as_of(params.get("as_of"))
    status = str(params.get("status") or "active").strip().lower()
    if status not in GRANT_STATUSES:
        raise ValueError(f"status must be one of: {', '.join(GRANT_STATUSES)}")
    closing = _parse_int(params.get("closing_within_days"), "closing_within_days", None, 0, 3650)
    limit = _parse_int(params.get("limit"), "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = _parse_int(params.get("offset"), "offset", 0, 0, None) or 0
    q = str(params.get("q") or "").strip()
    tokens = _tokenize(q)
    field_f = str(params.get("field") or "").strip().lower()
    ministry_f = str(params.get("ministry") or "").strip().lower()
    sector_f = str(params.get("sector") or "").strip().lower()
    source_f = str(params.get("source") or "").strip().lower()

    rows: list[tuple[str, str, dict[str, Any]]] = []
    for it in db.items:
        if it.identity.category != "gov-support":
            continue
        a = it.normalized_attributes.attributes
        st, days_left = grant_status(a, as_of)
        if status == "active" and st not in ("open", "upcoming"):
            continue
        if status not in ("active", "all") and st != status:
            continue
        if closing is not None:
            if st != "open" or days_left is None or days_left > closing:
                continue
        if field_f and field_f not in str(a.get("field") or "").lower():
            continue
        if ministry_f and ministry_f not in str(a.get("ministry") or "").lower():
            continue
        if sector_f and sector_f not in str(a.get("sector") or "").lower():
            continue
        if source_f and source_f != str((it.identity.identifiers or {}).get("source") or "").lower():
            continue
        if tokens and not all(t in _search_blob(it) for t in tokens):
            continue
        g = serialize_grant(it, as_of, base)
        rows.append((str(a.get("application_end") or "9999-99-99"), it.identity.id, g))

    rows.sort(key=lambda x: (x[0], x[1]))
    total = len(rows)
    page = rows[offset: offset + (limit or DEFAULT_LIMIT)]
    return {
        "api": "kspechub", "api_version": API_VERSION, "resource": "grants",
        "generated_at": db.generated_at, "as_of": as_of.isoformat(),
        "query": {"q": q or None, "status": status, "closing_within_days": closing,
                  "field": field_f or None, "ministry": ministry_f or None, "sector": sector_f or None,
                  "source": source_f or None},
        "total": total, "count": len(page), "limit": limit, "offset": offset,
        "items": [g for _, _, g in page],
        "attribution": ATTRIBUTION,
    }


def serialize_spec(it: Item, base: str) -> dict[str, Any]:
    ident = it.identity
    na = it.normalized_attributes
    pt = it.provenance_and_trust
    return {
        "id": ident.id,
        "name_ko": ident.canonical_name_ko,
        "name_en": ident.name_en,
        "brand": ident.brand,
        "mpn": ident.mpn,
        "category": ident.category,
        "category_path": ident.category_path,
        "aliases": ident.aliases,
        "spec_summary_ko": na.spec_summary_ko,
        "attributes": na.attributes,
        "units": na.units,
        "price_summary": it.price_summary.model_dump() if it.price_summary else None,
        "offers": [
            {
                "supplier_name": o.supplier_name,
                "price_krw": o.price_krw,
                "vat_included": o.vat_included,
                "price_krw_vat_incl": o.price_krw_vat_incl,
                "price_type": o.price_type,
                "unit": o.unit,
                "moq": o.moq,
                "stock_status": o.stock_status,
                "source_url": o.source_url,
                "source_kind": o.source_kind,
                "observed_at": o.observed_at,
                "verified_at": o.verified_at,
                "confidence": o.confidence,
            }
            for o in it.offers
        ],
        "provenance": {
            "trust_grade": pt.trust_grade,
            "confidence": pt.confidence,
            "verified_at": pt.verified_at,
            "stale_after_days": pt.stale_after_days,
            "is_stale": pt.is_stale,
            "cross_checked": pt.cross_checked,
            "sources": [
                {"source_name": s.source_name, "url": s.url, "retrieved_at": s.retrieved_at, "trust_grade": s.trust_grade}
                for s in pt.sources
            ],
        },
        "null_reason": it.null_reason,
        "url": f"{base}/item/{ident.id}",
        "md_url": f"{base}/item/{ident.id}.md",
        "json_url": f"{base}/data/items/{ident.id}.json",
    }


SPEC_FILTER_KEYS = ("brand", "max_price_krw", "min_price_krw", "verified_after", "status", "closing_within_days")


def build_specs(db: ItemDB, base: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET /api/v1/specs — 규격·단가 검색 JSON."""
    as_of = _parse_as_of(params.get("as_of"))
    q = str(params.get("q") or "").strip()
    tokens = _tokenize(q)
    category = str(params.get("category") or "").strip()
    if category and category not in CATEGORIES:
        raise ValueError(f"unknown category: {category}. Available: {', '.join(CATEGORIES.keys())}")
    limit = _parse_int(params.get("limit"), "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = _parse_int(params.get("offset"), "offset", 0, 0, None) or 0

    filters: dict[str, Any] = {}
    for key in SPEC_FILTER_KEYS:
        val = params.get(key)
        if val is not None and str(val).strip() != "":
            filters[key] = val
    for key, val in params.items():
        if key.startswith("attr_") and str(val).strip() != "":
            filters[key[len("attr_"):]] = val

    hits: list[tuple[float, str, Item]] = []
    per_cat: dict[str, int] = {slug: 0 for slug in CATEGORIES}
    for it in db.items:
        cat = it.identity.category
        if category:
            if cat != category:
                continue
        elif cat == "gov-support":
            continue  # 공고는 /api/v1/grants
        if tokens and not all(t in _search_blob(it) for t in tokens):
            continue
        ok = True
        for k, v in filters.items():
            if not _match_filter(it, k, v):
                ok = False
                break
        if not ok:
            continue
        per_cat[cat] = per_cat.get(cat, 0) + 1
        lp = it.lowest_display_price()
        hits.append((lp if lp is not None else 10 ** 15, it.identity.id, it))

    hits.sort(key=lambda x: (x[0], x[1]))
    total = len(hits)
    page = hits[offset: offset + (limit or DEFAULT_LIMIT)]
    return {
        "api": "kspechub", "api_version": API_VERSION, "resource": "specs",
        "generated_at": db.generated_at, "as_of": as_of.isoformat(),
        "query": {"q": q or None, "category": category or None, "filters": filters},
        "total": total, "count": len(page), "limit": limit, "offset": offset,
        "facets": {"categories": per_cat},
        "items": [serialize_spec(it, base) for _, _, it in page],
        "attribution": ATTRIBUTION,
    }


def build_categories(db: ItemDB, base: str) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for it in db.items:
        counts[it.identity.category] = counts.get(it.identity.category, 0) + 1
    items = []
    for slug, meta in CATEGORIES.items():
        items.append({"slug": slug, "name_ko": meta.get("name_ko"), "question": meta.get("question"),
                      "count": counts.get(slug, 0), "compare_url": f"{base}/compare/{slug}",
                      "compare_md_url": f"{base}/compare/{slug}.md",
                      "api_url": f"{base}/api/v1/specs?category={slug}"})
    return {"api": "kspechub", "api_version": API_VERSION, "resource": "categories",
            "generated_at": db.generated_at, "count": len(items), "items": items, "attribution": ATTRIBUTION}


def build_api_index(base: str, db: ItemDB) -> dict[str, Any]:
    b = base.rstrip("/")
    return {
        "api": "kspechub", "api_version": API_VERSION, "name": "K-SpecHub public JSON API",
        "version": API_SERVER_VERSION, "generated_at": db.generated_at,
        "description": "Read-only, no-auth, free JSON API over the same normalized data as the HTML pages, "
                       "markdown mirrors and the remote MCP server (POST /mcp).",
        "endpoints": [
            {"method": "GET", "path": "/api/v1/grants", "description": "지원사업 공고 필터 API (status · closing_within_days · field · ministry · sector · q · as_of · limit · offset)",
             "url": f"{b}/api/v1/grants"},
            {"method": "GET", "path": "/api/v1/specs", "description": "전기·배전자재 규격·단가 검색 JSON API (q · category · brand · max_price_krw · min_price_krw · attr_<key> · limit · offset)",
             "url": f"{b}/api/v1/specs"},
            {"method": "GET", "path": "/api/v1/categories", "description": "카테고리 목록과 건수", "url": f"{b}/api/v1/categories"},
            {"method": "GET", "path": "/api/v1/openapi.json", "description": "OpenAPI 3.1 문서", "url": f"{b}/api/v1/openapi.json"},
            {"method": "GET", "path": "/api", "description": "사람용 API 문서 HTML", "url": f"{b}/api"},
            {"method": "POST", "path": "/mcp", "description": "원격 MCP (JSON-RPC 2.0) — 같은 데이터", "url": f"{b}/mcp"},
        ],
        "docs_url": f"{b}/api",
        "openapi_url": f"{b}/api/v1/openapi.json",
        "mcp_url": f"{b}/mcp",
        "llms_url": f"{b}/llms.txt",
        "data_url": f"{b}/data/items.json",
        "field_notes": FIELD_NOTES,
        "attribution": ATTRIBUTION,
    }


def _param(name: str, location: str, description: str, schema: dict[str, Any], required: bool = False) -> dict[str, Any]:
    return {"name": name, "in": location, "required": required, "description": description, "schema": schema}


GRANT_PARAMS = [
    _param("status", "query", "active(기본: open+upcoming) · open · upcoming · closed · all", {"type": "string", "enum": list(GRANT_STATUSES), "default": "active"}),
    _param("closing_within_days", "query", "오늘(as_of)부터 N일 안에 마감하는 접수중(open) 공고만", {"type": "integer", "minimum": 0}),
    _param("field", "query", "분야 부분검색 (예: 수출, 창업, 기술)", {"type": "string"}),
    _param("ministry", "query", "소관부처 부분검색 (예: 중소벤처기업부, 서울특별시)", {"type": "string"}),
    _param("sector", "query", "구분 부분검색 (예: 공공, 민간, 교육, 지자체)", {"type": "string"}),
    _param("source", "query", "출처 (kstartup · bizinfo)", {"type": "string"}),
    _param("q", "query", "자유 검색어 (예: '스마트공장', '청년')", {"type": "string"}),
    _param("as_of", "query", "기준일 YYYY-MM-DD (기본: 오늘 KST) — status·days_left 재계산", {"type": "string", "format": "date"}),
    _param("limit", "query", f"한 번에 최대 {MAX_LIMIT}건 (기본 {DEFAULT_LIMIT})", {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": DEFAULT_LIMIT}),
    _param("offset", "query", "건너뛸 건수", {"type": "integer", "minimum": 0, "default": 0}),
]

SPEC_PARAMS = [
    _param("q", "query", "자유 검색어 (예: '차단기 20A', 'F-CV 2.5SQ', 'EOCR')", {"type": "string"}),
    _param("category", "query", "카테고리 slug (예: circuit-breaker, cable, inverter) — 생략 시 공고 제외 전체", {"type": "string", "enum": list(CATEGORIES.keys())}),
    _param("brand", "query", "브랜드 부분검색 (예: 진흥전기, LS)", {"type": "string"}),
    _param("max_price_krw", "query", "최저 비교가(VAT 포함 환산) 상한 (원)", {"type": "integer"}),
    _param("min_price_krw", "query", "최저 비교가(VAT 포함 환산) 하한 (원)", {"type": "integer"}),
    _param("verified_after", "query", "이 날짜(YYYY-MM-DD) 이후 검증된 항목만", {"type": "string", "format": "date"}),
    _param("attr_<key>", "query", "정규 속성 필터 (예: attr_rated_current_a=20, attr_poles=2)", {"type": "string"}),
    _param("limit", "query", f"한 번에 최대 {MAX_LIMIT}건 (기본 {DEFAULT_LIMIT})", {"type": "integer", "minimum": 1, "maximum": MAX_LIMIT, "default": DEFAULT_LIMIT}),
    _param("offset", "query", "건너뛸 건수", {"type": "integer", "minimum": 0, "default": 0}),
]


def openapi_document(base: str) -> dict[str, Any]:
    b = base.rstrip("/")
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "K-SpecHub public JSON API",
            "version": API_SERVER_VERSION,
            "description": (
                "Read-only, no-auth, free JSON API over Korean electrical & distribution material specs/prices "
                "and public grant notices (K-SpecHub). Same normalized data as the HTML pages, .md mirrors and "
                "the remote MCP endpoint (POST /mcp). Prices always carry price_type, VAT flag and verified_at; "
                "missing values carry null_reason — never 0."
            ),
            "license": {"name": "Public data with attribution", "url": f"{b}/about"},
        },
        "servers": [{"url": b}],
        "paths": {
            "/api/v1/grants": {
                "get": {
                    "operationId": "listGrants",
                    "summary": "지원사업 공고 필터 API (활성/마감 예정)",
                    "parameters": GRANT_PARAMS,
                    "responses": {"200": {"description": "Grant notices page (items[], total, count, limit, offset, as_of)",
                                          "content": {"application/json": {"schema": {"$ref": "#/components/schemas/GrantsResponse"}}}},
                                  "400": {"description": "Invalid parameter (error message in JSON)"}},
                }
            },
            "/api/v1/specs": {
                "get": {
                    "operationId": "searchSpecs",
                    "summary": "전기·배전자재 규격·단가 검색 JSON API",
                    "parameters": SPEC_PARAMS,
                    "responses": {"200": {"description": "Spec items page (items[], total, count, facets, limit, offset)",
                                          "content": {"application/json": {"schema": {"$ref": "#/components/schemas/SpecsResponse"}}}},
                                  "400": {"description": "Invalid parameter (error message in JSON)"}},
                }
            },
            "/api/v1/categories": {
                "get": {"operationId": "listCategories", "summary": "카테고리 목록과 건수", "responses": {"200": {"description": "Category list"}}}
            },
            "/api/v1": {
                "get": {"operationId": "apiIndex", "summary": "API 안내(엔드포인트 목록)", "responses": {"200": {"description": "API index"}}}
            },
        },
        "components": {
            "schemas": {
                "GrantsResponse": {
                    "type": "object",
                    "properties": {
                        "api": {"type": "string"}, "api_version": {"type": "string"}, "resource": {"type": "string"},
                        "generated_at": {"type": "string"}, "as_of": {"type": "string"},
                        "total": {"type": "integer"}, "count": {"type": "integer"}, "limit": {"type": "integer"}, "offset": {"type": "integer"},
                        "items": {"type": "array", "items": {"type": "object", "properties": {
                            "id": {"type": "string"}, "notice_id": {"type": "string"}, "source": {"type": "string"},
                            "title": {"type": "string"}, "field": {"type": "string"}, "sector": {"type": "string"},
                            "ministry": {"type": "string"}, "implementing_agency": {"type": "string"},
                            "application_start": {"type": "string"}, "application_end": {"type": "string"},
                            "application_period": {"type": "string"}, "posted_date": {"type": "string"},
                            "status": {"type": "string", "enum": ["open", "upcoming", "closed", "unknown"]},
                            "days_left": {"type": "integer"}, "d_day": {"type": "string"},
                            "target": {"type": "string"}, "support_summary": {"type": "string"},
                            "contact": {"type": "string"}, "application_method": {"type": "string"},
                            "source_url": {"type": "string"}, "url": {"type": "string"}, "md_url": {"type": "string"},
                            "verified_at": {"type": "string"}, "trust_grade": {"type": "string"},
                            "null_reason": {"type": "object"},
                        }}},
                    },
                },
                "SpecsResponse": {
                    "type": "object",
                    "properties": {
                        "api": {"type": "string"}, "api_version": {"type": "string"}, "resource": {"type": "string"},
                        "generated_at": {"type": "string"}, "as_of": {"type": "string"},
                        "total": {"type": "integer"}, "count": {"type": "integer"}, "limit": {"type": "integer"}, "offset": {"type": "integer"},
                        "facets": {"type": "object"},
                        "items": {"type": "array", "items": {"type": "object", "properties": {
                            "id": {"type": "string"}, "name_ko": {"type": "string"}, "brand": {"type": "string"},
                            "mpn": {"type": "string"}, "category": {"type": "string"},
                            "spec_summary_ko": {"type": "string"}, "attributes": {"type": "object"},
                            "units": {"type": "object"}, "price_summary": {"type": "object"},
                            "offers": {"type": "array", "items": {"type": "object"}},
                            "provenance": {"type": "object"}, "null_reason": {"type": "object"},
                            "url": {"type": "string"}, "md_url": {"type": "string"}, "json_url": {"type": "string"},
                        }}},
                    },
                },
            }
        },
    }
