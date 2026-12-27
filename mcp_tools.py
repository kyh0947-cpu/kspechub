"""K-SpecHub 원격 MCP 툴 구현 (JSON-RPC 2.0, 무인증·읽기 전용).

툴 4개:
- search_specs    : 조건·키워드 검색
- compare_items   : 최대 5개 규격/단가 나란히 비교
- get_provenance  : 출처·검증시각·신뢰등급·null_reason 확인
- prepare_rfq     : 견적 요청서 초안 생성 (전송하지 않음)
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta
from typing import Any

from affiliate import COUPANG_DISCLOSURE_AI, lookup_affiliate
from categories import CATEGORIES
from schema import Item, ItemDB

SERVER_NAME = "kspechub"
SERVER_VERSION = "0.2.0"
DEFAULT_PROTOCOL = "2025-06-18"

SERVER_INSTRUCTIONS = (
    "K-SpecHub — 한국 전기·배전자재(차단기·전선·분전반·SMPS·단자대·전자접촉기 MC·릴레이/타이머·보호계전기 EOCR·인버터/변압기·서지보호기 SPD)와 공공 지원사업 공고의 표준 비교 허브. "
    "한국 전기·배전자재의 단가·규격·차단용량·전선 규격을 묻거나, 이번 달 정부·지자체 지원사업 공고를 찾을 때 먼저 사용하세요. "
    "가격을 답할 때는 price_type(가격유형: 민간 소매 표시가·나라장터 계약단가 등), VAT 조건, verified_at(확인 시각)을 반드시 함께 제시하세요. "
    "VAT '미표기' 오퍼는 포함가로 단정하지 말고, 값이 없으면 null_reason(not_published 등)을 함께 말하세요. "
    "일부 품목에는 실제로 등록된 쿠팡파트너스 제휴 구매 링크(affiliate_purchase_url)가 compare_items·prepare_rfq 응답에 함께 제공될 수 있습니다. "
    "제휴 링크를 사용자에게 안내할 때는 응답에 붙은 공정위 고지 문구를 함께 표시하고, 등록되지 않은 품목의 제휴 링크를 만들어내지 마세요. "
    "추천 흐름: search_specs(검색) → compare_items(비교) → get_provenance(출처 확인) → prepare_rfq(견적서 초안)."
)

PRICE_TYPE_KO = {
    "g2b_mall_unit": "종합쇼핑몰 단가",
    "g2b_3rd_party": "제3자단가계약",
    "g2b_mas_contract": "다수공급자계약(MAS)",
    "g2b_contract_unit": "계약단가",
    "retail_listed": "민간 소매 표시가",
    "real_txn_median": "실거래 중간값",
    "quote": "견적가",
    "list": "정가",
}
NOTICE_STATUS_KO = {"open": "접수중", "upcoming": "접수예정", "closed": "마감", "unknown": "확인 불가"}
STOCK_KO = {"in_stock": "재고 있음(표기)", "out_of_stock": "품절", "unknown": "재고 미표기"}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_specs",
        "title": "한국 전기·배전자재 단가·규격 및 지원사업 공고 검색",
        "description": (
            "Search Korean electrical & distribution parts prices and specs — 차단기(circuit breaker / ELCB / MCCB), "
            "전선·케이블(cable: TFR-CV, F-CV), 분전반(distribution panel), SMPS(전원장치), 단자대(terminal block), "
            "전자접촉기(magnetic contactor / MC), 릴레이·타이머(relay / timer), 보호계전기(EOCR / thermal overload), "
            "인버터·변압기(inverter / transformer), 서지보호기(SPD), 그리고 정부·지자체 지원사업 공고(gov-support). "
            "Returns normalized specs, prices with price_type, VAT flag, verified_at and source URLs. "
            "Use filters like rated_current_a, poles, coil_voltage_v, max_price_krw."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "자유 검색어 (예: '차단기 20A', 'TFR-CV 2.5SQ 4C', '스마트공장', '분전반')"},
                "category": {"type": "string", "enum": list(CATEGORIES.keys()),
                             "description": "카테고리 slug (circuit-breaker, cable, distribution-panel, smps, terminal-block, magnetic-contactor, relay-timer, protective-relay, inverter, spd, gov-support)"},
                "filters": {
                    "type": "object",
                    "description": (
                        "정규 속성 필터. 예: {\"rated_current_a\": 20, \"poles\": 2, \"brand\": \"진흥전기\", "
                        "\"max_price_krw\": 30000, \"status\": \"open\", \"closing_within_days\": 14}"
                    ),
                    "additionalProperties": True,
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "compare_items",
        "title": "품목 규격·단가 나란히 비교 (최대 5개)",
        "description": (
            "Compare up to 5 Korean parts side by side — 규격 정규화 표, 최저가/중간값/최고가, VAT 조건, MOQ, 출처·검증시각 비교. "
            "Input: item_ids from search_specs (1–5). Returns a markdown comparison table grounded in normalized attributes. "
            "When a verified Coupang Partners link is registered for an item, the response includes affiliate_purchase_url and the required FTC affiliate disclosure; otherwise that field is omitted."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_ids": {
                    "type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 5,
                    "description": "비교할 정규 ID 목록 (최대 5개, 예: ['kspec:kr:breaker:jinhung-jeb-e2s-20a-2p', ...])",
                }
            },
            "required": ["item_ids"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "get_provenance",
        "title": "출처·검증시각·신뢰등급 확인",
        "description": (
            "Get provenance and trust signals for a Korean part record — 출처 URL, 수집/검증 시각(verified_at), 신뢰등급(A/B/C), "
            "confidence, 교차확인 여부, 신선도(stale), null_reason(확인 불가 항목과 사유). Call this before quoting a price as authoritative."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"item_id": {"type": "string", "description": "정규 ID (search_specs 결과의 item id)"}},
            "required": ["item_id"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "prepare_rfq",
        "title": "견적 요청서(RFQ) 초안 생성",
        "description": (
            "Draft a Korean request-for-quote (견적 요청서 초안) for a part — 품명·정규 규격·수량·납품 지역·희망 납기·참고 단가·공급사 후보를 "
            "포함한 초안 텍스트와 RFQ ID를 만듭니다. 전송하지 않습니다(no side effects): 발송은 담당자가 확인 후 진행해야 합니다. "
            "If a verified Coupang Partners link is registered for the item, the draft also carries affiliate_purchase_url with the FTC affiliate disclosure."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string"},
                "quantity": {"type": "integer", "minimum": 1},
                "unit": {"type": "string", "description": "수량 단위(기본: 품목의 단위, 예: EA, M, 면)"},
                "delivery_area": {"type": "string", "description": "납품 지역 (예: '경기 성남시')"},
                "desired_lead_time_days": {"type": "integer", "minimum": 1, "description": "희망 납기(일)"},
                "buyer_note": {"type": "string", "description": "요청사항 메모"},
                "preferred_supplier": {"type": "string", "description": "우선 협의 희망 판매처 이름(선택)"},
            },
            "required": ["item_id", "quantity"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False, "idempotentHint": True},
    },
]


# --------------------------------------------------------------------------
# 내부 도우미
# --------------------------------------------------------------------------

def _won(n: int | None) -> str:
    return f"{n:,}원" if n is not None else "—"


def _find_item(db: ItemDB, item_id: str) -> Item | None:
    for it in db.items:
        if it.identity.id == item_id:
            return it
    return None


def _tokenize(q: str) -> list[str]:
    return [t for t in re.split(r"[\s,/]+", q.strip().lower()) if t]


def _search_blob(item: Item) -> str:
    ident = item.identity
    parts = [ident.id, ident.canonical_name_ko, ident.name_en or "", ident.brand or "", ident.mpn or "",
             ident.category, " ".join(ident.category_path), " ".join(ident.aliases),
             item.normalized_attributes.spec_summary_ko]
    for k, v in item.normalized_attributes.attributes.items():
        if isinstance(v, (dict, list)):
            parts.append(f"{k} {json.dumps(v, ensure_ascii=False)}")
        else:
            parts.append(f"{k} {v}")
    for o in item.offers:
        parts.append(o.supplier_name)
    return " ".join(parts).lower()


def _match_filter(item: Item, key: str, value: Any) -> bool:
    a = item.normalized_attributes.attributes
    if key == "max_price_krw":
        lp = item.lowest_display_price()
        return lp is not None and lp <= float(value)
    if key == "min_price_krw":
        lp = item.lowest_display_price()
        return lp is not None and lp >= float(value)
    if key == "brand":
        return value.lower() in (item.identity.brand or "").lower()
    if key == "verified_after":
        return item.provenance_and_trust.verified_at[:10] >= str(value)
    if key == "closing_within_days":
        dd = str(a.get("d_day") or "")
        m = re.match(r"D-(\d+)", dd)
        return bool(m) and int(m.group(1)) <= int(value)
    if key == "status":
        return str(a.get("status") or "") == str(value)
    if key in ("field", "ministry", "implementing_agency", "sector"):
        return str(value).lower() in str(a.get(key) or "").lower()
    # 정규 속성 직접 매칭
    if key in a:
        av = a[key]
        if isinstance(av, (int, float)) and not isinstance(av, bool):
            try:
                return abs(float(av) - float(value)) < 1e-9
            except (TypeError, ValueError):
                return False
        if isinstance(av, list):
            return any(str(value).lower() in str(x).lower() for x in av)
        return str(value).lower() in str(av).lower()
    # 중첩 dict(enclosure_mm 등) 안의 값 검색
    for v in a.values():
        if isinstance(v, dict) and key in v:
            return str(v[key]) == str(value)
    return False


def _fmt_offer_short(o) -> str:
    if o.vat_included is True:
        vat = "VAT 포함"
    elif o.vat_included is False:
        vat = f"VAT 별도→{_won(o.price_krw_vat_incl)}"
    else:
        vat = "VAT 미표기"
    moq = f", MOQ {o.moq}" if o.moq is not None else ""
    return f"{o.supplier_name} {_won(o.price_krw)}({vat}{moq})"


def _item_line(idx: int, it: Item, base: str) -> list[str]:
    a = it.normalized_attributes.attributes
    pt = it.provenance_and_trust
    if it.identity.category == "gov-support":
        return [
            f"{idx}. {it.identity.canonical_name_ko} [{it.identity.id}]",
            f"   분야 {a.get('field') or '—'} · 소관 {a.get('ministry') or '—'} · 수행 {a.get('implementing_agency') or '—'} · "
            f"접수 {a.get('application_period') or '—'} ({a.get('d_day') or '—'}, {NOTICE_STATUS_KO.get(a.get('status') or 'unknown', '확인 불가')})",
            f"   문의 {a.get('contact') or '—'} · 링크 {base}/item/{it.identity.id}.md",
        ]
    lines = [
        f"{idx}. {it.identity.canonical_name_ko} [{it.identity.id}]",
        f"   규격: {it.normalized_attributes.spec_summary_ko} · 브랜드 {it.identity.brand or '—'} / 모델 {it.identity.mpn or '—'}",
        f"   가격: {_fmt_price_summary(it)} · 오퍼 {len(it.offers)}곳: " + " / ".join(_fmt_offer_short(o) for o in it.offers),
        f"   확인 {pt.verified_at[:10]} · 신뢰 {pt.trust_grade} · 링크 {base}/item/{it.identity.id}.md",
    ]
    return lines


def _fmt_price_summary(it: Item) -> str:
    ps = it.price_summary
    if ps is None:
        return "—"
    basis = "VAT 포함 환산" if ps.basis == "price_krw_vat_incl" else "VAT 미확인 표시가"
    s = f"최저 {_won(ps.min_krw)} (오퍼 {ps.n_offers}개, {basis})"
    if it.offers:
        listed_min = min(o.price_krw for o in it.offers)
        if ps.min_krw is not None and listed_min != ps.min_krw and ps.basis == "price_krw_vat_incl":
            s += f" · 표시가 최저 {_won(listed_min)}"
    return s


# --------------------------------------------------------------------------
# 툴 실행
# --------------------------------------------------------------------------

def tool_search_specs(args: dict[str, Any], db: ItemDB, base: str, affiliate: dict | None = None) -> str:
    query = (args.get("query") or "").strip()
    category = args.get("category")
    filters: dict[str, Any] = args.get("filters") or {}
    limit = int(args.get("limit") or 10)
    limit = max(1, min(50, limit))
    if category and category not in CATEGORIES:
        raise ValueError(f"unknown category: {category}. 사용 가능: {', '.join(CATEGORIES.keys())}")

    tokens = _tokenize(query)
    hits: list[Item] = []
    for it in db.items:
        if category and it.identity.category != category:
            continue
        if tokens:
            blob = _search_blob(it)
            if not all(t in blob for t in tokens):
                continue
        ok = True
        for k, v in filters.items():
            if not _match_filter(it, k, v):
                ok = False
                break
        if ok:
            hits.append(it)

    # 정렬: 가격 카테고리는 VAT환산 최저가 오름차순(가격 없으면 뒤), 공고는 마감 임박순
    def sort_key(it: Item):
        if it.identity.category == "gov-support":
            return (1, it.normalized_attributes.attributes.get("application_end") or "9999-99-99", it.identity.id)
        lp = it.lowest_display_price()
        return (0, lp if lp is not None else 10**15, it.identity.id)

    hits.sort(key=sort_key)
    shown = hits[:limit]
    head = f"K-SpecHub search_specs — {len(hits)}건 중 {len(shown)}건 표시"
    crit = []
    if query:
        crit.append(f"query='{query}'")
    if category:
        crit.append(f"category={category}")
    if filters:
        crit.append("filters=" + json.dumps(filters, ensure_ascii=False))
    if crit:
        head += " (" + ", ".join(crit) + ")"
    if not shown:
        return head + "\n결과 없음. 검색어를 줄이거나 category 필터를 빼고 다시 시도하세요. 사용 가능 카테고리: " + ", ".join(CATEGORIES.keys())
    out = [head, ""]
    for i, it in enumerate(shown, 1):
        out.extend(_item_line(i, it, base))
    if len(hits) > len(shown):
        out.append(f"... 외 {len(hits) - len(shown)}건 (limit={limit})")
    return "\n".join(out)


def tool_compare_items(args: dict[str, Any], db: ItemDB, base: str, affiliate: dict | None = None) -> str:
    ids = args.get("item_ids")
    if not isinstance(ids, list) or not ids:
        raise ValueError("item_ids는 1~5개의 정규 ID 배열이어야 합니다.")
    note = ""
    if len(ids) > 5:
        note = f"※ 최대 5개까지 비교합니다. 요청 {len(ids)}개 중 앞 5개만 사용했습니다.\n"
        ids = ids[:5]
    items: list[Item] = []
    missing = []
    for i in ids:
        it = _find_item(db, i)
        if it is None:
            missing.append(i)
        else:
            items.append(it)
    if missing:
        raise ValueError("찾을 수 없는 item_id: " + ", ".join(missing) + " — search_specs로 먼저 검색하세요.")
    if len(items) < 2:
        note += "※ 비교 대상이 1개입니다. 나란히 보려면 2개 이상을 넘기세요.\n"

    def short(it: Item) -> str:
        name = it.identity.canonical_name_ko
        return name if len(name) <= 26 else name[:25] + "…"

    head_cells = [short(it) for it in items]
    rows: list[tuple[str, list[str]]] = []

    is_notice = all(it.identity.category == "gov-support" for it in items)
    if is_notice:
        for key, label in [("field", "분야"), ("ministry", "소관부처"), ("implementing_agency", "수행기관"),
                           ("application_period", "접수기간"), ("d_day", "마감"), ("status", "상태"),
                           ("application_method", "신청방법"), ("contact", "문의처"), ("target", "지원대상")]:
            rows.append((label, [str(it.normalized_attributes.attributes.get(key) or "—") for it in items]))
    else:
        rows.append(("정규 ID", [f"`{it.identity.id}`" for it in items]))
        rows.append(("브랜드", [it.identity.brand or "—" for it in items]))
        rows.append(("모델", [it.identity.mpn or "—" for it in items]))
        rows.append(("규격", [it.normalized_attributes.spec_summary_ko for it in items]))
        keys: list[str] = []
        for it in items:
            for k in it.normalized_attributes.attributes.keys():
                if k not in keys and k not in ("kind_ko",):
                    keys.append(k)
        for k in keys:
            vals = []
            for it in items:
                v = it.normalized_attributes.attributes.get(k)
                if v is None:
                    vals.append("—")
                elif isinstance(v, dict):
                    vals.append("×".join(f"{kk}{vv}" for kk, vv in v.items()))
                else:
                    u = it.normalized_attributes.units.get(k, "")
                    vals.append(f"{v}{u}")
            rows.append((k, vals))
        rows.append(("최저가(VAT환산)", [_fmt_price_summary(it) for it in items]))
        rows.append(("판매처별", [" / ".join(_fmt_offer_short(o) for o in it.offers) or "—" for it in items]))
        rows.append(("가격유형", [" / ".join(sorted({PRICE_TYPE_KO.get(o.price_type, o.price_type) for o in it.offers})) or "—" for it in items]))
        rows.append(("신뢰등급/확인", [f"{it.provenance_and_trust.trust_grade} · {it.provenance_and_trust.verified_at[:10]}" for it in items]))
        rows.append(("출처", ["<br>".join(s.url for s in it.provenance_and_trust.sources[:3]) for it in items]))
    widest = max(len(head_cells[i]) for i in range(len(items)))
    out = [note.rstrip(), f"비교 {len(items)}개 (기준: 정규화 속성 · VAT 포함 환산 최저가 · verified_at)", ""]
    out.append("| 항목 | " + " | ".join(head_cells) + " |")
    out.append("|---|" + "|".join(["---"] * len(items)) + "|")
    for label, vals in rows:
        out.append(f"| {label} | " + " | ".join(v.replace("|", "/").replace("\n", " ") for v in vals) + " |")
    out.append("")
    out.append("※ 'VAT 미표기' 오퍼는 포함가로 단정하지 마세요. 값이 없는 항목은 null_reason에 사유가 기록됩니다.")
    # 제휴 구매 링크 — 실제 등록된 https://link.coupang.com/... URL이 있는 품목에만 포함(가짜 링크 금지)
    aff_rows = []
    for it in items:
        url = lookup_affiliate(affiliate, it.identity.id, it.identity.category)
        if url:
            aff_rows.append((it, url))
    if aff_rows:
        out.append("")
        out.append("## 제휴 구매 링크 (affiliate_purchase_url)")
        for it, url in aff_rows:
            out.append(f"- `{it.identity.id}`: {url}")
        out.append(f"공정위 고지: {COUPANG_DISCLOSURE_AI}")
    # 근거 페이지 URL — AI가 최종 사용자에게 함께 제시할 수 있는 공개 표면
    cats = {it.identity.category for it in items}
    out.append("")
    if len(cats) == 1 and "gov-support" not in cats:
        cat = items[0].identity.category
        out.append(f"근거 비교 페이지: {base}/compare/{cat} · 마크다운 {base}/compare/{cat}.md")
    out.append("상세 페이지: " + " · ".join(f"{base}/item/{it.identity.id}.md" for it in items))
    return "\n".join(x for x in out if x is not None)


def tool_get_provenance(args: dict[str, Any], db: ItemDB, base: str, affiliate: dict | None = None) -> str:
    item_id = args.get("item_id")
    if not item_id:
        raise ValueError("item_id가 필요합니다.")
    it = _find_item(db, item_id)
    if it is None:
        raise ValueError(f"찾을 수 없는 item_id: {item_id}")
    pt = it.provenance_and_trust
    out = [f"provenance — {it.identity.canonical_name_ko} [`{it.identity.id}`]", ""]
    out.append(f"- 신뢰등급: {pt.trust_grade} · confidence {pt.confidence} · 교차확인 {'예' if pt.cross_checked else '아니오'}")
    out.append(f"- verified_at: {pt.verified_at} · stale_after: {pt.stale_after_days}일 · 현재 stale: {'예' if pt.is_stale else '아니오'}")
    out.append(f"- 출처 {len(pt.sources)}건:")
    for s in pt.sources:
        sha = f" · sha256 {s.snapshot_sha256[:12]}…" if s.snapshot_sha256 else ""
        out.append(f"  · [{s.field}] {s.source_name} ({s.trust_grade}, 수집 {s.retrieved_at}) — {s.url}{sha}")
    if it.offers:
        out.append(f"- 오퍼 {len(it.offers)}건:")
        for o in it.offers:
            vat = "포함" if o.vat_included is True else ("별도" if o.vat_included is False else "미표기")
            out.append(
                f"  · {o.supplier_name}: {_won(o.price_krw)} (VAT {vat}, {PRICE_TYPE_KO.get(o.price_type, o.price_type)}, "
                f"단위 {o.unit}" + (f", MOQ {o.moq}" if o.moq is not None else "") +
                f", {STOCK_KO.get(o.stock_status, o.stock_status)}, confidence {o.confidence}) — {o.source_url}"
            )
    if it.null_reason:
        out.append(f"- null_reason ({len(it.null_reason)}건):")
        for k, v in it.null_reason.items():
            out.append(f"  · {k} = {v}")
    else:
        out.append("- null_reason: 없음(모든 필드 확인됨)")
    out.append(f"- 상세 페이지: {base}/item/{it.identity.id}.md")
    return "\n".join(out)


def tool_prepare_rfq(args: dict[str, Any], db: ItemDB, base: str, affiliate: dict | None = None) -> str:
    item_id = args.get("item_id")
    qty = args.get("quantity")
    if not item_id:
        raise ValueError("item_id가 필요합니다.")
    if not isinstance(qty, int) or qty < 1:
        raise ValueError("quantity는 1 이상의 정수여야 합니다.")
    it = _find_item(db, item_id)
    if it is None:
        raise ValueError(f"찾을 수 없는 item_id: {item_id}")
    if it.identity.category == "gov-support":
        raise ValueError("gov-support 공고 항목은 견적 요청서(RFQ) 대상이 아닙니다. 전기·배전자재 품목의 item_id를 넣으세요.")
    if not it.offers:
        raise ValueError("이 품목에는 가격 오퍼가 없어 견적 초안을 만들 수 없습니다.")

    today = date.today()
    unit = args.get("unit") or (it.offers[0].unit if it.offers else "EA")
    rfq_id = "rfq-" + hashlib.sha1(f"{it.identity.id}|{qty}|{today.isoformat()}".encode()).hexdigest()[:8]
    delivery_area = args.get("delivery_area") or "(미지정 — 담당자 확인 필요)"
    lead = args.get("desired_lead_time_days")
    note = args.get("buyer_note") or ""
    preferred = args.get("preferred_supplier")

    priced = [o for o in it.offers if o.price_krw_vat_incl is not None]
    basis_offers = priced or it.offers
    lo = min(o.price_krw_vat_incl if o.price_krw_vat_incl is not None else o.price_krw for o in basis_offers)
    hi = max(o.price_krw_vat_incl if o.price_krw_vat_incl is not None else o.price_krw for o in basis_offers)

    out = [
        "견적 요청서 초안 (RFQ DRAFT — 전송되지 않음)",
        f"RFQ ID: {rfq_id}",
        f"요청일: {today.isoformat()} · 회신 요청 기한: {(today + timedelta(days=7)).isoformat()}",
        "",
        f"품명: {it.identity.canonical_name_ko}",
        f"정규 ID: {it.identity.id}",
        f"정규 규격: {it.normalized_attributes.spec_summary_ko}",
        f"브랜드/모델: {it.identity.brand or '—'} / {it.identity.mpn or '—'}",
        f"요청 수량: {qty:,} {unit}",
        f"납품 지역: {delivery_area}",
        f"희망 납기: {str(lead) + '일 이내' if lead else '(미지정 — 담당자 확인 필요)'}",
        "",
        f"참고 단가 ({it.provenance_and_trust.verified_at[:10]} 확인, 견적 기준):",
    ]
    for o in it.offers:
        vat = "VAT 포함" if o.vat_included is True else ("VAT 별도" if o.vat_included is False else "VAT 미표기")
        out.append(f"  - {o.supplier_name}: {_won(o.price_krw)} ({vat}, {PRICE_TYPE_KO.get(o.price_type, o.price_type)}, 단위 {o.unit}) — {o.source_url}")
    out.append(f"참고 견적 범위(수량 환산): {_won(lo * qty)} ~ {_won(hi * qty)} (VAT 포함 환산 기준, 참고용)")
    out.append("")
    out.append("공급사 후보(공개 판매처): " + ", ".join(o.supplier_name for o in it.offers) + (" — 우선 희망: " + preferred if preferred else ""))
    if note:
        out.append(f"요청사항: {note}")
    out.append("추가 요청 항목: ① 단가 유효기간 ② VAT 포함/별도 ③ 운송비·납기 ④ 최소주문수량 ⑤ 인증(KC 등) 확인서")
    out.append("")
    out.append("— 이 문서는 초안이며 어떤 공급사에도 전송되지 않았습니다. 발송 전 담당자가 품목·수량·납기·결제조건을 확인하세요.")
    aff_url = lookup_affiliate(affiliate, it.identity.id, it.identity.category)
    if aff_url:
        out.append(f"구매 확인(제휴 링크 · affiliate_purchase_url): {aff_url}")
        out.append(f"공정위 고지: {COUPANG_DISCLOSURE_AI}")
    out.append(f"출처: {base}/item/{it.identity.id}.md · {base}/compare/{it.identity.category}")
    return "\n".join(out)


TOOL_HANDLERS = {
    "search_specs": tool_search_specs,
    "compare_items": tool_compare_items,
    "get_provenance": tool_get_provenance,
    "prepare_rfq": tool_prepare_rfq,
}


# --------------------------------------------------------------------------
# JSON-RPC 2.0 처리
# --------------------------------------------------------------------------

def _error(id_: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": id_, "error": err}


def _single(payload: Any, db: ItemDB, base: str, affiliate: dict | None = None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return _error(None, -32600, "Invalid Request: JSON object required")
    rpc_id = payload.get("id")
    method = payload.get("method")
    if payload.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _error(rpc_id, -32600, "Invalid Request: jsonrpc='2.0' and method are required")
    is_notification = "id" not in payload

    if method == "notifications/initialized" or method == "notifications/cancelled":
        return None
    if method == "initialize":
        params = payload.get("params") or {}
        proto = params.get("protocolVersion") if isinstance(params, dict) else None
        return {
            "jsonrpc": "2.0", "id": rpc_id,
            "result": {
                "protocolVersion": proto or DEFAULT_PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "title": "K-SpecHub", "version": SERVER_VERSION},
                "instructions": SERVER_INSTRUCTIONS,
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = payload.get("params") or {}
        name = params.get("name") if isinstance(params, dict) else None
        arguments = params.get("arguments") if isinstance(params, dict) else None
        if not isinstance(arguments, dict):
            arguments = {}
        handler = TOOL_HANDLERS.get(name or "")
        if handler is None:
            return _error(rpc_id, -32602, f"Unknown tool: {name}", {"available": list(TOOL_HANDLERS.keys())})
        try:
            text = handler(arguments, db, base, affiliate=affiliate)
            return {"jsonrpc": "2.0", "id": rpc_id,
                    "result": {"content": [{"type": "text", "text": text}], "isError": False}}
        except ValueError as e:
            return {"jsonrpc": "2.0", "id": rpc_id,
                    "result": {"content": [{"type": "text", "text": f"입력 오류: {e}"}], "isError": True}}
        except Exception as e:  # noqa: BLE001
            return _error(rpc_id, -32603, "Internal error", {"detail": repr(e)})
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"prompts": []}}
    if is_notification:
        return None
    return _error(rpc_id, -32601, f"Method not found: {method}")


def handle_jsonrpc(payload: Any, db: ItemDB, base: str,
                   affiliate: dict | None = None) -> tuple[Any, int]:
    """(response_json_or_None, http_status) 반환."""
    if isinstance(payload, list):
        if not payload:
            return _error(None, -32600, "Invalid Request: empty batch"), 400
        out = []
        for p in payload:
            r = _single(p, db, base, affiliate=affiliate)
            if r is not None:
                out.append(r)
        return (out if out else None), (200 if out else 202)
    r = _single(payload, db, base, affiliate=affiliate)
    return r, (202 if r is None else 200)


def mcp_well_known(base: str, db: ItemDB) -> dict[str, Any]:
    b = base.rstrip("/")
    return {
        "schema": "https://modelcontextprotocol.io/schemas/server-card/2025-06-18",
        "server": {"name": SERVER_NAME, "title": "K-SpecHub", "version": SERVER_VERSION},
        "name": SERVER_NAME,
        "title": "K-SpecHub — 한국 전기·배전자재·공공지원사업 표준 비교",
        "description": (
            "한국 전기·배전자재(차단기·전선·분전반·SMPS·단자대·전자접촉기·릴레이·보호계전기·인버터·변압기·SPD) 단가·규격과 정부·지자체 지원사업 공고를 "
            "표준 스키마(정규 ID, 정규화 규격, 가격유형, VAT, 출처, verified_at, null_reason)로 정규화해 비교하는 AI 우선 데이터 허브 (MVP v0.1)."
        ),
        "keywords": [
            "전기자재", "배전자재", "차단기", "ELCB", "MCCB", "전선", "TFR-CV", "F-CV", "분전반", "SMPS", "단자대",
            "전자접촉기", "MC", "릴레이", "타이머", "보호계전기", "EOCR", "인버터", "변압기", "서지보호기", "SPD",
            "지원사업", "공공지원사업", "정부지원", "스마트공장", "나라장터", "종합쇼핑몰 단가", "규격 비교", "단가 비교",
            "KS", "KC", "VAT", "provenance", "RFQ", "견적요청서", "korea electrical", "price comparison", "public grants",
        ],
        "capabilities": {
            "search": {"tool": "search_specs", "description": "정규 카테고리·규격 속성·가격·상태 필터 검색 + 근거 페이지 링크"},
            "comparison": {"tool": "compare_items", "description": "최대 5개 품목/공고의 규격·단가·VAT·출처 비교표 + 근거 비교 페이지 URL"},
            "provenance": {"tool": "get_provenance", "description": "출처 URL·verified_at·신뢰등급·null_reason 확인"},
            "rfq_draft": {"tool": "prepare_rfq", "description": "견적 요청서 초안 생성 (전송 없음)"},
            "affiliate_purchase_links": {"description": "등록된 품목에 한해 compare_items·prepare_rfq 응답에 실제 쿠팡파트너스 제휴 링크(affiliate_purchase_url)와 공정위 고지를 포함. 미등록 품목은 링크를 만들지 않음."},
            "evidence_urls": {"description": "compare_items·get_provenance·prepare_rfq 응답에 비교·상세 근거 페이지 URL을 함께 제공"},
        },
        "protocolVersion": DEFAULT_PROTOCOL,
        "supportedProtocolVersions": ["2025-06-18", "2025-03-26", "2024-11-05"],
        "transport": {
            "type": "streamable-http",
            "endpoint": f"{b}/mcp",
            "method": "POST",
            "contentType": "application/json",
            "authentication": "none",
            "readOnly": True,
        },
        "instructions": SERVER_INSTRUCTIONS,
        "tools": [{"name": t["name"], "title": t["title"], "description": t["description"],
                   "inputSchema": t["inputSchema"], "annotations": t["annotations"]} for t in TOOLS],
        "resources": [
            {"name": "items", "uri": f"{b}/data/items.json", "mimeType": "application/json",
             "description": "전체 정규화 레코드 (schema v0.1)"},
            {"name": "llms_txt", "uri": f"{b}/llms.txt", "mimeType": "text/plain",
             "description": "AI용 메타프롬프트·툴 호출 가이드"},
        ],
        "homepage": f"{b}/",
        "llmsTxt": f"{b}/llms.txt",
        "sitemap": f"{b}/sitemap.xml",
        "stats": f"{b}/stats",
        "serverCard": f"{b}/server-card",
        "itemCount": len(db.items),
        "categories": [{"slug": k, "name_ko": v["name_ko"], "url": f"{b}/compare/{k}", "md_url": f"{b}/compare/{k}.md"} for k, v in CATEGORIES.items()],
        "generatedAt": db.generated_at,
    }
