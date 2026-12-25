"""K-SpecHub 표준 스키마 v0.1 (3계층 + null_reason).

계층 구조
---------
1. identity                 — 같은 품목을 하나의 정규 ID로 묶는 식별 정보
2. normalized_attributes    — 단위·규격을 정규화한 비교 가능 속성
3. offers / price_summary   — 가격은 항상 가격유형·VAT·단위·수량조건과 함께
4. provenance_and_trust     — 모든 레코드에 출처·관측시각·검증시각·신뢰등급
5. null_reason              — "없음(0)"과 "확인 불가(모름)"를 구분하는 사유 코드

설계 원칙(전략서 §6.1):
- 가격은 `price_type` · `vat_included` · `unit` · `moq` 없이 단독으로 쓰지 않는다.
- 값이 없을 때는 0/빈 문자열이 아니라 `null_reason[field]`에 사유를 남긴다.
- 스키마 변경은 필드 추가만 허용한다(6개월 예고). schema_version으로 관리.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

SCHEMA_VERSION = "0.1"

# --------------------------------------------------------------------------
# 열거형(문자열 리터럴) — JSON 직렬화가 그대로 가능하도록 Literal 사용
# --------------------------------------------------------------------------

TrustGrade = Literal["A", "B", "C"]
# A = 공공기관 공식 원문(기업마당·K-Startup 공고 등)
# B = 공공데이터 재게시·집계(원출처 표기, 예: 나라장터 납품요구 기록을 재게시한 페이지)
# C = 공개 상품·단가 페이지에서 추출한 사실(원문 링크 병기)

PriceType = Literal[
    "g2b_mall_unit",        # 종합쇼핑몰 단가
    "g2b_3rd_party",        # 제3자단가계약
    "g2b_mas_contract",     # 다수공급자계약(MAS) 계약단가
    "g2b_contract_unit",    # 일반 계약단가
    "retail_listed",        # 민간 소매 표시가(온라인 판매가)
    "real_txn_median",      # 실거래 중간값
    "quote",                # 견적 회신가
    "list",                 # 정가(소비자가)
]

StockStatus = Literal["in_stock", "out_of_stock", "unknown"]

SourceKind = Literal["official_notice", "public_record", "public_crawl", "supplier_feed", "public_api"]

NullReasonCode = Literal[
    "not_published",   # 원문에 공개되지 않음
    "not_applicable",  # 이 품목 유형에 해당 없음(예: 공고에 가격 없음)
    "source_blocked",  # 수집 시도했으나 차단(ROBOTS/NETWORK/AUTH)
    "not_checked",     # 아직 확인하지 않음
    "conflicting",     # 출처 간 값이 충돌해 확정하지 않음
]

# 사람이 읽는 사유 코드 접두어(모든 null_reason 값은 "code: 설명" 형식)
NULL_REASON_PREFIXES = tuple(
    ["not_published", "not_applicable", "source_blocked", "not_checked", "conflicting"]
)


def make_null_reason(code: NullReasonCode, detail: str) -> str:
    """`code: 설명` 형식의 null_reason 문자열을 만든다."""
    if code not in NULL_REASON_PREFIXES:  # pragma: no cover - 방어
        raise ValueError(f"unknown null reason code: {code}")
    return f"{code}: {detail}"


def null_reason_code(value: str | None) -> str | None:
    if not value:
        return None
    return value.split(":", 1)[0].strip()


# --------------------------------------------------------------------------
# 1) identity
# --------------------------------------------------------------------------

class Identity(BaseModel):
    """정규 ID와 별칭. `kspec:kr:{category}:{slug}` 형식."""

    id: str = Field(pattern=r"^kspec:kr:[a-z0-9-]+:[a-z0-9][a-z0-9._-]*$")
    canonical_name_ko: str
    name_en: str | None = None
    category: str
    category_path: list[str]
    brand: str | None = None
    mpn: str | None = None
    aliases: list[str] = Field(default_factory=list)
    identifiers: dict[str, str | None] = Field(default_factory=dict)


# --------------------------------------------------------------------------
# 2) normalized_attributes
# --------------------------------------------------------------------------

class NormalizedAttributes(BaseModel):
    """정규화된 비교 속성.

    attributes: 정규 키 → 값(숫자/문자/리스트)
    units:      정규 키 → 단위 기호 (숫자 값이 있는 키만)
    spec_summary_ko: 사람·AI가 바로 인용할 수 있는 한 줄 규격 요약
    """

    attributes: dict[str, Any] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    spec_summary_ko: str


# --------------------------------------------------------------------------
# 가격(offer)과 요약
# --------------------------------------------------------------------------

class PriceOffer(BaseModel):
    supplier_id: str
    supplier_name: str
    price_krw: int = Field(ge=0)
    vat_included: bool | None = None
    price_krw_vat_incl: int | None = Field(
        default=None,
        description="비교용 VAT 포함 환산가. vat_included=True면 그대로, False면 ×1.1, None이면 null.",
    )
    price_type: PriceType
    unit: str = "EA"
    moq: int | None = None
    stock_status: StockStatus = "unknown"
    lead_time_days: int | None = None
    shipping_fee_krw: int | None = None
    source_url: str
    source_kind: SourceKind
    observed_at: str  # ISO-8601 (+09:00)
    verified_at: str  # ISO-8601 (+09:00)
    confidence: float = Field(ge=0.0, le=1.0)
    notes: str | None = None


class PriceSummary(BaseModel):
    min_krw: int | None = None
    median_krw: int | None = None
    max_krw: int | None = None
    n_offers: int = 0
    basis: str = "price_krw_vat_incl"
    spread_pct: float | None = None
    comparable: bool = False


# --------------------------------------------------------------------------
# 4) provenance_and_trust
# --------------------------------------------------------------------------

class SourceRef(BaseModel):
    field: str
    source_name: str
    url: str
    retrieved_at: str
    trust_grade: TrustGrade
    snapshot_sha256: str | None = None


class ProvenanceAndTrust(BaseModel):
    trust_grade: TrustGrade
    confidence: float = Field(ge=0.0, le=1.0)
    verified_at: str
    stale_after_days: int = Field(ge=1)
    is_stale: bool = False
    cross_checked: bool = False
    sources: list[SourceRef] = Field(default_factory=list)


# --------------------------------------------------------------------------
# 3계층 레코드(Item)
# --------------------------------------------------------------------------

class Item(BaseModel):
    schema_version: str = SCHEMA_VERSION
    identity: Identity
    normalized_attributes: NormalizedAttributes
    offers: list[PriceOffer] = Field(default_factory=list)
    price_summary: PriceSummary | None = None
    provenance_and_trust: ProvenanceAndTrust
    null_reason: dict[str, str] = Field(default_factory=dict)
    updated_at: str

    @model_validator(mode="after")
    def _check_null_reasons(self) -> "Item":
        for key, value in self.null_reason.items():
            if null_reason_code(value) not in NULL_REASON_PREFIXES:
                raise ValueError(f"null_reason[{key!r}] must start with a known code: {value!r}")
        return self

    # 편의 접근자 -------------------------------------------------------------
    def offer_count(self) -> int:
        return len(self.offers)

    def best_offer(self) -> PriceOffer | None:
        priced = [o for o in self.offers if o.price_krw_vat_incl is not None]
        if priced:
            return min(priced, key=lambda o: o.price_krw_vat_incl)  # type: ignore[arg-type,return-value]
        if self.offers:
            return min(self.offers, key=lambda o: o.price_krw)
        return None

    def lowest_display_price(self) -> int | None:
        """가장 낮은 비교 가능 가격(VAT 포함 환산 우선, 없으면 표시가)."""
        priced = [o.price_krw_vat_incl for o in self.offers if o.price_krw_vat_incl is not None]
        if priced:
            return min(priced)
        listed = [o.price_krw for o in self.offers]
        return min(listed) if listed else None


class ItemDB(BaseModel):
    """data/items.json 전체 문서."""

    schema_version: str = SCHEMA_VERSION
    name: str = "K-SpecHub"
    generated_at: str
    source_note: str | None = None
    items: list[Item]
