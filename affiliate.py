"""K-SpecHub 쿠팡파트너스 제휴 설정 도우미.

두 가지 표면을 분리한다.
1) 사람용 HTML 슬롯(/compare/*, /item/*): `COUPANG_BANNER_HTML` 다이나믹 배너 + 공정위 필수 고지.
2) AI용 표면(.md 미러 · MCP compare_items / prepare_rfq): `COUPANG_AFFILIATE_LINKS`에
   **실제 쿠팡파트너스 제휴 URL(`https://link.coupang.com/...`)이 등록된 항목**에만
   `affiliate_purchase_url`과 공정위 고지를 노출한다.

등록되지 않은 항목에는 임의의 `link.coupang.com` URL을 절대 만들지 않는다(필드 생략).
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

# 영목님 쿠팡파트너스 파트너 ID (kspechub 채널 등록 완료). 환경변수·ad_config.json 으로 덮어쓸 수 있다.
COUPANG_PARTNERS_ID_DEFAULT = "AF2767320"

# 실제 쿠팡파트너스 제휴 링크로 인정하는 호스트 (https 전용)
COUPANG_LINK_HOST = "link.coupang.com"

# 공정위(표시·광고의 공정화에 관한 법률) 필수 고지 문구
# - HTML 슬롯 하단: 쿠팡파트너스 공식 문구 그대로
COUPANG_DISCLOSURE_HTML = (
    "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
)
# - AI 표면(.md · MCP): 제휴 구매 링크를 안내할 때 함께 붙이는 고지
COUPANG_DISCLOSURE_AI = "쿠팡 파트너스 활동의 일환으로 일정액의 수수료를 제공받을 수 있습니다."


def is_coupang_affiliate_url(url: Any) -> bool:
    """실제 쿠팡파트너스 제휴 URL 형식인지 검사한다(https://link.coupang.com/...)."""
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u or any(ch.isspace() for ch in u):
        return False
    try:
        p = urlparse(u)
    except ValueError:
        return False
    return (
        p.scheme == "https"
        and (p.hostname or "").lower() == COUPANG_LINK_HOST
        and bool(p.path.strip("/"))
    )


def _empty_map() -> dict[str, dict[str, str]]:
    return {"items": {}, "categories": {}}


def normalize_affiliate_links(raw: Any) -> dict[str, dict[str, str]]:
    """`COUPANG_AFFILIATE_LINKS` / `ad_config.json` 의 제휴 링크 설정을 정규화한다.

    허용 형태:
      {"items": {"kspec:kr:...": "https://link.coupang.com/..."},
       "categories": {"circuit-breaker": "https://link.coupang.com/..."}}
    또는 평탄한 매핑:
      {"kspec:kr:...": "https://link.coupang.com/...", "circuit-breaker": "https://link.coupang.com/..."}
    실제 쿠팡 제휴 URL이 아니면 조용히 버린다(가짜 링크 생성 금지).
    """
    out = _empty_map()
    if not isinstance(raw, dict):
        return out

    def _put(bucket: str, key: Any, val: Any) -> None:
        if not isinstance(key, str) or not is_coupang_affiliate_url(val):
            return
        out[bucket][key.strip()] = val.strip()

    nested_items = raw.get("items")
    if isinstance(nested_items, dict):
        for k, v in nested_items.items():
            _put("items", k, v)
    nested_cats = raw.get("categories")
    if isinstance(nested_cats, dict):
        for k, v in nested_cats.items():
            _put("categories", k, v)
    for k, v in raw.items():
        if k in ("items", "categories"):
            continue
        if not isinstance(k, str):
            continue
        key = k.strip()
        if not key or not is_coupang_affiliate_url(v):
            continue
        # 품목 ID는 "kspec:kr:..." 처럼 콜론을, 카테고리 slug는 콜론이 없다.
        if ":" in key:
            out["items"][key] = v.strip()
        else:
            out["categories"][key] = v.strip()
    return out


def parse_affiliate_links_json(text: str | None) -> dict[str, dict[str, str]]:
    """환경변수 `COUPANG_AFFILIATE_LINKS`(JSON 문자열) → 정규화 매핑. 오류 시 빈 매핑."""
    if not text or not text.strip():
        return _empty_map()
    try:
        return normalize_affiliate_links(json.loads(text))
    except (json.JSONDecodeError, TypeError, ValueError):
        return _empty_map()


def has_affiliate_links(affiliate: Any) -> bool:
    if not isinstance(affiliate, dict):
        return False
    return bool((affiliate.get("items") or {}) or (affiliate.get("categories") or {}))


def lookup_affiliate(affiliate: Any, item_id: str | None = None,
                     category: str | None = None) -> str | None:
    """품목 ID → 카테고리 순으로 등록된 실제 제휴 URL을 찾는다. 없으면 None."""
    if not isinstance(affiliate, dict):
        return None
    items = affiliate.get("items") or {}
    cats = affiliate.get("categories") or {}
    if item_id and isinstance(items, dict) and item_id in items:
        return items[item_id]
    if category and category != "gov-support" and isinstance(cats, dict) and category in cats:
        return cats[category]
    return None
