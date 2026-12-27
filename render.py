"""K-SpecHub 렌더링 계층 — HTML(SSR) · 마크다운 미러 · JSON-LD.

같은 Item DB 하나로 세 표면(Pull HTML, Pull Markdown, Push MCP)에 같은 사실을 내보낸다.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from affiliate import COUPANG_DISCLOSURE_AI, lookup_affiliate
from categories import CATEGORIES
from guides import GUIDES, GUIDE_BY_SLUG, SITE_UPDATED_AT, guide_catalog_summary
from normalizer import KST
from schema import Item

ROOT = Path(__file__).resolve().parent
TEMPLATE_DIR = ROOT / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATE_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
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
TRUST_GRADE_KO = {
    "A": "A · 공공기관 공식 원문",
    "B": "B · 공공데이터 재게시(원출처 표기)",
    "C": "C · 공개 상품페이지 사실 추출",
}
STOCK_KO = {"in_stock": "재고 있음(표기)", "out_of_stock": "품절", "unknown": "재고 미표기"}
NOTICE_STATUS_KO = {"open": "접수중", "upcoming": "접수예정", "closed": "마감", "unknown": "확인 불가"}
SOURCE_KIND_KO = {
    "official_notice": "공식 공고",
    "public_record": "공공 기록 재게시",
    "public_crawl": "공개 페이지",
    "supplier_feed": "공급사 피드",
    "public_api": "공공 API",
}


def won(n: int | None) -> str:
    if n is None:
        return "—"
    return f"{n:,}원"


def date10(iso_str: str) -> str:
    return iso_str[:10]


def _parse_iso(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=KST)


# --------------------------------------------------------------------------
# 가격 표시 도우미
# --------------------------------------------------------------------------

def offer_price_text(o: dict[str, Any]) -> str:
    """한 오퍼의 가격을 VAT 조건과 함께."""
    base = f"{o['price_krw']:,}원"
    if o["vat_included"] is True:
        return f"{base}(VAT 포함)"
    if o["vat_included"] is False:
        return f"{base}(VAT 별도 → 환산 {o['price_krw_vat_incl']:,}원)"
    if o["price_krw_vat_incl"] is not None:
        return f"{base}(VAT 포함 환산 {o['price_krw_vat_incl']:,}원)"
    return f"{base}(VAT 미표기)"


def price_cell(item: Item) -> str:
    """비교표용 '최저가' 셀."""
    if not item.offers:
        return "— (가격 정보 없음)"
    listed_min = min(o.price_krw for o in item.offers)
    incl_vals = [o.price_krw_vat_incl for o in item.offers if o.price_krw_vat_incl is not None]
    if incl_vals:
        incl_min = min(incl_vals)
        s = f"{incl_min:,}원 (VAT 환산 최저)"
        if listed_min != incl_min:
            s += f" · 표시가 {listed_min:,}원"
        return s
    return f"{listed_min:,}원 (VAT 미확인)"


def offers_brief(item: Item) -> str:
    if not item.offers:
        return "—"
    parts = []
    for o in sorted(item.offers, key=lambda x: (x.price_krw_vat_incl if x.price_krw_vat_incl is not None else 10**15, x.price_krw)):
        vat = "" if o.vat_included is True else ("ⓥ별도" if o.vat_included is False else "ⓥ?")
        parts.append(f"{o.supplier_name} {o.price_krw:,}원{vat}")
    return " / ".join(parts)


# --------------------------------------------------------------------------
# 첫 문장 답변(인용용) — 검색엔진·AI가 그대로 인용할 수 있는 완결 문장
# --------------------------------------------------------------------------

def answer_sentence(category: str, items: list[Item]) -> str:
    today = sorted({i.provenance_and_trust.verified_at[:10] for i in items})[-1] if items else ""
    if category == "gov-support":
        open_items = [i for i in items if i.normalized_attributes.attributes.get("status") in ("open", "upcoming")]
        closing = []
        for i in open_items:
            dd = i.normalized_attributes.attributes.get("d_day") or ""
            m = re.match(r"D-(\d+)", dd)
            if m:
                closing.append((int(m.group(1)), i))
        closing.sort(key=lambda x: x[0])
        first = closing[0][1] if closing else (open_items[0] if open_items else None)
        if first is None:
            return f"{today} 기준 접수 중인 지원사업 공고가 없습니다."
        a = first.normalized_attributes.attributes
        return (
            f"{today} 기준 신청 가능한 정부·지자체 지원사업 공고는 총 {len(open_items)}건이며, "
            f"가장 마감이 빠른 공고는 '{first.identity.canonical_name_ko}'"
            f"({a.get('ministry') or a.get('implementing_agency') or '기관 미상'}, {a.get('application_end')} 마감, {a.get('d_day')})입니다."
        )
    priced = [i for i in items if i.offers]
    if not priced:
        return f"{today} 기준 {CATEGORIES[category]['name_ko']} 항목이 없습니다."
    lows = [(i.lowest_display_price() or 10**15, i) for i in priced]
    lows.sort(key=lambda x: x[0])
    lo_item = lows[0][1]
    hi_item = lows[-1][1]
    supplier_ids = {o.supplier_id for i in priced for o in i.offers}
    n_offers = sum(len(i.offers) for i in priced)
    multi = sum(1 for i in priced if len(i.offers) >= 2)
    basis_incl = sum(1 for i in priced if i.price_summary and i.price_summary.basis == "price_krw_vat_incl")
    if basis_incl == 0:
        basis_sentence = "가격은 판매처 표시가 기준이며, VAT 포함 여부가 표기되지 않아 VAT 환산은 하지 않았습니다."
    elif basis_incl == len(priced):
        basis_sentence = "가격 기준은 VAT 포함 환산 최저가이며, VAT 표기가 없는 판매처는 환산하지 않고 별도 표시했습니다."
    else:
        basis_sentence = "가격 기준은 VAT 포함 환산 최저가(표기된 판매처만 환산)이며, VAT 미표기·미확인 판매처는 표시가 기준입니다."
    return (
        f"{today} 기준 {CATEGORIES[category]['name_ko']} {len(priced)}개 품목, {n_offers}개 판매처 가격을 비교했습니다. "
        f"가장 저렴한 품목은 {lo_item.identity.canonical_name_ko}({lo_item.normalized_attributes.spec_summary_ko}) "
        f"{won(lo_item.lowest_display_price())}, 가장 비싼 품목은 {hi_item.identity.canonical_name_ko} "
        f"{won(hi_item.lowest_display_price())}입니다. "
        f"{basis_sentence} "
        f"{multi}개 품목은 판매처가 2곳 이상이라 교차 확인이 가능합니다."
    )


# --------------------------------------------------------------------------
# HTML 렌더링
# --------------------------------------------------------------------------

BASE_URL_DEFAULT = "http://127.0.0.1:8000"


def _item_url(base: str, item_id: str, md: bool = False) -> str:
    return f"{base.rstrip('/')}/item/{item_id}" + (".md" if md else "")


def _compare_url(base: str, category: str, md: bool = False) -> str:
    return f"{base.rstrip('/')}/compare/{category}" + (".md" if md else "")


def build_compare_rows(category: str, items: list[Item], base: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for it in items:
        a = it.normalized_attributes.attributes
        if category == "gov-support":
            rows.append({
                "id": it.identity.id,
                "href": _item_url(base, it.identity.id),
                "md_href": _item_url(base, it.identity.id, md=True),
                "title": it.identity.canonical_name_ko,
                "field": a.get("field") or "—",
                "ministry": a.get("ministry") or "—",
                "agency": a.get("implementing_agency") or "—",
                "period": a.get("application_period") or "—",
                "d_day": a.get("d_day") or "—",
                "status": NOTICE_STATUS_KO.get(a.get("status") or "unknown", "확인 불가"),
                "verified_date": date10(it.provenance_and_trust.verified_at),
            })
        else:
            rows.append({
                "id": it.identity.id,
                "href": _item_url(base, it.identity.id),
                "md_href": _item_url(base, it.identity.id, md=True),
                "name": it.identity.canonical_name_ko,
                "brand": it.identity.brand or "—",
                "mpn": it.identity.mpn or "—",
                "spec": it.normalized_attributes.spec_summary_ko,
                "price": price_cell(it),
                "offers_n": len(it.offers),
                "offers_brief": offers_brief(it),
                "trust": it.provenance_and_trust.trust_grade,
                "verified_date": date10(it.provenance_and_trust.verified_at),
                "verified_at": it.provenance_and_trust.verified_at,
                "is_stale": it.provenance_and_trust.is_stale,
            })
    return rows


def build_jsonld_compare(category: str, items: list[Item], base: str) -> list[dict[str, Any]]:
    meta = CATEGORIES[category]
    url = _compare_url(base, category)
    verified = max((i.provenance_and_trust.verified_at for i in items), default="")
    dataset = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": meta["h1"],
        "description": meta["description"],
        "url": url,
        "keywords": meta["keywords"],
        "inLanguage": "ko-KR",
        "isAccessibleForFree": True,
        "license": "https://creativecommons.org/licenses/by/4.0/",
        "creator": {"@type": "Organization", "name": "K-SpecHub", "url": base.rstrip("/")},
        "dateModified": verified,
        "temporalCoverage": f"{verified[:10]}/{verified[:10]}",
        "variableMeasured": (
            ["price_krw", "vat_included", "price_type", "verified_at"]
            if category != "gov-support" else
            ["application_start", "application_end", "field", "ministry", "implementing_agency"]
        ),
        "distribution": [{
            "@type": "DataDownload",
            "encodingFormat": "application/json",
            "contentUrl": f"{base.rstrip('/')}/data/items.json",
        }],
    }
    elements = []
    for idx, it in enumerate(items, start=1):
        if category == "gov-support":
            a = it.normalized_attributes.attributes
            provider = a.get("ministry") or a.get("implementing_agency") or "정부·공공기관"
            elements.append({
                "@type": "ListItem",
                "position": idx,
                "item": {
                    "@type": "GovernmentService",
                    "name": it.identity.canonical_name_ko,
                    "serviceType": a.get("field"),
                    "provider": {"@type": "GovernmentOrganization", "name": provider},
                    "areaServed": "KR",
                    "url": _item_url(base, it.identity.id),
                    "description": it.normalized_attributes.spec_summary_ko,
                    "identifier": it.identity.id,
                },
            })
        else:
            offers = []
            for o in it.offers:
                price = o.price_krw_vat_incl if o.price_krw_vat_incl is not None else o.price_krw
                verified_date = datetime.fromisoformat(o.verified_at).date()
                valid_until = (verified_date + timedelta(days=it.provenance_and_trust.stale_after_days)).isoformat()
                if o.stock_status == "in_stock":
                    avail = "https://schema.org/InStock"
                elif o.stock_status == "out_of_stock":
                    avail = "https://schema.org/OutOfStock"
                else:
                    avail = "https://schema.org/LimitedAvailability"
                offers.append({
                    "@type": "Offer",
                    "price": price,
                    "priceCurrency": "KRW",
                    "url": o.source_url,
                    "priceValidUntil": valid_until,
                    "availability": avail,
                    "seller": {"@type": "Organization", "name": o.supplier_name},
                    "description": f"{PRICE_TYPE_KO.get(o.price_type, o.price_type)} · " + (
                        "VAT 포함" if o.vat_included is True else ("VAT 별도" if o.vat_included is False else "VAT 표기 없음")),
                })
            props = []
            units = it.normalized_attributes.units
            for k, v in it.normalized_attributes.attributes.items():
                if isinstance(v, (dict, list)):
                    continue
                props.append({"@type": "PropertyValue", "name": k, "value": v,
                              **({"unitText": units[k]} if k in units else {})})
            product: dict[str, Any] = {
                "@type": "Product",
                "name": it.identity.canonical_name_ko,
                "sku": it.identity.id,
                "mpn": it.identity.mpn,
                "category": " > ".join(it.identity.category_path),
                "description": it.normalized_attributes.spec_summary_ko,
                "url": _item_url(base, it.identity.id),
                "additionalProperty": props,
            }
            if it.identity.brand:
                product["brand"] = {"@type": "Brand", "name": it.identity.brand}
            if offers:
                product["offers"] = offers if len(offers) > 1 else offers[0]
            elements.append({"@type": "ListItem", "position": idx, "item": product})
    itemlist = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": meta["h1"],
        "numberOfItems": len(items),
        "itemListElement": elements,
    }
    breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "K-SpecHub", "item": base.rstrip("/") + "/"},
            {"@type": "ListItem", "position": 2, "name": meta["name_ko"], "item": url},
        ],
    }
    return [dataset, itemlist, breadcrumb]


def render_compare_html(category: str, items: list[Item], base: str, verification_meta: dict[str, str] | None = None,
                        ads: dict[str, Any] | None = None) -> str:
    meta = CATEGORIES[category]
    tpl = _env.get_template("compare.html")
    sources_n = sum(len(i.provenance_and_trust.sources) for i in items)
    grades = sorted({i.provenance_and_trust.trust_grade for i in items})
    verified = max((i.provenance_and_trust.verified_at for i in items), default="")
    return tpl.render(
        verification_meta=verification_meta or {},
        ads=ads or {},
        title=f"{meta['h1']} | K-SpecHub",
        description=meta["description"],
        canonical=_compare_url(base, category),
        md_url=_compare_url(base, category, md=True),
        jsonld=[json.dumps(x, ensure_ascii=False) for x in build_jsonld_compare(category, items, base)],
        meta=meta,
        category=category,
        items=items,
        rows=build_compare_rows(category, items, base),
        answer=answer_sentence(category, items),
        n_items=len(items),
        sources_n=sources_n,
        grades=grades,
        verified_at=verified,
        verified_date=verified[:10],
        price_type_ko=PRICE_TYPE_KO,
        trust_ko=TRUST_GRADE_KO,
        is_notice=(category == "gov-support"),
        base=base.rstrip("/"),
        categories=CATEGORIES,
    )


def render_item_html(item: Item, base: str, verification_meta: dict[str, str] | None = None,
                     ads: dict[str, Any] | None = None) -> str:
    meta = CATEGORIES[item.identity.category]
    tpl = _env.get_template("item.html")
    ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": item.identity.canonical_name_ko,
        "url": _item_url(base, item.identity.id),
        "isPartOf": {"@type": "Dataset", "name": "K-SpecHub", "url": base.rstrip("/") + "/"},
        "dateModified": item.provenance_and_trust.verified_at,
    }
    return tpl.render(
        verification_meta=verification_meta or {},
        ads=ads or {},
        title=f"{item.identity.canonical_name_ko} · 규격·단가·출처 | K-SpecHub",
        description=f"{item.identity.canonical_name_ko} — {item.normalized_attributes.spec_summary_ko}. "
                    f"단가·출처·검증시각 {item.provenance_and_trust.verified_at[:10]}.",
        canonical=_item_url(base, item.identity.id),
        md_url=_item_url(base, item.identity.id, md=True),
        jsonld=[json.dumps(ld, ensure_ascii=False)],
        item=item,
        meta=meta,
        attr=item.normalized_attributes.attributes,
        units=item.normalized_attributes.units,
        offers=item.offers,
        ps=item.price_summary,
        prov=item.provenance_and_trust,
        price_type_ko=PRICE_TYPE_KO,
        trust_ko=TRUST_GRADE_KO,
        stock_ko=STOCK_KO,
        source_kind_ko=SOURCE_KIND_KO,
        offers_brief=offers_brief,
        verified_date=item.provenance_and_trust.verified_at[:10],
        base=base.rstrip("/"),
        categories=CATEGORIES,
    )


def render_index_html(items: list[Item], base: str, verification_meta: dict[str, str] | None = None) -> str:
    tpl = _env.get_template("index.html")
    per_cat: dict[str, list[Item]] = {slug: [] for slug in CATEGORIES}
    for it in items:
        per_cat.setdefault(it.identity.category, []).append(it)
    cards = []
    for slug, meta in CATEGORIES.items():
        its = per_cat.get(slug, [])
        cards.append({
            "slug": slug,
            "name_ko": meta["name_ko"],
            "question": meta["question"],
            "n": len(its),
            "href": _compare_url(base, slug),
            "md_href": _compare_url(base, slug, md=True),
            "latest": max((i.provenance_and_trust.verified_at for i in its), default="")[:10],
        })
    verified = max((i.provenance_and_trust.verified_at for i in items), default="")
    guide_cards = [{"slug": g["slug"], "h1": g["h1"], "summary": g["summary"],
                    "href": f"{base.rstrip('/')}/guides/{g['slug']}"} for g in GUIDES]
    ld = [
        {
            "@context": "https://schema.org", "@type": "Organization",
            "name": "K-SpecHub", "url": base.rstrip("/"),
            "description": "한국 전기·배전자재와 공공 지원사업 공고를 표준 스키마로 정규화해 비교하는 AI 우선 데이터 허브 (MVP v0.1).",
        },
        {
            "@context": "https://schema.org", "@type": "WebSite",
            "name": "K-SpecHub", "url": base.rstrip("/"),
            "potentialAction": {"@type": "SearchAction", "target": _compare_url(base, "{category}")},
        },
    ]
    return tpl.render(
        verification_meta=verification_meta or {},
        title="K-SpecHub — 한국 전기·배전자재·공공지원사업 표준 비교 허브 (MVP v0.1)",
        description="차단기·전선·분전반·SMPS·단자대·전자접촉기·릴레이/타이머·EOCR·인버터·SPD 단가와 공공 지원사업 공고를 정규화된 스키마·출처·검증시각과 함께 제공하는 AI 우선 비교 허브.",
        canonical=base.rstrip("/") + "/",
        md_url=base.rstrip("/") + "/llms.txt",
        jsonld=[json.dumps(x, ensure_ascii=False) for x in ld],
        cards=cards,
        guides=guide_cards,
        n_items=len(items),
        n_sources=sum(len(i.provenance_and_trust.sources) for i in items),
        verified_at=verified,
        verified_date=verified[:10],
        base=base.rstrip("/"),
        categories=CATEGORIES,
    )


def render_stats_html(data: dict[str, Any], base: str, verification_meta: dict[str, str] | None = None) -> str:
    """유입 통계 페이지(/stats) — HTML. 데이터는 stats.StatsStore.summary() 결과.

    광고 스크립트·배너·제휴 슬롯을 절대 넣지 않는다(ads 미전달).
    """
    tpl = _env.get_template("stats.html")
    b = base.rstrip("/")
    return tpl.render(
        verification_meta=verification_meta or {},
        title="유입 통계 — AI·검색봇·MCP 호출 | K-SpecHub",
        description="K-SpecHub 검색엔진·AI 봇·MCP 호출 유입 통계 (일자별·봇별·카테고리/품목별).",
        canonical=f"{b}/stats",
        md_url=f"{b}/stats?format=json",
        data=data,
        base=b,
        categories=CATEGORIES,
    )


def render_about_html(base: str, verification_meta: dict[str, str] | None = None) -> str:
    """광고 심사 필수 페이지 — 서비스 소개·데이터 출처 원칙·운영 안내(/about)."""
    tpl = _env.get_template("about.html")
    b = base.rstrip("/")
    ld = {
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "name": "K-SpecHub 서비스 소개",
        "url": f"{b}/about",
        "description": "K-SpecHub의 서비스 소개, 데이터 출처 원칙, 신뢰등급, 광고·제휴 안내, 운영 안내.",
        "isPartOf": {"@type": "WebSite", "name": "K-SpecHub", "url": b + "/"},
    }
    return tpl.render(
        verification_meta=verification_meta or {},
        title="서비스 소개·데이터 출처 원칙 | K-SpecHub",
        description="K-SpecHub는 한국 전기·배전자재와 공공 지원사업 공고를 표준 스키마로 정규화해 비교하는 무료 데이터 허브입니다. 데이터 출처 원칙·신뢰등급·광고/제휴 안내·운영 안내를 확인하세요.",
        canonical=f"{b}/about",
        md_url=f"{b}/llms.txt",
        jsonld=[json.dumps(ld, ensure_ascii=False)],
        base=b,
        categories=CATEGORIES,
    )


def render_privacy_html(base: str, verification_meta: dict[str, str] | None = None) -> str:
    """광고 심사 필수 페이지 — 개인정보처리방침·쿠키/로그 안내(/privacy)."""
    tpl = _env.get_template("privacy.html")
    b = base.rstrip("/")
    ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "name": "K-SpecHub 개인정보처리방침",
        "url": f"{b}/privacy",
        "description": "K-SpecHub의 개인정보처리방침 — 수집 정보, 이용 목적, 보관·파기, 쿠키·광고 안내.",
        "isPartOf": {"@type": "WebSite", "name": "K-SpecHub", "url": b + "/"},
    }
    return tpl.render(
        verification_meta=verification_meta or {},
        title="개인정보처리방침 | K-SpecHub",
        description="K-SpecHub 개인정보처리방침 — 회원가입 없는 무료 서비스, IP·User-Agent 원문 미저장, 유입 통계 목적의 최소 기록, 쿠키·제3자 광고 안내.",
        canonical=f"{b}/privacy",
        md_url=f"{b}/llms.txt",
        jsonld=[json.dumps(ld, ensure_ascii=False)],
        base=b,
        categories=CATEGORIES,
    )


def render_not_found_html(message: str, base: str) -> str:
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<title>404 · K-SpecHub</title><meta name="robots" content="noindex"></head>
<body><h1>404 — 찾을 수 없습니다</h1><p>{message}</p>
<p><a href="{base.rstrip('/')}/">K-SpecHub 홈</a> · <a href="{base.rstrip('/')}/llms.txt">llms.txt</a></p></body></html>"""


def render_guides_html(items: list[Item], base: str, verification_meta: dict[str, str] | None = None) -> str:
    """실무 가이드 목록(/guides) — 사람이 읽는 심층 해설 콘텐츠 목차."""
    tpl = _env.get_template("guides.html")
    b = base.rstrip("/")
    cards = []
    for g in GUIDES:
        cats = [{"name_ko": CATEGORIES[c]["name_ko"], "href": _compare_url(b, c)} for c in g.get("related_categories", []) if c in CATEGORIES]
        cards.append({
            "slug": g["slug"],
            "title": g["title"],
            "h1": g["h1"],
            "summary": g["summary"],
            "updated_at": g.get("updated_at", ""),
            "href": f"{b}/guides/{g['slug']}",
            "cats": cats,
        })
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": "K-SpecHub 실무 가이드",
        "url": f"{b}/guides",
        "description": "전기·배전자재 선정과 단가 비교, 공공 지원사업 신청을 K-SpecHub 실측 데이터로 풀어낸 실무 가이드.",
        "isPartOf": {"@type": "WebSite", "name": "K-SpecHub", "url": b + "/"},
        "hasPart": [{"@type": "Article", "headline": g["title"], "url": f"{b}/guides/{g['slug']}"} for g in GUIDES],
    }
    return tpl.render(
        verification_meta=verification_meta or {},
        title="전기·배전자재 실무 가이드 | K-SpecHub",
        description="MCCB·ELB 차단기 선정, F-CV·TFR-CV 케이블 차이, KC 인증과 VAT 포함 단가 비교, SMPS 용량 산정, 중소기업 지원사업 신청 체크리스트를 K-SpecHub 실측 데이터로 정리한 가이드 모음.",
        canonical=f"{b}/guides",
        md_url=f"{b}/llms.txt",
        jsonld=[json.dumps(ld, ensure_ascii=False)],
        cards=cards,
        catalog=guide_catalog_summary(items),
        updated_at=SITE_UPDATED_AT,
        base=b,
        categories=CATEGORIES,
    )


def render_guide_html(slug: str, items: list[Item], base: str,
                      verification_meta: dict[str, str] | None = None) -> str | None:
    """개별 실무 가이드(/guides/{slug}) — 사람용 HTML. 모르는 slug면 None."""
    g = GUIDE_BY_SLUG.get(slug)
    if g is None:
        return None
    tpl = _env.get_template("guide.html")
    b = base.rstrip("/")
    body = _env.from_string(g["body_html"]).render(base=b)
    by_id = {it.identity.id: it for it in items}
    related_items = []
    for rid in g.get("related_items", []):
        it = by_id.get(rid)
        if it is not None:
            related_items.append({"id": rid, "name": it.identity.canonical_name_ko, "href": _item_url(b, rid)})
    related_cats = [{"slug": c, "name_ko": CATEGORIES[c]["name_ko"], "href": _compare_url(b, c),
                     "md_href": _compare_url(b, c, md=True)}
                    for c in g.get("related_categories", []) if c in CATEGORIES]
    url = f"{b}/guides/{slug}"
    ld = [
        {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": g["h1"],
            "description": g["description"],
            "dateModified": g.get("updated_at", ""),
            "inLanguage": "ko-KR",
            "mainEntityOfPage": url,
            "author": {"@type": "Organization", "name": "K-SpecHub", "url": b + "/"},
            "publisher": {"@type": "Organization", "name": "K-SpecHub", "url": b + "/"},
        },
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "K-SpecHub", "item": b + "/"},
                {"@type": "ListItem", "position": 2, "name": "실무 가이드", "item": f"{b}/guides"},
                {"@type": "ListItem", "position": 3, "name": g["title"], "item": url},
            ],
        },
    ]
    return tpl.render(
        verification_meta=verification_meta or {},
        title=f"{g['title']} | K-SpecHub 가이드",
        description=g["description"],
        canonical=url,
        md_url=f"{b}/llms.txt",
        jsonld=[json.dumps(x, ensure_ascii=False) for x in ld],
        guide={"slug": slug, "title": g["title"], "h1": g["h1"], "summary": g["summary"],
               "description": g["description"], "updated_at": g.get("updated_at", "")},
        body_html=body,
        related_items=related_items,
        related_cats=related_cats,
        catalog=guide_catalog_summary(items),
        base=b,
        categories=CATEGORIES,
    )


# --------------------------------------------------------------------------
# 마크다운 미러 (AI·크롤러가 바로 읽는 동일 데이터)
# --------------------------------------------------------------------------

def _attr_line(attrs: dict[str, Any], units: dict[str, str]) -> str:
    parts = []
    for k, v in attrs.items():
        if v is None or isinstance(v, (dict, list)):
            continue
        u = units.get(k, "")
        parts.append(f"{k}={v}{u}")
    return ", ".join(parts)


def _affiliate_md_block(entries: list[tuple[str, str]]) -> list[str]:
    """AI용 .md 미러에 넣는 제휴 구매 링크 섹션 — 실제 등록된 링크가 있을 때만 호출한다."""
    lines = ["## 제휴 구매 링크 (affiliate_purchase_url)"]
    for label, url in entries:
        lines.append(f"- {label}: {url}")
    lines.append(f"공정위 고지: {COUPANG_DISCLOSURE_AI}")
    lines.append("")
    return lines


def compare_markdown(category: str, items: list[Item], base: str,
                     affiliate: dict | None = None) -> str:
    """AI·크롤러용 마크다운 미러 — 같은 데이터를 토큰을 아껴서 서빙한다.

    HTML 의 JSON-LD·내비게이션·스타일을 덜어내고, 표 + 판매처별 단가 + 출처 링크만 남긴다.
    항목별 상세(지원대상·지원내용 전문 등)는 `/item/{id}.md` 로 분리한다.
    """
    meta = CATEGORIES[category]
    b = base.rstrip("/")
    verified = max((i.provenance_and_trust.verified_at for i in items), default="")
    n_offers = sum(len(i.offers) for i in items)
    lines: list[str] = []
    lines.append(f"# {meta['h1']}")
    lines.append("")
    lines.append(f"> Q: {meta['question']}")
    lines.append(f"> A: {answer_sentence(category, items)}")
    lines.append("")
    lines.append(f"출처 {sum(len(i.provenance_and_trust.sources) for i in items)}건 · 마지막 검증 {verified} · schema v0.1 · HTML {_compare_url(b, category)} · JSON {b}/data/items.json")
    lines.append("")
    lines.append("## 비교표")
    lines.append("")
    if category == "gov-support":
        lines.append("| 공고 | 분야 | 소관부처 | 수행기관 | 접수기간 | 마감 | 상태 |")
        lines.append("|---|---|---|---|---|---|---|")
        for it in items:
            a = it.normalized_attributes.attributes
            lines.append(
                f"| [{it.identity.canonical_name_ko}]({_item_url(b, it.identity.id, md=True)}) | {a.get('field') or '—'} | "
                f"{a.get('ministry') or '—'} | {a.get('implementing_agency') or '—'} | {a.get('application_period') or '—'} | "
                f"{a.get('d_day') or '—'} | {NOTICE_STATUS_KO.get(a.get('status') or 'unknown', '확인 불가')} |"
            )
        lines.append("")
        lines.append("## 공고별 한 줄 요약")
        for it in items:
            a = it.normalized_attributes.attributes
            lines.append(
                f"- `{it.identity.id}` {a.get('field') or '—'} · {(a.get('implementing_agency') or a.get('ministry') or '—')} · "
                f"{a.get('application_period') or '—'} ({a.get('d_day') or '—'}, {NOTICE_STATUS_KO.get(a.get('status') or 'unknown', '확인 불가')}) · "
                f"문의 {(a.get('contact') or '—')[:40]} · 원문 {it.provenance_and_trust.sources[0].url}"
            )
    else:
        lines.append("| 품목 | 브랜드 | 모델 | 규격 | 최저가 | 오퍼 | 확인일 |")
        lines.append("|---|---|---|---|---|---|---|")
        for it in items:
            lines.append(
                f"| [{it.identity.canonical_name_ko}]({_item_url(b, it.identity.id, md=True)}) | {it.identity.brand or '—'} | "
                f"{it.identity.mpn or '—'} | {it.normalized_attributes.spec_summary_ko} | {price_cell(it)} | "
                f"{offers_brief(it)} | {date10(it.provenance_and_trust.verified_at)} |"
            )
        lines.append("")
        lines.append("## 판매처별 단가·출처")
        for it in items:
            price_bits = "; ".join(f"{o.supplier_name} {offer_price_text(o.model_dump())}" for o in it.offers)
            src_bits = ", ".join(s.url for s in it.provenance_and_trust.sources)
            pt = it.provenance_and_trust
            ps = it.price_summary
            summ = f"최저 {won(ps.min_krw)}/중간 {won(ps.median_krw)}/최고 {won(ps.max_krw)} ({ps.basis}, n={ps.n_offers})" if ps else "—"
            lines.append(f"- `{it.identity.id}` {it.identity.canonical_name_ko}: {price_bits} | {summ} | 신뢰 {pt.trust_grade}·{pt.confidence}·교차확인 {'예' if pt.cross_checked else '아니오'} | {src_bits}")
        lines.append("")
    aff_entries: list[tuple[str, str]] = []
    for it in items:
        url = lookup_affiliate(affiliate, it.identity.id, None)
        if url:
            aff_entries.append((f"`{it.identity.id}` {it.identity.canonical_name_ko}", url))
    cat_url = lookup_affiliate(affiliate, None, category)
    if cat_url:
        aff_entries.append((f"{CATEGORIES[category]['name_ko']} 카테고리 제휴 링크", cat_url))
    if aff_entries:
        lines.extend(_affiliate_md_block(aff_entries))
    # 확인 불가 사유 공통 요약 (반복되는 코드만 모아서)
    nr_keys: dict[str, str] = {}
    for it in items:
        for k, v in it.null_reason.items():
            nr_keys.setdefault(k, v)
    if nr_keys:
        lines.append("## null_reason (확인 불가 공통 항목)")
        for k, v in nr_keys.items():
            lines.append(f"- {k}: {v}")
        lines.append("")
    lines.append("---")
    lines.append("가격은 공개 페이지 표시가로 시점·수량·견적에 따라 달라질 수 있습니다. VAT 미표기 오퍼는 포함가로 단정하지 마세요. 계약 전 원문 출처를 확인하세요.")
    return "\n".join(lines) + "\n"


def item_markdown(item: Item, base: str, affiliate: dict | None = None) -> str:
    b = base.rstrip("/")
    a = item.normalized_attributes.attributes
    u = item.normalized_attributes.units
    pt = item.provenance_and_trust
    meta = CATEGORIES[item.identity.category]
    lines: list[str] = []
    lines.append(f"# {item.identity.canonical_name_ko}")
    lines.append("")
    lines.append(f"> {item.identity.canonical_name_ko} — {item.normalized_attributes.spec_summary_ko}. "
                 f"정규 ID `{item.identity.id}` · 마지막 확인 {pt.verified_at[:10]} · 신뢰등급 {pt.trust_grade}.")
    lines.append("")
    lines.append(f"- 정규 ID: `{item.identity.id}`")
    lines.append(f"- 카테고리: {' > '.join(item.identity.category_path)} (`{item.identity.category}`)")
    lines.append(f"- 규격: {item.normalized_attributes.spec_summary_ko}" + (f" ({_attr_line(a, u)})" if _attr_line(a, u) else ""))
    lines.append(f"- 브랜드: {item.identity.brand or '—'} · 모델(MPN): {item.identity.mpn or '—'}")
    if item.identity.name_en:
        lines.append(f"- 영문명: {item.identity.name_en}")
    if item.identity.aliases:
        lines.append(f"- 별칭: {', '.join(item.identity.aliases)}")
    if item.identity.identifiers:
        lines.append("- 식별자: " + ", ".join(f"{k}={v}" for k, v in item.identity.identifiers.items() if v))
    lines.append("")
    if item.offers:
        lines.append("## 판매처·단가")
        lines.append("")
        lines.append("| 판매처 | 표시가 | VAT | 가격유형 | 단위 | MOQ | 재고 | 확인시각 | 출처 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for o in item.offers:
            vat = "포함" if o.vat_included is True else ("별도 → " + won(o.price_krw_vat_incl) if o.vat_included is False else "미표기")
            lines.append(
                f"| {o.supplier_name} | {won(o.price_krw)} | {vat} | {PRICE_TYPE_KO.get(o.price_type, o.price_type)} | {o.unit} | "
                f"{o.moq if o.moq is not None else '—'} | {STOCK_KO.get(o.stock_status, o.stock_status)} | {o.verified_at[:10]} | {o.source_url} |"
            )
        lines.append("")
    if item.price_summary:
        ps = item.price_summary
        lines.append("## 가격 요약")
        lines.append(f"- 최저 {won(ps.min_krw)} / 중간 {won(ps.median_krw)} / 최고 {won(ps.max_krw)} · 오퍼 {ps.n_offers}개 · 기준 `{ps.basis}` · 분산 {ps.spread_pct}% · 비교가능 {ps.comparable}")
        lines.append("")
    if item.identity.category == "gov-support":
        lines.append("## 공고 정보")
        lines.append(f"- 분야: {a.get('field') or '—'} · 소관부처: {a.get('ministry') or '—'} · 수행기관: {a.get('implementing_agency') or '—'}")
        lines.append(f"- 접수기간: {a.get('application_period') or '—'} ({a.get('d_day') or '—'} · {NOTICE_STATUS_KO.get(a.get('status') or 'unknown', '확인 불가')}) · 게시일 {a.get('posted_date') or '—'}")
        lines.append(f"- 신청방법: {a.get('application_method') or '—'}")
        lines.append(f"- 문의처: {a.get('contact') or '—'}")
        if a.get("target"):
            lines.append(f"- 지원대상: {a['target']}")
        if a.get("support_summary"):
            lines.append(f"- 지원내용: {a['support_summary']}")
        lines.append("")
    lines.append("## 출처·신뢰·신선도")
    lines.append(f"- 신뢰등급: {pt.trust_grade} ({TRUST_GRADE_KO[pt.trust_grade]}) · confidence {pt.confidence} · 교차확인 {'예' if pt.cross_checked else '아니오'}")
    lines.append(f"- 검증시각(verified_at): {pt.verified_at} · 신선도 기준 {pt.stale_after_days}일 · 현재 stale: {'예' if pt.is_stale else '아니오'}")
    for s in pt.sources:
        lines.append(f"- [{s.field}] {s.source_name} — {s.url} ({s.trust_grade}, 수집 {s.retrieved_at}, sha256 {str(s.snapshot_sha256)[:12]}…)")
    if item.null_reason:
        lines.append("")
        lines.append("## null_reason — 확인 불가/해당 없음")
        for k, v in item.null_reason.items():
            lines.append(f"- `{k}`: {v}")
    aff_url = lookup_affiliate(affiliate, item.identity.id, item.identity.category)
    if aff_url:
        lines.append("")
        lines.append("## 구매 확인 (제휴 링크 · affiliate_purchase_url)")
        lines.append(f"- affiliate_purchase_url: {aff_url}")
        lines.append(f"- 공정위 고지: {COUPANG_DISCLOSURE_AI}")
    lines.append("")
    lines.append("---")
    lines.append(f"HTML: {_item_url(b, item.identity.id)} · 비교 페이지: {_compare_url(b, item.identity.category)}")
    return "\n".join(lines) + "\n"


def render_api_html(base: str, verification_meta: dict[str, str] | None = None,
                    ads: dict[str, Any] | None = None,
                    examples: dict[str, str] | None = None) -> str:
    """사람용 공개 JSON API v1 문서(/api · /api/v1/docs)."""
    from api import API_SERVER_VERSION, FIELD_NOTES
    tpl = _env.get_template("api.html")
    b = base.rstrip("/")
    ld = {
        "@context": "https://schema.org",
        "@type": "TechArticle",
        "name": "K-SpecHub 공개 JSON API v1 문서",
        "url": f"{b}/api",
        "description": "K-SpecHub 공개 읽기 전용 JSON API v1: /api/v1/grants(지원사업 공고 필터) · /api/v1/specs(전기·배전자재 규격·단가 검색) · OpenAPI 문서.",
        "isPartOf": {"@type": "WebSite", "name": "K-SpecHub", "url": b + "/"},
    }
    return tpl.render(
        verification_meta=verification_meta or {},
        ads=ads or {},
        title="공개 JSON API v1 — 지원사업 공고·전기자재 규격 검색 | K-SpecHub",
        description="K-SpecHub 공개 JSON API v1: GET /api/v1/grants(활성·마감 예정 지원사업 공고 필터), GET /api/v1/specs(전기·배전자재 규격·단가 검색), OpenAPI 3.1 문서. 인증 키 없음·읽기 전용·무료.",
        canonical=f"{b}/api",
        md_url=f"{b}/llms.txt",
        jsonld=[json.dumps(ld, ensure_ascii=False)],
        base=b,
        categories=CATEGORIES,
        api_version="v1",
        server_version=API_SERVER_VERSION,
        field_notes=FIELD_NOTES,
        examples=examples or {},
    )
