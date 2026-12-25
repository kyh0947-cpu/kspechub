"""K-SpecHub 실측 수집기 (공개 페이지 → raw record → 정규화 Item DB).

실행:
    python collector.py             # 실제 네트워크 수집 후 data/items.json 갱신
    python collector.py --offline   # data/cache/ 에 저장된 HTML 스냅샷으로 재구성

수집 원칙(전략서 §6.2):
- 공공 공고(기업마당·K-Startup)와 공개 상품·단가 페이지의 "사실"만 추출하고 원문 링크를 병기한다.
- robots.txt 가 자동 수집을 금지한 사이트는 수집하지 않는다(collection_log 에 기록).
- 사이트에 부담을 주지 않도록 요청 사이에 간격을 두고, 한 번 받은 HTML 은 data/cache 에 스냅샷으로 남긴다.
- 수집 실패·차단은 사실대로 data/collection_log.json 에 기록한다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, unquote, urljoin

import httpx
from bs4 import BeautifulSoup

from normalizer import KST, build_db, iso, now_kst

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 KSpecHub-MVP-Collector/0.1"
)
HEADERS = {"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"}

# ---------------------------------------------------------------------------
# 수집 대상 URL (실제 접근 가능한 공개 페이지)
# ---------------------------------------------------------------------------

URLS = {
    # 차단기
    "ysmro_jeb_e2s": "https://www.ysmro.com/goods/goods_view.php?goodsNo=1000012071",
    "imarket_jeb_e2s": "https://www.imarket.co.kr/p/1040009200",
    "imarket_seh32": "https://www.imarket.co.kr/p/1040009120",
    "speedmall_abe32fb": "https://www.speedmall.co.kr/product/LL7CT",
    "speedmall_bs32d": "https://www.speedmall.co.kr/product/B36FD",
    "2sk_abe32b": "https://2sk.co.kr/shop_view/?idx=117",
    "punglim_abs32c": "https://e-punglim.co.kr/product/ls%EC%9D%BC%EB%A0%89%ED%8A%B8%EB%A6%AD-mccb-%EB%B0%B0%EC%84%A0%EC%9A%A9-%EC%B0%A8%EB%8B%A8%EA%B8%B0-abs32c-30a/22624/",
    # 전선·케이블
    "icbanq_tfrcv": "https://www.icbanq.com/P014859808",
    "hanjinele_cv": "https://hanjinele.co.kr/product/detail.html?cate_no=0&display_group=0&product_no=1550",
    "koaf_p2": "https://www.koaf147.com/category/tfr-cv-1m%EB%8B%A8%EC%9C%84/638/?page=2",
    "sejin_fcv": "https://www.sejincable.com/goods/goods_view.php?goodsNo=1000002525",
    # 분전반
    "savetax_yk": "https://savetax.now/listing/R26TA01647966000000003",
    "savetax_sj": "https://savetax.now/listing/R26TA01632374010000016",
    "savetax_hk": "https://savetax.now/listing/R25TA00974193000000554",
    "hsbox_es203020": "https://hsbox.co.kr/goods/goods_view.php?goodsNo=1000001629",
    # SMPS
    "ssytms_smps_list": "https://www.ssytms.com/category/SMPS(%ED%8C%8C%EC%9B%8C%EC%84%9C%ED%94%8C%EB%9D%BC%EC%9D%B4)/257/",
    "rcpower_psu": "https://www.rcpower.co.kr/shop/goods/goods_view.php?goodsno=10003189",
    "mpsmall_48v": "https://www.mpsmall.co.kr/goods/goods_view.php?goodsNo=12692",
    # 단자대
    "elecsolution_jotb": "https://elecsolution.co.kr/product/jotb-20-20p-20a-20pin-%ED%84%B0%EB%AF%B8%EB%84%90-%EB%B8%94%EB%A1%9D-%EB%8B%A8%EC%9E%90%EB%8C%80-%EC%A0%84%EC%98%A4%EC%A0%84%EA%B8%B0/22140/",
    "intelrior_block": "https://intelrior.com/product/detail.html?cate_no=0&display_group=0&product_no=4417",
    "imarket_jotb": "https://www.imarket.co.kr/p/622029",
    "bye21_block": "https://www.bye21.co.kr/bye21/teml-temlblock.htm",
    # 공공 지원사업 공고
    "bizinfo_list": "https://www.bizinfo.go.kr/web/lay1/bbs/S1T122C128/AS/74/list.do",
    "kstartup_list": "https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do",
}
BIZ_CHOSEN = [
    "PBLN_000000000128540",
    "PBLN_000000000128538",
    "PBLN_000000000128535",
    "PBLN_000000000128534",
    "PBLN_000000000128531",
    "PBLN_000000000128528",
    "PBLN_000000000128527",
    "PBLN_000000000128526",
]
BIZ_DETAIL = "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId={pid}"
KS_CHOSEN = ["180030", "180027", "180025", "180018"]
KS_DETAIL = "https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?schM=view&pbancSn={sn}&pbancEndYn=N"

# 수집 시도 결과(차단·제외) — 그대로 collection_log 에 남긴다
# (조달청 OpenAPI 항목은 G2B_SERVICE_KEY 가 없을 때만 blocked_or_skipped 에 포함된다 — collect_all 참조)
G2B_SKIPPED_ENTRY: dict[str, Any] = {
    "source": "조달청 나라장터 OpenAPI (apis.data.go.kr)",
    "url": "https://apis.data.go.kr/1230000/at/ShoppingMallPrdctInfoService",
    "outcome": "not_collected",
    "note": "공공데이터포털 활용신청(serviceKey) 필요 — G2B_SERVICE_KEY 환경변수가 없어 호출하지 않고 기존 공개 페이지 수집으로 폴백.",
}
BLOCKED_AND_SKIPPED: list[dict[str, Any]] = [
    G2B_SKIPPED_ENTRY,
    {
        "source": "나라장터 종합쇼핑몰/사전규격 (:8101)",
        "url": "https://www.g2b.go.kr:8101/ep/preparation/prestd/preStdList.do",
        "outcome": "blocked_network",
        "note": "이 실행 환경의 아웃바운드 허용 포트(80/443 등)에 8101 이 없어 연결 불가(연결 오류). 443의 g2b.go.kr 메인은 열림.",
    },
    {
        "source": "다나와 (prod.danawa.com)",
        "url": "https://prod.danawa.com/info/?pcode=6904294",
        "outcome": "blocked_http403",
        "note": "robots.txt·상품 페이지 모두 HTTP 403 (Akamai 차단). 검색 결과 요약만 확인하고 레코드로 채택하지 않음.",
    },
    {
        "source": "에누리 (price.enuri.com)",
        "url": "https://price.enuri.com/catalog/118000820",
        "outcome": "blocked_http403",
        "note": "robots.txt HTTP 403 으로 차단 — 수집하지 않음.",
    },
    {
        "source": "방주몰 (bangjumall.co.kr)",
        "url": "https://www.bangjumall.co.kr/goods/goods_view.php?goodsNo=1000047153",
        "outcome": "skipped_robots",
        "note": "robots.txt: User-agent * Disallow: / (네이버·구글 등 지정 봇만 허용) → 수집하지 않음.",
    },
    {
        "source": "도돌라이팅 (dodolighting.co.kr)",
        "url": "https://www.dodolighting.co.kr/goods/goods_view.php?goodsNo=1000000714",
        "outcome": "skipped_robots",
        "note": "robots.txt: User-agent * Disallow: / → 수집하지 않음.",
    },
    {
        "source": "디바이스마트 (devicemart.co.kr)",
        "url": "https://www.devicemart.co.kr/goods/view?no=12378208",
        "outcome": "skipped_policy",
        "note": "robots.txt 상단에 '검색엔진 색인 목적 외 자동 수집 금지' 명시 → 수집하지 않음.",
    },
    {
        "source": "슈나이더일렉트릭 코리아 (se.com)",
        "url": "https://www.se.com/kr/ko/",
        "outcome": "blocked_http403",
        "note": "HTTP 403 — 수집하지 않음.",
    },
    {
        "source": "LS전선 (ls-cable.com)",
        "url": "https://www.ls-cable.com/",
        "outcome": "blocked_dns",
        "note": "호스트 이름 확인 실패(ERR 6) — 접속 불가.",
    },
    {
        "source": "savetax.now — 나라장터 재게시 페이지",
        "url": "https://savetax.now/listing/R26TA01647966000000003",
        "outcome": "collected_with_caveat",
        "note": "robots.txt 는 일반 UA(*)에 Allow, AI 봇 이름(GPTBot·OAI-SearchBot·ClaudeBot)에는 Disallow. 일반 UA로 1회 열람해 분전반 계약단가 사실만 추출하고 원출처(나라장터 납품요구 기록)를 병기. 페이지 자체가 'AI 분석 추정'이라 고지하므로 신뢰등급 B로 표시.",
    },
]

# ---------------------------------------------------------------------------
# HTTP / 파싱 헬퍼
# ---------------------------------------------------------------------------

class Fetcher:
    def __init__(self, offline: bool = False):
        self.offline = offline
        self.log: list[dict[str, Any]] = []
        self.client = httpx.Client(headers=HEADERS, follow_redirects=True, timeout=35.0)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def close(self) -> None:
        self.client.close()

    def get(self, key: str, url: str, encoding: str | None = None, referer: str | None = None) -> tuple[str, str, str] | None:
        """(html_text, retrieved_at, sha256) 반환. 실패 시 None + log."""
        cache_file = CACHE_DIR / f"{key}.html"
        meta_file = CACHE_DIR / f"{key}.meta.json"
        if self.offline:
            if cache_file.exists() and meta_file.exists():
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                return cache_file.read_text(encoding="utf-8", errors="ignore"), meta["retrieved_at"], meta["sha256"]
            self.log.append({"key": key, "url": url, "outcome": "missing_cache"})
            return None
        try:
            h = dict(HEADERS)
            if referer:
                h["Referer"] = referer
            r = self.client.get(url, headers=h)
            raw = r.content
            if encoding:
                text = raw.decode(encoding, errors="ignore")
            else:
                ctype = r.headers.get("content-type", "")
                m = re.search(r"charset=([\w-]+)", ctype, re.I)
                if m and m.group(1).lower() in ("euc-kr", "ks_c_5601-1987", "cp949"):
                    text = raw.decode("euc-kr", errors="ignore")
                else:
                    text = r.text
            sha = hashlib.sha256(raw).hexdigest()
            retrieved_at = iso()
            if r.status_code == 200:
                cache_file.write_text(text, encoding="utf-8")
                meta_file.write_text(json.dumps({"url": str(r.url), "retrieved_at": retrieved_at, "sha256": sha,
                                                 "status": r.status_code, "bytes": len(raw)}, ensure_ascii=False), encoding="utf-8")
            self.log.append({"key": key, "url": url, "final_url": str(r.url), "status": r.status_code,
                             "bytes": len(raw), "sha256": sha, "retrieved_at": retrieved_at,
                             "outcome": "ok" if r.status_code == 200 else f"http_{r.status_code}"})
            time.sleep(0.6)
            if r.status_code != 200:
                return None
            return text, retrieved_at, sha
        except Exception as e:  # noqa: BLE001
            self.log.append({"key": key, "url": url, "outcome": "error", "error": repr(e)})
            return None


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def clean_text(html: str) -> str:
    soup = soup_of(html)
    for s in soup(["script", "style", "noscript"]):
        s.decompose()
    return re.sub(r"\n{2,}", "\n", soup.get_text("\n", strip=True))


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def to_int(text: str | None) -> int | None:
    if text is None:
        return None
    m = re.search(r"\d[\d,]*", text)
    return int(m.group(0).replace(",", "")) if m else None


def og_title(html: str) -> str:
    soup = soup_of(html)
    og = soup.find("meta", property="og:title")
    if og and og.get("content"):
        return og["content"].strip()
    if soup.title and soup.title.string:
        return soup.title.string.strip()
    return ""


def normalize_brand(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    s = re.sub(r"^\(주\)\s*|\s*\(주\)$|^주식회사\s*|\s*주식회사$|\(주\)", "", s).strip()
    s = re.sub(r"\s*\(주\)", "", s).strip()
    return s or None


def base_record(cat: str, source_key: str, supplier_name: str, source_url: str, retrieved_at: str,
                sha: str, trust_grade: str = "C", source_kind: str = "public_crawl") -> dict[str, Any]:
    return {
        "category": cat,
        "supplier_key": source_key,
        "supplier_name": supplier_name,
        "source_url": source_url,
        "source_name": f"{supplier_name} 공개 페이지",
        "source_kind": source_kind,
        "trust_grade": trust_grade,
        "retrieved_at": retrieved_at,
        "snapshot_sha256": sha,
    }


# ---------------------------------------------------------------------------
# 조달청 나라장터 쇼핑몰 품목정보 OpenAPI (공공데이터포털 15129471) — G2B_SERVICE_KEY
#   - G2B_SERVICE_KEY 환경변수가 있을 때만 호출한다. 없으면 기존 공개 페이지 수집만 진행(폴백).
#   - 공식 계약단가이므로 trust_grade="A" · source_kind="public_api" 로 기록해
#     기존 소매 오퍼가 있는 같은 품목(ID)이면 신뢰등급이 A 로 승격된다(정규화기: 최고 등급 채택).
#   - 엔드포인트(2026-12 데이터.go.kr 문서 기준):
#       https://apis.data.go.kr/1230000/at/ShoppingMallPrdctInfoService/getMASCntrctPrdctInfoList
#                                                                 /getThptyUcntrctPrdctInfoList
#                                                                 /getUcntrctPrdctInfoList
#   - 환경변수로 조정 가능:
#       G2B_SERVICE_KEY  공공데이터포털 인증키(필수, 없으면 건너뜀)
#       G2B_OPERATIONS   쉼표 구분 부분집합: mas,thpty,ucntrct (기본: 세 개 모두)
#       G2B_QUERY_NAMES  품명(prdctClsfcNoNm) 후보, 쉼표 구분 — API는 품명이 정확히 일치해야 필터가 걸림
#       G2B_NUM_ROWS     페이지당 행수(기본 100) · G2B_MAX_PAGES 페이지 상한(기본 3)
#       G2B_API_BASE     API 기본 URL(기본 상단 상수)
#   - serviceKey 는 URL·로그·source_url 어디에도 남기지 않는다.
# ---------------------------------------------------------------------------

G2B_API_BASE = "https://apis.data.go.kr/1230000/at/ShoppingMallPrdctInfoService"
G2B_OPERATIONS: dict[str, dict[str, str]] = {
    "mas": {"path": "getMASCntrctPrdctInfoList", "label": "다수공급자계약 품목정보", "price_type": "g2b_mas_contract"},
    "thpty": {"path": "getThptyUcntrctPrdctInfoList", "label": "제3자단가계약 품목정보", "price_type": "g2b_3rd_party"},
    "ucntrct": {"path": "getUcntrctPrdctInfoList", "label": "일반단가계약 품목정보", "price_type": "g2b_contract_unit"},
}
# 기본 품명 후보(data.go.kr 안내: prdctClsfcNoNm 은 정확히 일치해야 필터가 걸림).
# 실호출 시 사이트 분류명 확인 후 G2B_QUERY_NAMES 로 덮어쓰기.
G2B_DEFAULT_QUERY_NAMES = ("누전차단기", "배선용차단기", "분전반", "전력케이블", "직류전원장치", "단자대")
G2B_KNOWN_BRANDS = (
    "진흥전기", "서울산전", "LS일렉트릭", "LS산전", "LS전선", "용광전기", "세진이엘이시",
    "한국이엔씨", "HSBOX", "삼원액트", "알씨파워", "전오전기", "동아뉴텍", "보영전기", "카이스전자",
)

G2BTransport = Callable[[str, dict[str, Any]], tuple[int, Any]]


def g2b_service_key() -> str:
    """환경변수 G2B_SERVICE_KEY (공공데이터포털 조달청 OpenAPI 인증키)."""
    return os.environ.get("G2B_SERVICE_KEY", "").strip()


def _g2b_default_transport(url: str, params: dict[str, Any]) -> tuple[int, Any]:
    r = httpx.get(url, params=params, timeout=30.0)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"_raw_text": r.text[:500]}


def _to_int_safe(value: Any) -> int | None:
    if value is None:
        return None
    m = re.search(r"\d[\d,]*", str(value))
    if not m:
        return None
    try:
        return int(m.group(0).replace(",", ""))
    except ValueError:  # pragma: no cover
        return None


def _g2b_pick(row: dict[str, Any], *names: str) -> Any:
    for n in names:
        v = row.get(n)
        if v not in (None, ""):
            return v
    return None


def _g2b_extract_items(payload: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """공공데이터포털 JSON 응답에서 item 목록과 header 메타를 추출한다.

    정상: {"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": [...]}, "totalCount": N}}}
    오류: {"OpenAPI_ServiceResponse": {"cmmMsgHeader": {...}}}
    """
    if not isinstance(payload, dict):
        return [], {"resultCode": "parse_error", "resultMsg": "payload is not a JSON object", "totalCount": None}
    if "OpenAPI_ServiceResponse" in payload:
        h = (payload.get("OpenAPI_ServiceResponse") or {}).get("cmmMsgHeader") or {}
        return [], {"resultCode": str(h.get("returnAuthMsg") or h.get("errMsg") or "api_error"),
                    "resultMsg": str(h.get("returnReasonCode") or ""), "totalCount": None}
    resp = payload.get("response") if isinstance(payload.get("response"), dict) else payload
    header = resp.get("header") if isinstance(resp.get("header"), dict) else {}
    body = resp.get("body") if isinstance(resp.get("body"), dict) else {}
    items = body.get("items")
    if isinstance(items, dict):
        items = items.get("item")
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        items = []
    meta = {"resultCode": str(header.get("resultCode", "")), "resultMsg": str(header.get("resultMsg", "")),
            "totalCount": _to_int_safe(body.get("totalCount"))}
    return [it for it in items if isinstance(it, dict)], meta


def _g2b_category(name: str, spec: str) -> str | None:
    t = f"{name} {spec}".upper()
    if "차단기" in t or "ELCB" in t or "MCCB" in t:
        return "circuit-breaker"
    if "분전반" in t or "분전함" in t:
        return "distribution-panel"
    if "케이블" in t or "전선" in t or "TFR-CV" in t or "F-CV" in t:
        return "cable"
    if "SMPS" in t or "전원장치" in t or "파워서플라이" in t or "전원공급" in t:
        return "smps"
    if "단자대" in t or "터미널" in t:
        return "terminal-block"
    return None


_G2B_MPN_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{1,5}[A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)*)(?![A-Za-z0-9])")
_G2B_UNIT_TOKENS = ("SQ", "KA", "AF", "MM", "CM", "KVA", "KW", "AC", "DC", "ELCB", "MCCB", "SMPS", "CV", "TFR", "KS", "KC")
_G2B_QTY_RE = re.compile(r"^\d+(?:\.\d+)?(?:V|A|W|KA|MA|MM|SQ|P|E|AF|M|C|HZ)$", re.I)


def _g2b_guess_mpn(*texts: str | None) -> str | None:
    """규격 문자열에서 모델명 후보를 보수적으로 추출한다(예: 'JEB-E2S', 'SEH-32', 'BS32d')."""
    for text in texts:
        for m in _G2B_MPN_RE.finditer(text or ""):
            tok = m.group(1)
            has_digit = bool(re.search(r"\d", tok))
            looks_like_model = "-" in tok and len(tok) >= 5  # 예: YK-DIST-S
            if not (has_digit or looks_like_model):
                continue
            if _G2B_QTY_RE.match(tok):
                continue
            if tok.upper() in _G2B_UNIT_TOKENS:
                continue
            if re.match(r"^\d+(?:\.\d+)?P\d*E?$", tok, re.I):
                continue
            return tok
    return None


def _g2b_unit(raw: Any) -> str:
    s = str(raw or "EA").strip()
    if s in ("개", "EA", "ea", "PC", "pc", "단"):
        return "EA"
    if s.upper() in ("M", "미터", "METER"):
        return "M"
    return s or "EA"


def _g2b_row_to_record(row: dict[str, Any], op_key: str, op_meta: dict[str, str],
                       source_url: str, retrieved_at: str) -> dict[str, Any] | None:
    """조달청 쇼핑몰 품목정보 1행 → K-SpecHub raw record (신뢰등급 A)."""
    name = str(_g2b_pick(row, "prdctClsfcNoNm", "dtilPrdctClsfcNoNm", "prdctNm", "prdctNmKor") or "")
    spec = str(_g2b_pick(row, "prdctSpecNm", "prdctSpec", "specNm", "prdctIdntNoNm") or "")
    title = norm_ws(f"{name} {spec}".strip())
    if not title:
        return None
    cat = _g2b_category(name, spec)
    if cat is None:
        return None
    price_raw = _g2b_pick(row, "prdctUprc", "prdctPrc", "prdctUnitPrc", "unitPrc", "price")
    price = _to_int_safe(price_raw)
    if price is None or price <= 0:
        return None

    brand_raw = _g2b_pick(row, "mnfcturNm", "makeNm", "brandNm", "prdctMakerNm")
    brand = normalize_brand(str(brand_raw)) if brand_raw else None
    if not brand:
        brand = next((b for b in G2B_KNOWN_BRANDS if b in title), None)
    mpn_raw = _g2b_pick(row, "mpn", "modelNo", "prdctModelNo", "prdctSpecIdntNo")
    mpn = str(mpn_raw).strip() if mpn_raw else None
    if not mpn and cat != "cable":
        mpn = _g2b_guess_mpn(spec, name)

    contractor = str(_g2b_pick(row, "cntrctCorpNm", "corpNm", "cntrctCorpNmKor") or "계약업체 미상").strip()
    bizno = _g2b_pick(row, "cntrctCorpBizno", "bizno", "brn")
    unit = _g2b_unit(_g2b_pick(row, "prdctUnit", "unit"))
    item_id = _g2b_pick(row, "prdctIdntNo", "prdctIdntNoNm")
    contract_no = _g2b_pick(row, "cntrctNo", "shopngCntrctNo")
    contract_method = _g2b_pick(row, "cntrctMthdNm", "cntrctCnclsStleNm")
    cstart = _g2b_pick(row, "cntrctBgnDate", "cntrctStartDate")
    cend = _g2b_pick(row, "cntrctEndDate", "cntrctEndDate")

    supplier_key = f"g2b_{op_key}_{str(bizno) if bizno else slug_safe(contractor)}"
    rec = base_record(cat, supplier_key, f"조달청 나라장터 / {contractor}", source_url, retrieved_at,
                      "", trust_grade="A", source_kind="public_api")
    rec["source_name"] = f"조달청 나라장터 쇼핑몰 OpenAPI({op_meta['label']})"
    rec.update({
        "raw_title": title,
        "brand": brand,
        "mpn": mpn,
        "price_krw": price,
        "vat_included": None,
        "price_type": op_meta["price_type"],
        "unit": unit,
        "moq": None,
        "stock_status": "unknown",
        "identifiers": {
            "g2b_item_id": str(item_id) if item_id else None,
            "g2b_contract_no": str(contract_no) if contract_no else None,
            "g2b_contract_corp_bizno": str(bizno) if bizno else None,
            "g2b_contract_method": str(contract_method) if contract_method else None,
        },
        "extra": ({"contract_period": f"{cstart or '?'} ~ {cend or '?'}"} if (cstart or cend) else {}),
        "notes": (f"조달청 나라장터 쇼핑몰 OpenAPI({op_meta['label']}) 공식 계약단가 · 계약업체 {contractor}"
                  + (f" · 계약방식 {contract_method}" if contract_method else "")
                  + " · VAT 구분은 API 응답에 없어 미표기."),
        "confidence": 0.95,
        "null_reason": {
            "offers.vat_included": "not_published: 조달청 OpenAPI 응답에 VAT 포함/별도 구분 필드 없음",
        },
    })
    return rec


def slug_safe(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "", text or "")[:24].lower()
    return s or "corp"


def collect_g2b(f: Fetcher | None = None, *, service_key: str | None = None,
                transport: G2BTransport | None = None,
                log: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """조달청 나라장터 쇼핑몰 품목정보 OpenAPI 로 실단가(신뢰등급 A)를 수집한다.

    G2B_SERVICE_KEY(또는 service_key 인자)가 없으면 네트워크를 호출하지 않고
    skipped_missing_key 로그만 남긴다 → 기존 공개 페이지 수집 결과만 사용하는 안전한 폴백.
    """
    sink: list[dict[str, Any]] = log if log is not None else (f.log if f is not None else [])
    key = (service_key if service_key is not None else g2b_service_key()).strip()
    if not key:
        sink.append({"key": "g2b_openapi", "outcome": "skipped_missing_key",
                     "note": "G2B_SERVICE_KEY 미설정 → 조달청 OpenAPI 를 호출하지 않고 기존 공개 페이지 수집으로 폴백."})
        return []

    fetch = transport or _g2b_default_transport
    base = (os.environ.get("G2B_API_BASE") or G2B_API_BASE).rstrip("/")
    ops_raw = os.environ.get("G2B_OPERATIONS", "").strip()
    op_keys = [o.strip() for o in ops_raw.split(",") if o.strip() in G2B_OPERATIONS] or list(G2B_OPERATIONS.keys())
    q_raw = os.environ.get("G2B_QUERY_NAMES", "").strip()
    query_names = tuple(q.strip() for q in q_raw.split(",") if q.strip()) or G2B_DEFAULT_QUERY_NAMES
    num_rows = max(1, int(os.environ.get("G2B_NUM_ROWS", "100") or 100))
    max_pages = max(1, int(os.environ.get("G2B_MAX_PAGES", "3") or 3))
    # data.go.kr 인증키는 이미 URL 인코딩된 형태로 발급되는 경우가 있어 한 번 풀어서 params 로 넘긴다(이중 인코딩 방지).
    key_param = unquote(key)

    records: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    retrieved_at = iso()
    for op_key in op_keys:
        meta = G2B_OPERATIONS[op_key]
        url = f"{base}/{meta['path']}"
        for q in query_names:
            for page in range(1, max_pages + 1):
                public_url = (f"{url}?pageNo={page}&numOfRows={num_rows}&type=json&inqryDiv=1"
                              f"&prdctClsfcNoNm={quote(q)}")
                params = {"pageNo": page, "numOfRows": num_rows, "type": "json", "inqryDiv": 1,
                          "prdctClsfcNoNm": q, "serviceKey": key_param}
                try:
                    status, payload = fetch(url, params)
                    items, pmeta = _g2b_extract_items(payload)
                except Exception as e:  # noqa: BLE001
                    sink.append({"key": f"g2b_{op_key}", "url": public_url, "query": q, "page": page,
                                 "outcome": "error", "error": repr(e)})
                    break
                ok_result = status == 200 and items and pmeta.get("resultCode") in ("00", "0", "")
                outcome = "ok" if ok_result else (f"http_{status}" if status != 200 else ("api_error" if not items else "ok"))
                sink.append({"key": f"g2b_{op_key}", "url": public_url, "query": q, "page": page,
                             "status": status, "resultCode": pmeta.get("resultCode"),
                             "resultMsg": pmeta.get("resultMsg"), "count": len(items), "outcome": outcome})
                if not items:
                    break
                for row in items:
                    rec = _g2b_row_to_record(row, op_key, meta, public_url, retrieved_at)
                    if rec is None:
                        continue
                    dedupe_key = (op_key, rec["supplier_key"], rec.get("mpn"), rec["raw_title"], rec["price_krw"])
                    if dedupe_key in seen:
                        continue
                    seen.add(dedupe_key)
                    records.append(rec)
                total = pmeta.get("totalCount")
                if isinstance(total, int) and page * num_rows >= total:
                    break
                if len(items) < num_rows:
                    break
    return records


# ---------------------------------------------------------------------------
# 개별 소스 파서
# ---------------------------------------------------------------------------

def collect_ysmro(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("ysmro_jeb_e2s", URLS["ysmro_jeb_e2s"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html)  # 누전 차단기 JEB-E2S (20A)
    price = to_int(re.search(r"판매가\s*:?\s*([\d,]+)", txt).group(1)) if re.search(r"판매가\s*:?\s*([\d,]+)", txt) else None
    if price is None:
        return []
    model = re.search(r"모델명\s*:?\s*([^\s]+(?:\s*\([^)]*\))?)", txt)
    mpn = re.sub(r"\s*\(.*\)", "", model.group(1)).strip() if model else "JEB-E2S"
    shipping = to_int(re.search(r"배송비\s*:?\s*([\d,]+)원", txt).group(1)) if re.search(r"배송비\s*:?\s*([\d,]+)원", txt) else None
    rec = base_record("circuit-breaker", "ysmro", "영스엠알오", URLS["ysmro_jeb_e2s"], at, sha)
    rec.update({
        "raw_title": "진흥전기 누전차단기 JEB-E2S 20A 2.5kA 2P2E",
        "brand": "진흥전기", "mpn": mpn,
        "price_krw": price, "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": None, "stock_status": "unknown", "shipping_fee_krw": shipping,
        "extra": {"kind": "ELCB", "rated_current_a": 20, "breaking_capacity_ka": 2.5, "poles": 2},
        "notes": "판매 페이지 표시가. VAT 표기 없음. 배송비 3,000원(60,000원 이상 무료).",
        "confidence": 0.8,
    })
    return [rec]


def _imarket_common(html: str) -> tuple[str, str]:
    soup = soup_of(html)
    h = soup.find("h1")
    title = h.get_text(" ", strip=True) if h and h.get_text(strip=True) else og_title(html)
    return title, norm_ws(clean_text(html))


def collect_imarket(f: Fetcher) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # 1) 진흥전기 JEB-E2S 20A
    res = f.get("imarket_jeb_e2s", URLS["imarket_jeb_e2s"], referer="https://www.imarket.co.kr/")
    if res:
        html, at, sha = res
        title, txt = _imarket_common(html)
        m = re.search(r"1040009200\s+JEB-E2S\s+2\s+20\s+2\.5\s+\d+월 \d+일\s*출고예정\s+([\d,]+)원", txt)
        moq_m = re.search(r"\[진흥전기\] 누전차단기 JEB-E2S \(20A.*?최소주문수량\s*(\d+)PC", txt)
        if m:
            rec = base_record("circuit-breaker", "imarket", "아이마켓", URLS["imarket_jeb_e2s"], at, sha)
            rec.update({
                "raw_title": "진흥전기 누전차단기 JEB-E2S 20A 2.5kA 2P2E",
                "brand": "진흥전기", "mpn": "JEB-E2S",
                "price_krw": to_int(m.group(1)), "vat_included": False, "price_type": "retail_listed", "unit": "PC",
                "moq": int(moq_m.group(1)) if moq_m else None, "stock_status": "in_stock",
                "extra": {"kind": "ELCB", "rated_current_a": 20, "breaking_capacity_ka": 2.5, "poles": 2},
                "notes": "VAT 별도 표기(6,700원) · 최소주문 5PC · 12월 28일 출고예정.",
                "confidence": 0.85,
            })
            out.append(rec)
    # 2) 서울산전 SEH-32 / SCH-32 (같은 페이지의 옵션표)
    res = f.get("imarket_seh32", URLS["imarket_seh32"], referer="https://www.imarket.co.kr/")
    if res:
        html, at, sha = res
        title, txt = _imarket_common(html)
        for code, mpn, pat, moq_pat, spec_k in [
            ("1040009120", "SEH-32",
             r"1040009120\s+SEH-32\s+2\s+20\s+2\.5\s+\d+월 \d+일\s*출고예정\s+([\d,]+)원",
             r"서울산전\] 누전차단기 SEH-32 \(20A.*?최소주문수량\s*(\d+)PC", 2.5),
            ("1040009119", "SCH-32",
             r"1040009119\s+SCH-32 \(2\.5\)\s+2\s+20\s+2\.5\s+\d+월 \d+일\s*출고예정\s+([\d,]+)원",
             r"서울산전\] 누전차단기 SCH-32 브랜드.*?최소주문수량\s*(\d+)PC", 2.5),
        ]:
            m = re.search(pat, txt)
            if not m:
                continue
            moq_m = re.search(moq_pat, txt)
            rec = base_record("circuit-breaker", "imarket", "아이마켓", URLS["imarket_seh32"], at, sha)
            rec.update({
                "raw_title": f"서울산전 누전차단기 {mpn} 20A 2.5kA 2P",
                "brand": "서울산전", "mpn": mpn,
                "price_krw": to_int(m.group(1)), "vat_included": False, "price_type": "retail_listed", "unit": "PC",
                "moq": int(moq_m.group(1)) if moq_m else None, "stock_status": "in_stock",
                "extra": {"kind": "ELCB", "rated_current_a": 20, "breaking_capacity_ka": spec_k, "poles": 2},
                "notes": f"VAT 별도 표기 · 상품코드 {code} · 12월 28일 출고예정.",
                "confidence": 0.85,
            })
            out.append(rec)
    return out


def collect_speedmall(f: Fetcher) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    # ABE32Fb 30A
    res = f.get("speedmall_abe32fb", URLS["speedmall_abe32fb"])
    if res:
        html, at, sha = res
        txt = norm_ws(clean_text(html))
        m = re.search(r"([\d,]+)\s*원\s*VAT 포함\s*\(VAT 별도\s*([\d,]+)\s*원\)", txt)
        model = re.search(r"모델명\s+([A-Z0-9a-z\-]+)", txt)
        af = re.search(r"암페어프레임\s+(\d+)AF", txt)
        poles = re.search(r"극수\s+(\d+)P", txt)
        cur = re.search(r"정격전류\s+(\d+)A", txt)
        brk = re.search(r"비고\s+([\d.]+)kA", txt)
        if m and model:
            rec = base_record("circuit-breaker", "speedmall", "스피드몰", URLS["speedmall_abe32fb"], at, sha)
            rec.update({
                "raw_title": f"LS일렉트릭 배선용차단기 {model.group(1)} 30A 2.5kA 2P 50AF",
                "brand": "LS일렉트릭", "mpn": model.group(1),
                "price_krw": to_int(m.group(1)), "vat_included": True, "price_type": "retail_listed", "unit": "EA",
                "moq": 1, "stock_status": "unknown",
                "extra": {"kind": "MCCB", "rated_current_a": to_int(cur.group(1)) if cur else 30,
                          "breaking_capacity_ka": float(brk.group(1)) if brk else 2.5,
                          "poles": to_int(poles.group(1)) if poles else 2,
                          "frame_af": to_int(af.group(1)) if af else None},
                "notes": "VAT 포함 표시가(23,100원, 별도 21,000원). 주문제작 안내 있음.",
                "confidence": 0.85,
            })
            out.append(rec)
    # BS32d 옵션 3종 (15A/20A/30A)
    res = f.get("speedmall_bs32d", URLS["speedmall_bs32d"])
    if res:
        html, at, sha = res
        txt = norm_ws(clean_text(html))
        for m in re.finditer(
            r"2P,\s*(\d+)A,\s*([\d.]+)kA\s+(B\w+)\s+BS32d\s+LS일렉트릭\(주\)\(LS ELECTRIC\)\s+단위\s*:\s*EA\s+([\d,]+)\s*원\s*\(VAT 별도\s*([\d,]+)\s*원\)",
            txt,
        ):
            amp, brk, opt_code, price_incl = int(m.group(1)), float(m.group(2)), m.group(3), to_int(m.group(4))
            title = f"LS일렉트릭 배선용차단기 BS32d {amp}A {brk:g}kA 2P"
            rec = base_record("circuit-breaker", "speedmall", "스피드몰", URLS["speedmall_bs32d"], at, sha)
            rec.update({
                "raw_title": title, "brand": "LS일렉트릭", "mpn": "BS32d",
                "price_krw": price_incl, "vat_included": True, "price_type": "retail_listed", "unit": "EA",
                "moq": 1, "stock_status": "unknown",
                "extra": {"kind": "MCCB", "rated_current_a": amp, "breaking_capacity_ka": brk, "poles": 2},
                "notes": f"VAT 포함 표시가 · 옵션코드 {opt_code} · 주택분기회로용(KS C 8321).",
                "confidence": 0.85,
            })
            out.append(rec)
    return out


def collect_2sk(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("2sk_abe32b", URLS["2sk_abe32b"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html).split(":")[0].strip()  # ABE32b, LS산전 분전반용차단기
    m = re.search(r"([\d,]+)\s*원", txt)
    price = to_int(m.group(1)) if m else None
    if price is None:
        return []
    frame = re.search(r"Frame \[AF\]\s*([\d]+AF)", txt)
    poles = re.search(r"Pole\s*(\d+)Pole", txt)
    ka_m = re.search(r"kA\s*\|?\s*([^|]{0,40})", txt)
    rec = base_record("circuit-breaker", "2sk", "투에스케이(2SK)", URLS["2sk_abe32b"], at, sha)
    rec.update({
        "raw_title": "LS일렉트릭 배선용차단기 ABE32b 30A 2P (분전반용)",
        "brand": "LS일렉트릭", "mpn": "ABE32b",
        "price_krw": price, "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": "unknown",
        "extra": {"kind": "MCCB", "rated_current_a": 30, "poles": to_int(poles.group(1)) if poles else 2,
                  "frame_af": to_int(re.search(r"(\d+)AF", frame.group(1)).group(1)) if frame else 30,
                  "breaking_capacity_ka": 2.5},
        "notes": "표기: AC460V 2.5kA / AC220V 5kA. 전류 정격 (3),5,10,15,20,30A 공통 모델(가격은 대표 옵션 기준). VAT 표기 없음.",
        "confidence": 0.78,
        "null_reason": {"offers.vat_included": "not_published: 페이지에 VAT 표기 없음",
                        "attributes.voltage_v": "not_published: 정격전압이 460V/220V 이중 표기"},
    })
    return [rec]


def collect_punglim(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("punglim_abs32c", URLS["punglim_abs32c"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html)
    m = re.search(r"판매가\s+([\d,]+)원", txt)
    if not m:
        return []
    stock = "out_of_stock" if "품절" in txt else "unknown"
    rec = base_record("circuit-breaker", "punglim", "풍림몰", URLS["punglim_abs32c"], at, sha)
    rec.update({
        "raw_title": title, "brand": "LS일렉트릭", "mpn": "ABS32C",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": stock,
        "extra": {"kind": "MCCB", "rated_current_a": 30, "poles": 3},
        "notes": "상품명 'ABS32C 30A'. 페이지에 품절 표시. 차단용량은 페이지에 표기 없음.",
        "confidence": 0.7,
        "null_reason": {"attributes.breaking_capacity_ka": "not_published: 상품 페이지에 차단용량 표기 없음",
                        "attributes.poles": "not_published: 상품명에서 극수 확인 불가"},
        "item_id_override": "kspec:kr:breaker:ls-electric-abs32c-30a",
    })
    # 극수 미상 → 그룹 키에서 poles 제거를 위해 extra에서 poles 제거
    rec["extra"].pop("poles", None)
    return [rec]


def collect_icbanq(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("icbanq_tfrcv", URLS["icbanq_tfrcv"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html).split(":")[0].strip()
    m = re.search(r"총 합계\s*([\d,]+)\s*원\s*\(vat 별도\)\s*([\d,]+)", txt)
    if not m:
        m2 = re.search(r"소비자가\s*([\d,]+)\s*원\s*\(vat 포함\)", txt)
        price = to_int(m2.group(1)) if m2 else None
        price_incl = None
    else:
        price, price_incl = to_int(m.group(1)), to_int(m.group(2))
    if price is None:
        return []
    moq = to_int(re.search(r"최소구매수량\s*([\d,]+)개", txt).group(1)) if re.search(r"최소구매수량\s*([\d,]+)개", txt) else 1
    rec = base_record("cable", "icbanq", "ICBANQ", URLS["icbanq_tfrcv"], at, sha)
    rec.update({
        "raw_title": "TFR-CV 전력선 케이블 2.5SQ×4C 1M",
        "brand": None, "mpn": "TFR-CV 2.5SQ*4C",
        "price_krw": price, "vat_included": False, "price_type": "retail_listed", "unit": "M",
        "moq": moq, "stock_status": "unknown",
        "extra": {"cable_type": "TFR-CV", "conductor_area_sqmm": 2.5, "cores": 4, "length_m": 1},
        "notes": f"VAT 별도 {price:,}원 / VAT 포함 {price_incl:,}원 표기. 상품코드 P014859808.",
        "confidence": 0.85,
    })
    return [rec]


def collect_hanjinele(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("hanjinele_cv", URLS["hanjinele_cv"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html)
    m = re.search(r"판매가\s+([\d,]+)원", txt)
    if not m:
        return []
    rec = base_record("cable", "hanjinele", "한진엘이", URLS["hanjinele_cv"], at, sha)
    rec.update({
        "raw_title": "TFR-CV 2.5SQ×4C 1M 절단 전선",
        "brand": None, "mpn": "CV 2.5SQ×4C",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "M",
        "moq": 1, "stock_status": "unknown", "shipping_fee_krw": 3000,
        "extra": {"cable_type": "TFR-CV", "conductor_area_sqmm": 2.5, "cores": 4, "length_m": 1},
        "notes": f"소비자가 4,200원 / 판매가 3,710원. 1M 단위 절단 판매(입력 수량만큼 발송). VAT 표기 없음. ({title[:60]})",
        "confidence": 0.8,
    })
    return [rec]


def collect_koaf(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("koaf_p2", URLS["koaf_p2"])
    if not res:
        return []
    html, at, sha = res
    soup = soup_of(html)
    out: list[dict[str, Any]] = []
    # 상품 링크: /product/.../id/category/... 형식
    links: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        t = norm_ws(a.get_text(" ", strip=True))
        if "2.5SQ" in t and "/product/" in a["href"]:
            links[a["href"]] = t
    for a_text, href in links.items():
        pass  # placeholder (아래에서 텍스트 기반으로 파싱)
    txt = norm_ws(clean_text(html))
    items = re.findall(r"상품명\s*:\s*(TFR-CV 2\.5SQ X (\d)C 1M단위)\s*(?:상품요약정보\s*:\s*[^\n]+)?\s*판매가\s*:\s*([\d,]+)원", clean_text(html))
    # clean_text 는 줄바꿈 유지 → norm_ws 버전으로 다시
    items2 = re.findall(r"상품명\s*:\s*(TFR-CV 2\.5SQ X (\d)C 1M단위).*?판매가\s*:\s*([\d,]+)원", txt)
    for name, cores_s, price_s in items2:
        cores = int(cores_s)
        url = URLS["koaf_p2"]
        for href in links:
            if f"{cores}C" in href or f"{cores}c" in href.lower():
                url = urljoin("https://www.koaf147.com", href)
                break
        rec = base_record("cable", "koaf147", "코아프", url, at, sha)
        rec.update({
            "raw_title": name,
            "brand": None, "mpn": f"TFR-CV 2.5SQ X {cores}C",
            "price_krw": to_int(price_s), "vat_included": None, "price_type": "retail_listed", "unit": "M",
            "moq": 1, "stock_status": "unknown",
            "extra": {"cable_type": "TFR-CV", "conductor_area_sqmm": 2.5, "cores": cores, "length_m": 1},
            "notes": "카테고리 목록 페이지(page=2)의 1M 단가. VAT 표기 없음.",
            "confidence": 0.78,
        })
        out.append(rec)
    return out


def collect_sejin(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("sejin_fcv", URLS["sejin_fcv"])
    if not res:
        return []
    html, at, sha = res
    title = og_title(html)
    out: list[dict[str, Any]] = []
    for m in re.finditer(r'"1M당 판매가격/(\d)C"\s*,\s*"price"\s*:\s*(\d+)', html):
        cores, price = int(m.group(1)), int(m.group(2))
        rec = base_record("cable", "sejincable", "세진케이블", URLS["sejin_fcv"], at, sha)
        rec.update({
            "raw_title": f"LS전선 F-CV 2.5SQ×{cores}C 1M (트레이용 전력케이블)",
            "brand": "LS전선", "mpn": f"F-CV 2.5SQ×{cores}C",
            "price_krw": price, "vat_included": None, "price_type": "retail_listed", "unit": "M",
            "moq": 10, "stock_status": "unknown",
            "extra": {"cable_type": "F-CV", "conductor_area_sqmm": 2.5, "cores": cores, "length_m": 1,
                      "voltage_rating_kv": "0.6/1"},
            "notes": f"1M 단가, 최소 10M 이상 주문. 제조사 LS전선. ({title[:70]}) VAT 표기 없음. 배송비 착불.",
            "confidence": 0.82,
        })
        out.append(rec)
    return out


def collect_savetax(f: Fetcher) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, url in [("savetax_yk", URLS["savetax_yk"]), ("savetax_sj", URLS["savetax_sj"]), ("savetax_hk", URLS["savetax_hk"])]:
        res = f.get(key, url)
        if not res:
            continue
        html, at, sha = res
        soup = soup_of(html)
        txt = norm_ws(clean_text(html))
        st = soup.title.string.strip() if soup.title and soup.title.string else ""
        h1_title = st.split("|")[0].strip()
        # 제목: "분전반, 용광전기, YK-DIST-S, 20회로"
        parts = [p.strip() for p in h1_title.split(",")]
        manufacturer = normalize_brand(parts[1]) if len(parts) > 1 else None
        model = parts[2] if len(parts) > 2 else None
        m = re.search(r"계약 단가\s*([\d,]+)원\s*/\s*(\S+)", txt)
        if not (m and model and manufacturer):
            continue
        unit = m.group(2)
        price = to_int(m.group(1))
        method = re.search(r"계약 방식\s*(다수공급자계약|제3자단가계약|일반\s*계약|협상에 의한 계약)", txt)
        method_s = method.group(1) if method else ""
        price_type = "g2b_mas_contract" if "다수공급자" in method_s else ("g2b_3rd_party" if "제3자" in method_s else "g2b_contract_unit")
        contract_no = re.search(r"계약품목관리번호\s*(R\w+)", txt)
        item_no = re.search(r"물품식별번호\s*(\d+)", txt)
        contract_no2 = re.search(r"계약번호\s*(R\w+)", txt)
        cstart = re.search(r"계약 기간\s*(\d{4}\.\d{1,2}\.\d{1,2})\s*~\s*(\d{4}\.\d{1,2}\.\d{1,2})", txt)
        # 규격 항목 테이블
        spec: dict[str, str] = {}
        for tr in soup.find_all("tr"):
            tds = [norm_ws(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
            if len(tds) == 2:
                spec[tds[0]] = tds[1]
        dims = {}
        for label, k in (("외함크기(폭)", "w"), ("외함크기(높이)", "h"), ("외함크기(깊이)", "d")):
            if label in spec:
                dims[k] = to_int(spec[label])
        circuits = None
        mc = re.search(r"(\d+)회로", h1_title)
        if mc:
            circuits = int(mc.group(1))
        mounting = "노출형" if "노출형" in h1_title else ("매입형" if "매입형" in h1_title else None)
        extra: dict[str, Any] = {
            "circuits": circuits,
            "phase": spec.get("상선"),
            "main_breaker": spec.get("주차단기"),
            "branch_breaker": spec.get("분기차단기"),
            "mounting": mounting,
            "enclosure_mm": dims or None,
            "contract_method": method_s,
            "contract_period": f"{cstart.group(1)} ~ {cstart.group(2)}" if cstart else None,
            "contract_date": (re.search(r"계약일\s*(\d{4}\.\d{1,2}\.\d{1,2})", txt).group(1) if re.search(r"계약일\s*(\d{4}\.\d{1,2}\.\d{1,2})", txt) else None),
            "product_type": "분전반",
        }
        rec = base_record("distribution-panel", f"savetax_{model.lower()}", "나랏돈 50조 찾기(나라장터 재게시)",
                          url, at, sha, trust_grade="B", source_kind="public_record")
        rec.update({
            "raw_title": f"{manufacturer} 분전반 {model} 20회로" + (f" {mounting}" if mounting else ""),
            "brand": manufacturer, "mpn": model,
            "price_krw": price, "vat_included": None, "price_type": price_type, "unit": unit,
            "moq": None, "stock_status": "unknown",
            "identifiers": {
                "g2b_item_id": item_no.group(1) if item_no else None,
                "g2b_contract_item_no": contract_no.group(1) if contract_no else None,
                "g2b_contract_no": contract_no2.group(1) if contract_no2 else None,
            },
            "extra": extra,
            "notes": f"나라장터 납품요구 기록 기반 재게시 페이지에서 추출 · 계약방식 {method_s} · 계약단가(/{unit}) · 원출처 대조 미확인.",
            "confidence": 0.88,
            "null_reason": {
                "offers.vat_included": "not_published: 나라장터 계약단가는 부가세 별도 표기(원문 페이지에 VAT 문구 없음)",
                "offers.moq": "not_applicable: 계약단가는 납품요구 단위(면) 기준",
            },
            "item_id_override": None,
        })
        out.append(rec)
    return out


def collect_hsbox(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("hsbox_es203020", URLS["hsbox_es203020"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html)
    m = re.search(r"판매가\s+([\d,]+)\s*원", txt)
    if not m:
        return []
    dims = re.search(r"(\d+)\(W\)\s*\*\s*(\d+)\(H\)\s*\*\s*(\d+)\(D\)", title)
    extra: dict[str, Any] = {"product_type": "분전함(함체, 차단기 미포함)"}
    if dims:
        extra["enclosure_mm"] = {"w": int(dims.group(1)), "h": int(dims.group(2)), "d": int(dims.group(3))}
    rec = base_record("distribution-panel", "hsbox", "HSBOX(화신)", URLS["hsbox_es203020"], at, sha)
    rec.update({
        "raw_title": "HSBOX 경제형 분전함 ES203020 (200×300×200mm)",
        "brand": "HSBOX", "mpn": "ES203020",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": "unknown", "shipping_fee_krw": 5000,
        "extra": extra,
        "notes": "제조사 (주)화신. 분전함 함체 단품(차단기 미포함). 배송비 5,000원(100,000원 이상 무료).",
        "confidence": 0.8,
        "null_reason": {
            "attributes.circuits": "not_applicable: 분전함 함체 단품으로 회로수 미정",
            "attributes.phase": "not_applicable: 분전함 함체 단품",
            "attributes.main_breaker": "not_applicable: 분전함 함체 단품",
            "attributes.mounting": "not_published: 페이지에 설치 형태 표기 없음",
            "offers.vat_included": "not_published: 페이지에 VAT 표기 없음",
        },
    })
    return [rec]


def collect_ssytms(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("ssytms_smps_list", URLS["ssytms_smps_list"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    soup = soup_of(html)
    # 상품별 링크(가능하면)
    prod_links: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        t = norm_ws(a.get_text(" ", strip=True))
        m = re.match(r"(PSR\d+-\d+)", t)
        if m and ("/product/" in a["href"]):
            prod_links[m.group(1)] = urljoin("https://www.ssytms.com", a["href"])
    want = {"PSR120-24", "PSR060-24", "PSR240-24", "PSR060-12", "PSR020-24"}
    out: list[dict[str, Any]] = []
    for m in re.finditer(r"상품명\s*:\s*(PSR\d+-\d+)\s+([\d.]+V\s+[\d.]+A\s+[\d.]+W)[^:]*?판매가\s*:\s*([\d,]+)원", txt):
        mpn, spec, price = m.group(1), m.group(2), to_int(m.group(3))
        if mpn not in want:
            continue
        url = prod_links.get(mpn, URLS["ssytms_smps_list"])
        rec = base_record("smps", "ssytms", "쌍용TMS", url, at, sha)
        rec.update({
            "raw_title": f"삼원액트 IOLink SMPS {mpn} {spec}",
            "brand": "삼원액트", "mpn": mpn,
            "price_krw": price, "vat_included": None, "price_type": "retail_listed", "unit": "EA",
            "moq": 1, "stock_status": "unknown",
            "extra": {},
            "notes": "카테고리 목록 페이지 판매가. VAT 표기 없음.",
            "confidence": 0.8,
        })
        out.append(rec)
    return out


def collect_rcpower(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("rcpower_psu", URLS["rcpower_psu"], encoding="euc-kr")
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    m = re.search(r"판매가격\s*:\s*([\d,]+)\s*원", txt)
    if not m:
        return []
    stock_m = re.search(r"재고수량\s*:\s*\(\s*창고 재고\s*(\S+?)개", txt)
    rec = base_record("smps", "rcpower", "알씨파워", URLS["rcpower_psu"], at, sha)
    rec.update({
        "raw_title": "알씨파워 120W 24V 5A 정전압 파워서플라이 (XT60)",
        "brand": "알씨파워", "mpn": "PSU-120W-24V-5A-XT60",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": "in_stock" if (stock_m and stock_m.group(1) == "∞") else "unknown",
        "extra": {"output_voltage_v": 24, "output_current_a": 5, "output_power_w": 120},
        "notes": "상품코드 1721. DC 24V 5A 120W, 출력단자 XT60, 입력 AC 220V. VAT 표기 없음.",
        "confidence": 0.78,
    })
    return [rec]


def collect_mpsmall(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("mpsmall_48v", URLS["mpsmall_48v"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    m = re.search(r"판매가\s*([\d,]+)\s*원", txt)
    if not m:
        return []
    rec = base_record("smps", "mpsmall", "MPS#Mall", URLS["mpsmall_48v"], at, sha)
    rec.update({
        "raw_title": "DC 48V 2A 전원 어댑터 (적외선 카메라용)",
        "brand": "MPS", "mpn": "DC-48V-2A",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": "unknown", "shipping_fee_krw": 3500,
        "extra": {"output_voltage_v": 48, "output_current_a": 2},
        "notes": "상품등록 2020-11-17 · 단가/정보수정일 2020-11-18(오래된 등록). VAT 표기 없음. 배송비 3,500원.",
        "confidence": 0.65,
        "null_reason": {
            "attributes.output_power_w": "not_published: 페이지에 출력전력(W) 미표기",
            "offers.vat_included": "not_published: 페이지에 VAT 표기 없음",
        },
    })
    return [rec]


def collect_elecsolution(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("elecsolution_jotb", URLS["elecsolution_jotb"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    title = og_title(html)
    m = re.search(r"판매가\s*([\d,]+)원", txt)
    if not m:
        return []
    rec = base_record("terminal-block", "elecsolution", "일렉솔루션", URLS["elecsolution_jotb"], at, sha)
    rec.update({
        "raw_title": "전오전기 터미널 블록 JOTB-20-20 20A 20P",
        "brand": "전오전기", "mpn": "JOTB-20-20",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": "unknown", "shipping_fee_krw": 3000,
        "extra": {"rated_current_a": 20, "positions_p": 20},
        "notes": f"제조사 전오전기. ({title[:70]}). 배송비 3,000원(60,000원 이상 무료). VAT 표기 없음.",
        "confidence": 0.8,
    })
    return [rec]


def collect_intelrior(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("intelrior_block", URLS["intelrior_block"])
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    i = txt.find("기본 정보")
    seg = txt[i:i + 600] if i >= 0 else txt
    m = re.search(r"판매가\s*([\d,]+)원", seg)
    if not m:
        return []
    moq = to_int(re.search(r"최소주문수량\s*(\d+)개", txt).group(1)) if re.search(r"최소주문수량\s*(\d+)개", txt) else 10
    rec = base_record("terminal-block", "intelrior", "인텔리어", URLS["intelrior_block"], at, sha)
    rec.update({
        "raw_title": "동아뉴텍 고정식 단자대 터미널 블럭 20A 20P",
        "brand": "동아뉴텍", "mpn": "20A-20P",
        "price_krw": to_int(m.group(1)), "vat_included": None, "price_type": "retail_listed", "unit": "EA",
        "moq": moq, "stock_status": "unknown", "shipping_fee_krw": 3000,
        "extra": {"rated_current_a": 20, "positions_p": 20, "material": "Polycarbonate/Brass"},
        "notes": "상품코드 P0000GNX. 소비자가 4,600원 표기. 내전압 AC2500V, 절연저항 100MΩ. 최소주문 10개. VAT 표기 없음.",
        "confidence": 0.78,
    })
    return [rec]


def collect_imarket_jotb(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("imarket_jotb", URLS["imarket_jotb"], referer="https://www.imarket.co.kr/")
    if not res:
        return []
    html, at, sha = res
    txt = norm_ws(clean_text(html))
    m = re.search(r"622029\s+JOTB-20-20\s+20A\s+20P\s+1EA\s+\d+월 \d+일\s*출고예정\s+([\d,]+)원", txt)
    if not m:
        return []
    rec = base_record("terminal-block", "imarket", "아이마켓", URLS["imarket_jotb"], at, sha)
    rec.update({
        "raw_title": "전오전기 터미널 블록 JOTB-20-20 20A 20P",
        "brand": "전오전기", "mpn": "JOTB-20-20",
        "price_krw": to_int(m.group(1)), "vat_included": False, "price_type": "retail_listed", "unit": "EA",
        "moq": 1, "stock_status": "in_stock",
        "extra": {"rated_current_a": 20, "positions_p": 20, "material": "폴리카보네이트"},
        "notes": "VAT 별도 표기(7,000원) · 상품코드 622029 · 12월 28일 출고예정 · 타입 JOTB.",
        "confidence": 0.85,
    })
    return [rec]


def collect_bye21(f: Fetcher) -> list[dict[str, Any]]:
    res = f.get("bye21_block", URLS["bye21_block"], encoding="euc-kr")
    if not res:
        return []
    html, at, sha = res
    soup = soup_of(html)
    out: list[dict[str, Any]] = []
    current_rated = None
    for tr in soup.find_all("tr"):
        cells = [norm_ws(c.get_text(" ", strip=True)) for c in tr.find_all(["td", "th"])]
        if not cells:
            continue
        # 20A 행: [20A, 20P, 20A 20P, ..., M4, 4,190]  |  뒤 행: [15P, 20A 15P, ..., M4, 3,260]
        rated = None
        pos = None
        price = None
        if len(cells) >= 10 and re.match(r"^\d+A$", cells[0]):
            rated = cells[0]
            pos = cells[1]
            price = cells[-1]
        elif len(cells) >= 9 and re.match(r"^\d+P$", cells[0]) and "A" in cells[1]:
            pos = cells[0]
            price = cells[-1]
            m = re.match(r"(\d+)A", cells[1])
            rated = f"{m.group(1)}A" if m else current_rated
        if rated and rated.startswith("20A") and pos in ("10P", "15P", "20P") and price and re.match(r"^[\d,]+$", price):
            bolt = next((c for c in cells if re.match(r"^M\d$", c)), None)
            n = int(re.match(r"(\d+)", pos).group(1))
            rec = base_record("terminal-block", "bye21", "보영전기", URLS["bye21_block"], at, sha)
            rec.update({
                "raw_title": f"보영전기 고정식 단자대 20A {n}P",
                "brand": "보영전기", "mpn": f"20A-{n}P",
                "price_krw": to_int(price), "vat_included": False, "price_type": "retail_listed", "unit": "EA",
                "moq": 1, "stock_status": "unknown",
                "extra": {"rated_current_a": 20, "positions_p": n, "bolt_size": bolt or "M4"},
                "notes": "규격별 단가표(원/EA, VAT 별도) — 고정식 단자대(터미널블록). 단자 볼트 M4.",
                "confidence": 0.82,
            })
            out.append(rec)
    return out


# ---------------------------------------------------------------------------
# 공공 지원사업 공고 (기업마당 / K-Startup)
# ---------------------------------------------------------------------------

SECTION_LABELS = [
    "사업수행기관", "신청기간", "사업개요", "지원대상", "지원내용", "사업신청 방법",
    "사업신청 사이트", "문의처", "소관부처", "접수기간", "주관기관명", "대상",
    "창업업력", "연락처", "신청기간", "신청방법", "신청대상", "사업명",
]


def _line_after(lines: list[str], label: str) -> str | None:
    for i, line in enumerate(lines):
        s = line.strip()
        if s == label or s.startswith(label):
            rest = s[len(label):].strip()
            if rest:
                return rest
            if i + 1 < len(lines):
                return lines[i + 1].strip()
    return None


def _line_block(lines: list[str], label: str, stop_labels: list[str], max_len: int = 400, start: int = 0) -> str | None:
    """줄 목록에서 `label` 줄 다음부터 `stop_labels` 전까지의 문단을 합쳐 반환."""
    for i in range(start, len(lines)):
        s = lines[i].strip()
        if not (s == label or s.startswith(label)):
            continue
        rest = s[len(label):].strip()
        if rest in ("및 대상",):
            continue  # K-Startup 의 '신청방법 및 대상' 헤더는 본문 라벨이 아님
        out: list[str] = []
        if rest:
            out.append(rest)
        for j in range(i + 1, len(lines)):
            n = lines[j].strip()
            if n in stop_labels or any(n.startswith(st) for st in stop_labels):
                break
            out.append(n)
            if sum(len(x) for x in out) >= max_len:
                break
        text = re.sub(r"\s+", " ", " ".join(out)).replace("\xa0", " ").strip()
        return text[:max_len] or None
    return None


def _dday(today: date, start: str | None, end: str | None) -> tuple[str | None, str]:
    def parse(s: str | None) -> date | None:
        if not s:
            return None
        m = re.search(r"(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})", s)
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None

    ds, de = parse(start), parse(end)
    if de is None:
        return None, "unknown"
    if ds and today < ds:
        return f"D-{(de - today).days}", "upcoming"
    if de < today:
        return f"D+{(today - de).days}", "closed"
    return f"D-{(de - today).days}", "open"


def collect_gov_support(f: Fetcher) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    today = now_kst().date()
    # ---------------- 기업마당 ----------------
    res = f.get("bizinfo_list", URLS["bizinfo_list"])
    biz_rows: dict[str, dict[str, Any]] = {}
    if res:
        html, at_list, sha_list = res
        soup = soup_of(html)
        for tr in soup.select("table tbody tr"):
            tds = [norm_ws(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
            a = tr.find("a", href=True)
            if not a or len(tds) < 7:
                continue
            m = re.search(r"pblancId=([A-Z0-9_]+)", a["href"])
            if not m:
                continue
            biz_rows[m.group(1)] = {
                "category": tds[1], "title": tds[2], "period": tds[3],
                "ministry": tds[4], "agency": tds[5], "posted": tds[6], "views": tds[7] if len(tds) > 7 else None,
            }
        for pid in BIZ_CHOSEN:
            row = biz_rows.get(pid)
            if not row:
                continue
            dres = f.get(f"biz_{pid}", BIZ_DETAIL.format(pid=pid), referer="https://www.bizinfo.go.kr/")
            detail = dres[0] if dres else ""
            d_at = dres[1] if dres else at_list
            d_sha = dres[2] if dres else sha_list
            lines = [l.strip() for l in clean_text(detail).split("\n") if l.strip()] if detail else []
            txt1 = norm_ws(clean_text(detail)) if detail else ""
            period = row["period"]
            m = re.search(r"(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})", period)
            start, end = (m.group(1), m.group(2)) if m else (None, None)
            if detail:
                per_block = _line_block(lines, "신청기간", ["사업개요", "사업신청 방법", "지원대상", "지원내용"], 80)
                pm = re.search(r"(\d{4})[.\-](\d{1,2})[.\-](\d{1,2}).*?(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})", per_block or "")
                if pm:
                    start = f"{pm.group(1)}-{int(pm.group(2)):02d}-{int(pm.group(3)):02d}"
                    end = f"{pm.group(4)}-{int(pm.group(5)):02d}-{int(pm.group(6)):02d}"
                ministry_lines = _line_after(lines, "소관부처·지자체")
                if ministry_lines:
                    row = dict(row, ministry=ministry_lines)
                agency_line = _line_after(lines, "사업수행기관")
                if agency_line:
                    row = dict(row, agency=agency_line)
            dday_s, status = _dday(today, start, end)
            stop_all = ["사업신청 방법", "사업신청 사이트", "문의처", "첨부파일", "본문출력파일", "해시태그 목록", "# 해시태그 목록"]
            support = _line_block(lines, "사업개요", stop_all, 420) if detail else None
            method = _line_block(lines, "사업신청 방법", ["사업신청 사이트", "문의처", "첨부파일", "본문출력파일"], 120) if detail else None
            contact = _line_block(lines, "문의처", ["※", "첨부파일", "본문출력파일", "본문출력"], 160) if detail else None
            target = None
            if detail and support:
                for l in lines:
                    if l.startswith("☞") and len(l) > 6:
                        target = re.sub(r"^☞\s*", "", l).replace("\xa0", " ").strip()[:200]
                        break
            rec = base_record("gov-support", "bizinfo", "기업마당", BIZ_DETAIL.format(pid=pid), d_at, d_sha,
                              trust_grade="A", source_kind="official_notice")
            rec.update({
                "raw_title": row["title"],
                "brand": None, "mpn": None,
                "notice_id": pid,
                "identifiers": {"notice_id": pid, "source": "bizinfo"},
                "source_org_key": "bizinfo",
                "supplier_name": f"기업마당 / {row['ministry']}",
                "price_krw": None,
                "extra": {
                    "notice_id": pid,
                    "field": row["category"],
                    "ministry": row["ministry"],
                    "implementing_agency": row["agency"],
                    "application_start": start,
                    "application_end": end,
                    "application_period": period.replace(" ~ ", " ~ "),
                    "posted_date": row["posted"],
                    "status": status,
                    "d_day": dday_s,
                    "application_method": method,
                    "contact": contact,
                    "target": target,
                    "support_summary": support,
                    "list_url": URLS["bizinfo_list"],
                },
                "extra_sources": [{
                    "field": "attributes",
                    "source_name": "기업마당 공고 상세",
                    "url": BIZ_DETAIL.format(pid=pid),
                    "retrieved_at": d_at,
                    "trust_grade": "A",
                    "snapshot_sha256": d_sha,
                }],
                "notes": f"기업마당 지원사업 공고({row['category']} · {row['ministry']} · {row['agency']}). 게시일 {row['posted']}.",
                "confidence": 0.98,
            })
            out.append(rec)

    # ---------------- K-Startup ----------------
    res = f.get("kstartup_list", URLS["kstartup_list"])
    ks_rows: dict[str, dict[str, Any]] = {}
    if res:
        html, at_list, sha_list = res
        soup = soup_of(html)
        for btn in soup.find_all(attrs={"onclick": re.compile(r"go_view_blank\((\d+)\)")}):
            sn = re.search(r"go_view_blank\((\d+)\)", btn.get("onclick", "")).group(1)
            li = btn.find_parent("li")
            if li is None:
                continue
            t = norm_ws(li.get_text(" | ", strip=True))
            # 예: 공공 | 사업화 | D-20 | 제목 | 새로운게시글 | 부제 | 주관기관 | 등록일자 .. | 시작일자 .. | 마감일자 .. | 조회 ..
            parts = [p.strip() for p in t.split("|")]
            if len(parts) < 4:
                continue
            sector, field, dday_raw = parts[0], parts[1], parts[2]
            title = parts[3]
            posted = re.search(r"등록일자\s*([\d-]+)", t)
            start = re.search(r"시작일자\s*([\d-]+)", t)
            end = re.search(r"마감일자\s*([\d-]+)", t)
            views = re.search(r"조회\s*([\d,]+)", t)
            # 주관기관: 마감일자 앞의 마지막 비어있지 않은 토큰
            org = None
            for i, p in enumerate(parts):
                if p.startswith("등록일자") and i > 0:
                    org = parts[i - 1]
            ks_rows[sn] = {"sector": sector, "field": field, "title": title, "posted": posted.group(1) if posted else None,
                           "start": start.group(1) if start else None, "end": end.group(1) if end else None,
                           "org": org, "views": views.group(1) if views else None}
        for sn in KS_CHOSEN:
            row = ks_rows.get(sn)
            if not row:
                continue
            dres = f.get(f"ks_{sn}", KS_DETAIL.format(sn=sn))
            detail = dres[0] if dres else ""
            d_at = dres[1] if dres else at_list
            d_sha = dres[2] if dres else sha_list
            txt1 = norm_ws(clean_text(detail)) if detail else ""
            lines = [l.strip() for l in clean_text(detail).split("\n") if l.strip()] if detail else []
            accept = re.search(r"접수기간\s*(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})", txt1)
            start, end = (accept.group(1), accept.group(2)) if accept else (row["start"], row["end"])
            dday_s, status = _dday(today, start, end)
            host = _line_after(lines, "주관기관명") if detail else None
            contact = _line_after(lines, "연락처") if detail else None
            idx_m = next((i for i, l in enumerate(lines) if l == "신청방법 및 대상"), 0)
            method = _line_block(lines, "신청방법", ["신청대상", "제외대상", "제출서류", "지원내용", "문의처", "첨부파일"], 140, start=idx_m) if detail else None
            target = _line_block(lines, "신청대상", ["제외대상", "제출서류", "신청 시", "선정절차", "지원내용", "문의처"], 250, start=idx_m) if detail else None
            support = _line_block(lines, "지원내용", ["문의처", "첨부파일", "선정절차"], 160, start=idx_m) if detail else None
            notice_no = None
            for l in lines:
                mm = re.match(r"^공고\s*(제\s*\d{4}-\d+호)", l)
                if mm:
                    notice_no = mm.group(1).replace(" ", "")
                    break
            rec = base_record("gov-support", "kstartup", "K-Startup", KS_DETAIL.format(sn=sn), d_at, d_sha,
                              trust_grade="A", source_kind="official_notice")
            rec.update({
                "raw_title": row["title"],
                "brand": None, "mpn": None,
                "notice_id": sn,
                "identifiers": {"notice_id": sn, "source": "kstartup"},
                "source_org_key": "kstartup",
                "supplier_name": f"K-Startup / {row['org'] or ''}".strip(" /"),
                "price_krw": None,
                "extra": {
                    "notice_id": sn,
                    "field": row["field"],
                    "sector": row["sector"],
                    "ministry": None,
                    "implementing_agency": host or row["org"],
                    "application_start": start,
                    "application_end": end,
                    "application_period": f"{start} ~ {end}",
                    "posted_date": row["posted"],
                    "status": status,
                    "d_day": dday_s,
                    "application_method": method,
                    "contact": contact,
                    "target": target,
                    "support_summary": support,
                    "notice_no": notice_no,
                    "list_url": URLS["kstartup_list"],
                },
                "extra_sources": [{
                    "field": "attributes",
                    "source_name": "K-Startup 공고 상세",
                    "url": KS_DETAIL.format(sn=sn),
                    "retrieved_at": d_at,
                    "trust_grade": "A",
                    "snapshot_sha256": d_sha,
                }],
                "notes": f"K-Startup 사업공고({row['sector']} · {row['field']} · 주관 {row['org']}). 게시일 {row['posted']}.",
                "confidence": 0.98,
                "null_reason": {
                    "attributes.ministry": "not_published: K-Startup 공고 목록에 소관부처 필드가 없음",
                    "attributes.support_summary": "not_published: 공고문은 첨부 PDF/HWPX 참조(본문 요약 미제공)",
                },
            })
            out.append(rec)

    return out


# ---------------------------------------------------------------------------
# 오케스트레이션
# ---------------------------------------------------------------------------

def collect_all(offline: bool = False) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    fetcher = Fetcher(offline=offline)
    raw: list[dict[str, Any]] = []
    collectors = [
        collect_g2b,  # G2B_SERVICE_KEY 있을 때만 실호출, 없으면 skipped_missing_key 로그 후 0건
        collect_ysmro, collect_imarket, collect_speedmall, collect_2sk, collect_punglim,
        collect_icbanq, collect_hanjinele, collect_koaf, collect_sejin,
        collect_savetax, collect_hsbox,
        collect_ssytms, collect_rcpower, collect_mpsmall,
        collect_elecsolution, collect_intelrior, collect_imarket_jotb, collect_bye21,
        collect_gov_support,
    ]
    per_source: dict[str, int] = {}
    for fn in collectors:
        try:
            recs = fn(fetcher)
            per_source[fn.__name__] = len(recs)
            raw.extend(recs)
        except Exception as e:  # noqa: BLE001
            per_source[fn.__name__] = -1
            fetcher.log.append({"key": fn.__name__, "outcome": "parser_error", "error": repr(e)})
    fetcher.close()
    g2b_active = bool(g2b_service_key())
    blocked = [e for e in BLOCKED_AND_SKIPPED if not (e is G2B_SKIPPED_ENTRY and g2b_active)]
    log = {
        "generated_at": iso(),
        "mode": "offline_cache" if offline else "live_network",
        "g2b_openapi": {"enabled": g2b_active, "records": per_source.get("collect_g2b", 0)},
        "requests": fetcher.log,
        "records_per_source": per_source,
        "total_raw_records": len(raw),
        "blocked_or_skipped": blocked,
    }
    return raw, log


def main() -> None:
    ap = argparse.ArgumentParser(description="K-SpecHub collector")
    ap.add_argument("--offline", action="store_true", help="data/cache 스냅샷으로만 재구성")
    args = ap.parse_args()

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw, log = collect_all(offline=args.offline)
    (DATA_DIR / "raw_records.json").write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA_DIR / "collection_log.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    at = now_kst()
    db = build_db(raw, at=at)
    # 재현성을 위해 스냅샷 시각 사용: verified_at 은 각 레코드의 retrieved_at 기준
    (DATA_DIR / "items.json").write_text(db.model_dump_json(indent=1), encoding="utf-8")
    print(f"[K-SpecHub] raw records: {len(raw)} → items: {len(db.items)}")
    print("  per source:", {k: v for k, v in log["records_per_source"].items()})
    cats: dict[str, int] = {}
    for it in db.items:
        cats[it.identity.category] = cats.get(it.identity.category, 0) + 1
    print("  per category:", cats)
    print(f"  wrote {DATA_DIR/'items.json'}")


if __name__ == "__main__":
    main()
