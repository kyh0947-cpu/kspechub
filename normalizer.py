"""K-SpecHub 정규화 파이프라인.

raw record(수집기가 만든 평면 dict) → 3계층 Item(schema.Item).

하는 일
-------
1. 자유 텍스트(상품명·공고명)에서 규격을 파싱해 정규 단위로 변환
   (예: "2.5SQ" → conductor_area_sqmm=2.5 / "20A" → rated_current_a=20 /
        "2.5KA" → breaking_capacity_ka=2.5 / "20회로" → circuits=20)
2. 같은 품목의 여러 판매처 offer를 정규 ID 하나로 병합(엔티티 해석)
3. VAT 포함/별도 → 비교 가능한 `price_krw_vat_incl`로 환산(별도면 ×1.1)
4. price_summary(최저·중간·최고·분산) 계산
5. provenance_and_trust(출처·신뢰등급·신선도) 부여
6. null_reason(공개 안 됨 / 해당 없음 / 차단됨) 기록
"""

from __future__ import annotations

import hashlib
import re
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel

from categories import CATEGORIES, category_path_list
from schema import (
    SCHEMA_VERSION,
    Item,
    ItemDB,
    make_null_reason,
    PriceOffer,
    PriceSummary,
    ProvenanceAndTrust,
    SourceRef,
)

KST = timezone(timedelta(hours=9))

# 브랜드 로마자 슬러그(정규 ID용). 목록에 없으면 해시 대신 영문/숫자만 남긴다.
BRAND_SLUGS: dict[str, str] = {
    "진흥전기": "jinhung",
    "서울산전": "seoul-sanjeon",
    "LS일렉트릭": "ls-electric",
    "LS산전": "ls-electric",
    "LS전선": "ls-cable",
    "용광전기": "yonggwang",
    "세진이엘이시": "sejin-els",
    "한국이엔씨": "hankook-enc",
    "HSBOX": "hsbox",
    "삼원액트": "samwon-act",
    "알씨파워": "rcpower",
    "MPS": "mps",
    "전오전기": "jeon-o",
    "동아뉴텍": "donga-newtech",
    "보영전기": "boyoung",
    "카이스전자": "kis",
    "기업마당": "bizinfo",
    "K-Startup": "kstartup",
    # 2026-12-25 카테고리 확장(전자접촉기·릴레이·보호계전기·인버터·SPD)에서 추가된 브랜드
    "슈나이더일렉트릭": "schneider",
    "상도일렉트릭": "sangdo",
    "HD현대일렉트릭": "hd-hyundai",
    "미쓰비시전기": "mitsubishi",
    "우앤이": "woonyi",
    "오므론": "omron",
    "오토닉스": "autonics",
    "한영넉스": "hanyoung",
    "건흥전기": "konio",
    "한국자동제어": "kacon",
    "한승계기": "hanseung",
    "신성계전": "sinseong",
    "삼영전기": "samyoung",
    "강원전자": "kangwon",
    "존슨콘트롤": "johnson",
    "라이트컴": "lightcom",
    "피앤케이하이테크": "pnk",
    "이지넷": "eznet",
    "로더스": "loders",
    "오리엔트전자": "orient",
    "프라임디렉트": "primedirect",
    "태영전자": "taeyoung",
    "플루크": "fluke",
    "단포스": "danfoss",
    "하니웰": "honeywell",
    "레그랑": "legrand",
    "한일파워테크": "hanilpower",
    "한일트랜스": "haniltrance",
    "한일변압기": "haniltrans",
    "서준전기": "seojun",
    "씨에스": "cs",
    "에스엔": "sn",
    "금성전기": "geumseong",
    "코시": "kosi",
    "엘케이랩코리아": "lklab",
    "삼우전기": "samwoo",
    "액트온": "act",
    "액트온(삼원ACT)": "act",
    "바이드뮬러": "wiedmuller",
    "HM DIGITAL": "hmdigital",
    "BLUETEC": "bluetec",
}

CATEGORY_SHORT = {
    "circuit-breaker": "breaker",
    "cable": "cable",
    "distribution-panel": "panel",
    "smps": "smps",
    "terminal-block": "terminal",
    "magnetic-contactor": "contactor",
    "relay-timer": "relay",
    "protective-relay": "prelay",
    "inverter": "inverter",
    "spd": "spd",
    "gov-support": "notice",
}

# 신규 카테고리(릴레이·보호계전기·인버터·SPD): 공급처 상품코드(supplier_code)로 그룹을 묶어
# 같은 모델명의 다른 옵션(타임레인지·전류범위 등)이 잘못 합쳐지지 않게 한다.
# 전자접촉기는 같은 모델·정격·코일전압·보조접점 조합을 하나의 품목으로 묶는다(공급처 교차 비교).
CODE_GROUPED_CATEGORIES = ("relay-timer", "protective-relay", "inverter", "spd")

VAT_RATE = 1.1


# --------------------------------------------------------------------------
# 기본 유틸
# --------------------------------------------------------------------------

def now_kst() -> datetime:
    return datetime.now(KST)


def iso(dt: datetime | None = None) -> str:
    return (dt or now_kst()).isoformat(timespec="seconds")


def to_number(text: str | None) -> float | None:
    if text is None:
        return None
    m = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?", str(text))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:  # pragma: no cover
        return None


def _clean_num(value: float | None) -> float | int | None:
    if value is None:
        return None
    if float(value).is_integer():
        return int(value)
    return round(float(value), 4)


def slugify_ascii(text: str) -> str:
    s = text.strip().lower()
    s = s.replace("(주)", "").replace("주식회사", "").replace("㈜", "")
    s = re.sub(r"[^a-z0-9가-힣._-]+", "-", s)
    s = s.replace("가-힣", "")
    s = re.sub(r"[가-힣]+", "-", s)  # 남는 한글은 구분자로
    s = re.sub(r"-{2,}", "-", s).strip("-._")
    return s


def brand_slug(brand: str | None) -> str:
    if not brand:
        return "unknown"
    if brand in BRAND_SLUGS:
        return BRAND_SLUGS[brand]
    return slugify_ascii(brand) or "unknown"


# --------------------------------------------------------------------------
# 1) 규격 파서 (자유 텍스트 → 정규 속성)
# --------------------------------------------------------------------------

_BREAKER_KIND_KO = {"ELCB": "누전차단기", "MCCB": "배선용차단기"}


def parse_breaker_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """상품명에서 차단기 규격을 파싱한다. 명시적 extra 값이 있으면 우선."""
    extra = extra or {}
    t = title
    kind = None
    if "누전" in t or "ELB" in t.upper() or "ELCB" in t.upper():
        kind = "ELCB"
    elif "배선" in t or "MCCB" in t.upper():
        kind = "MCCB"
    kind = extra.get("kind") or kind

    def first(pattern: str) -> float | None:
        m = re.search(pattern, t, flags=re.IGNORECASE)
        return to_number(m.group(1)) if m else None

    rated = extra.get("rated_current_a") or first(r"(\d+(?:\.\d+)?)\s*A(?!F|[A-Za-z])") or first(r"(\d+(?:\.\d+)?)\s*암페어")
    breaking = extra.get("breaking_capacity_ka") or first(r"(\d+(?:\.\d+)?)\s*kA")
    poles = extra.get("poles") or first(r"(?<![A-Za-z0-9-])(\d+)\s*P(?![A-Za-z])") or first(r"(\d+)\s*극")
    frame = extra.get("frame_af") or first(r"(\d+)\s*AF(?!\w)")
    voltage = extra.get("voltage_v") or first(r"(\d+)\s*V(?!\w)")
    sensitivity = extra.get("sensitivity_ma") or first(r"(\d+)\s*mA")
    # "2P2E" 표기에서 극수 보완
    if poles is None:
        m = re.search(r"(\d+)\s*P\s*\d*\s*E", t, flags=re.IGNORECASE)
        if m:
            poles = to_number(m.group(1))
    if poles is not None and poles not in (1, 2, 3, 4):
        poles = None  # 모델명 안의 숫자(예: JEB-52P)를 극수로 잘못 읽은 경우 제거

    attrs: dict[str, Any] = {}
    if kind:
        attrs["kind"] = kind
        attrs["kind_ko"] = _BREAKER_KIND_KO.get(kind, kind)
    if rated is not None:
        attrs["rated_current_a"] = _clean_num(rated)
    if breaking is not None:
        attrs["breaking_capacity_ka"] = _clean_num(breaking)
    if poles is not None:
        attrs["poles"] = _clean_num(poles)
    if frame is not None:
        attrs["frame_af"] = _clean_num(frame)
    if voltage is not None:
        attrs["voltage_v"] = _clean_num(voltage)
    if sensitivity is not None:
        attrs["sensitivity_ma"] = _clean_num(sensitivity)
    return attrs


def parse_cable_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    extra = extra or {}
    t = title
    tu = t.upper().replace(" ", "")
    cable_type = extra.get("cable_type")
    if not cable_type:
        if "TFR-CV" in tu or "TFRCV" in tu:
            cable_type = "TFR-CV"
        elif re.search(r"(?<![A-Z])F-?CV", tu) or "F-CV" in tu:
            cable_type = "F-CV"
        elif "CV" in tu:
            cable_type = "CV"
    area = extra.get("conductor_area_sqmm")
    if area is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:SQ|㎟|MM²|MM2)", tu)
        area = to_number(m.group(1)) if m else None
    cores = extra.get("cores")
    if cores is None:
        m = re.search(r"[X*×](\d+)C", tu)
        cores = to_number(m.group(1)) if m else None
    length = extra.get("length_m")
    if length is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*M(?![A-Z])", tu)
        length = to_number(m.group(1)) if m else None
    voltage = extra.get("voltage_rating_kv") or ("0.6/1" if "0.6/1" in tu else None)

    attrs: dict[str, Any] = {}
    if cable_type:
        attrs["cable_type"] = cable_type
    if area is not None:
        attrs["conductor_area_sqmm"] = _clean_num(area)
    if cores is not None:
        attrs["cores"] = _clean_num(cores)
    if length is not None:
        attrs["length_m"] = _clean_num(length)
    if voltage:
        attrs["voltage_rating_kv"] = voltage
    return attrs


def parse_panel_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    circuits = extra.get("circuits")
    if circuits is None:
        m = re.search(r"(\d+)\s*회로", t)
        circuits = to_number(m.group(1)) if m else None
    if circuits is not None:
        attrs["circuits"] = _clean_num(circuits)
    for key in ("phase", "main_breaker", "branch_breaker", "mounting", "enclosure_mm"):
        if extra.get(key) is not None:
            attrs[key] = extra[key]
    if "노출형" in t:
        attrs.setdefault("mounting", "노출형")
    if "매입형" in t:
        attrs.setdefault("mounting", "매입형")
    return attrs


def parse_smps_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    v = extra.get("output_voltage_v")
    if v is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*V(?!\w)", t)
        v = to_number(m.group(1)) if m else None
    if v is not None:
        attrs["output_voltage_v"] = _clean_num(v)
    c = extra.get("output_current_a")
    if c is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*A(?!F|[A-Za-z])", t)
        c = to_number(m.group(1)) if m else None
    if c is not None:
        attrs["output_current_a"] = _clean_num(c)
    p = extra.get("output_power_w")
    if p is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*W(?!\w)", t)
        p = to_number(m.group(1)) if m else None
    if p is not None:
        attrs["output_power_w"] = _clean_num(p)
    if extra.get("series"):
        attrs["series"] = extra["series"]
    return attrs


def parse_terminal_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    rated = extra.get("rated_current_a")
    if rated is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*A(?!F|[A-Za-z])", t)
        rated = to_number(m.group(1)) if m else None
    if rated is not None:
        attrs["rated_current_a"] = _clean_num(rated)
    pos = extra.get("positions_p")
    if pos is None:
        m = re.search(r"(\d+)\s*P(?!\w)", t)
        pos = to_number(m.group(1)) if m else None
    if pos is not None:
        attrs["positions_p"] = _clean_num(pos)
    for key in ("bolt_size", "material"):
        if extra.get(key):
            attrs[key] = extra[key]
    return attrs


def _num(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return to_number(str(value))


def parse_contactor_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """전자접촉기(MC) 규격: 정격전류(A)·극수(P)·코일전압(V)·보조접점·모터 용량(kW)·프레임(AF)."""
    extra = extra or {}
    t = title
    rated = extra.get("rated_current_a")
    if rated is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*A(?!F|[A-Za-z])", t)
        rated = to_number(m.group(1)) if m else None
    poles = extra.get("poles")
    if poles is None:
        m = re.search(r"(?<![A-Za-z0-9-])(\d+)\s*(?:P(?![A-Za-z])|극|Pole)", t)
        poles = to_number(m.group(1)) if m else None
    if poles is not None and poles not in (1, 2, 3, 4):
        poles = None
    coil = extra.get("coil_voltage_v")
    if coil is None:
        m = re.search(r"(?:AC|DC)\s*(\d+(?:~\d+)?)\s*V", t)
        if m:
            coil = to_number(m.group(1).split("~")[0])
    aux = extra.get("auxiliary")
    if not aux:
        m = re.search(r"(\d)\s*[aA]\s*(\d)\s*[bB]", t)
        if m:
            aux = f"{m.group(1)}a{m.group(2)}b"
    power_kw = extra.get("power_kw")
    if power_kw is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*kW", t)
        power_kw = to_number(m.group(1)) if m else None
    frame = extra.get("frame_af")
    if frame is None:
        m = re.search(r"(\d+)\s*AF", t)
        frame = to_number(m.group(1)) if m else None

    attrs: dict[str, Any] = {}
    for key, val in (("rated_current_a", rated), ("poles", poles), ("coil_voltage_v", coil),
                     ("power_kw", power_kw), ("frame_af", frame)):
        if val is not None:
            attrs[key] = _clean_num(val)
    if aux:
        attrs["auxiliary_contacts"] = aux
    if extra.get("contactor_series"):
        attrs["series"] = extra["contactor_series"]
    return attrs


def parse_relay_timer_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """릴레이·타이머 규격: 종류(kind_ko)·전압(V)·접점정격전류(A)·접점배열·핀수."""
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    if extra.get("kind_ko"):
        attrs["kind_ko"] = extra["kind_ko"]
    voltage = extra.get("voltage_v")
    if voltage is None:
        m = re.search(r"(?:AC|DC)\s*(\d+)\s*V", t) or re.search(r"(\d+)\s*V(?:AC|DC)?", t)
        voltage = to_number(m.group(1)) if m else None
    if voltage is not None:
        attrs["voltage_v"] = _clean_num(voltage)
    if extra.get("voltage_range"):
        attrs["voltage_range"] = str(extra["voltage_range"])
    rated = extra.get("rated_current_a")
    if rated is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*A(?!F|[A-Za-z])", t)
        rated = to_number(m.group(1)) if m else None
    if rated is not None:
        attrs["rated_current_a"] = _clean_num(rated)
    contact = extra.get("contact_form")
    if not contact:
        m = re.search(r"\b(SPDT|DPDT|3PDT|4PDT|SPST|DPST|4PST|1-SPDT)\b", t, flags=re.IGNORECASE)
        if m:
            contact = m.group(1).upper()
        else:
            m = re.search(r"(\d)\s*[aA]\s*(\d)\s*[bB]", t)
            contact = f"{m.group(1)}a{m.group(2)}b" if m else None
    if contact:
        attrs["contact_form"] = contact
    pins = extra.get("pins")
    if pins is None:
        m = re.search(r"(\d+)\s*(?:핀|PIN|pin)", t)
        pins = to_number(m.group(1)) if m else None
    if pins is not None:
        attrs["pins"] = _clean_num(pins)
    return attrs


def parse_prelay_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """보호계전기 규격: 보호 종류·정격전류 범위(A)·조작전원(V)·출력접점."""
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    if extra.get("relay_type"):
        attrs["relay_type"] = extra["relay_type"]
    rng = extra.get("current_range")
    if not rng:
        m = re.search(r"(\d+(?:\.\d+)?)\s*[~\-]\s*(\d+(?:\.\d+)?)\s*A", t)
        if m:
            rng = f"{m.group(1)}~{m.group(2)}A"
        else:
            m = re.search(r"(\d+(?:\.\d+)?)\s*A(?!F|[A-Za-z])", t)
            rng = f"{m.group(1)}A" if m else None
    if rng:
        attrs["current_range"] = rng
    volt = extra.get("control_voltage")
    if not volt:
        m = re.search(r"(?:AC|DC)?\s*\d+(?:\.\d+)?(?:\s*[~/~\-]\s*\d+(?:\.\d+)?)?\s*V(?:\s*(?:AC|DC))?", t)
        if m:
            volt = m.group(0).strip()
    if volt:
        attrs["control_voltage"] = volt
    contact = extra.get("output_contact")
    if not contact:
        m = re.search(r"(\d)\s*[aA]\s*(\d)\s*[bB]", t)
        contact = f"{m.group(1)}a{m.group(2)}b" if m else None
    if contact:
        attrs["output_contact"] = contact
    return attrs


def parse_inverter_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """인버터·변압기 규격: 용량(W)·상수·입력전압(V)·장치 종류."""
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    if extra.get("device_type"):
        attrs["device_type"] = extra["device_type"]
    power_w = extra.get("power_w")
    if power_w is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(kW|W)(?![A-Za-z])", t)
        if m:
            power_w = to_number(m.group(1)) * (1000 if m.group(2).lower() == "kw" else 1)
    if power_w is not None:
        attrs["power_w"] = _clean_num(power_w)
    phase = extra.get("phase")
    if not phase:
        m = re.search(r"(\d)\s*상", t)
        phase = f"{m.group(1)}상" if m else None
    if phase:
        attrs["phase"] = phase
    vin = extra.get("input_voltage_v")
    if vin is None:
        m = re.search(r"입력전압\s*[:：]?\s*(?:AC|DC)?\s*(\d+(?:~\d+)?)\s*V", t) or re.search(r"(?:AC|DC)\s*(\d+)\s*V", t)
        vin = to_number(m.group(1).split("~")[0]) if m else None
    if vin is not None:
        attrs["input_voltage_v"] = _clean_num(vin)
    if extra.get("secondary_voltage_v") is not None:
        attrs["secondary_voltage_v"] = _clean_num(extra["secondary_voltage_v"])
    return attrs


def parse_spd_specs(title: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """서지보호기(SPD) 규격: 입출력 포트/인터페이스·반응속도(ns)·서지내량."""
    extra = extra or {}
    t = title
    attrs: dict[str, Any] = {}
    if extra.get("interface"):
        attrs["interface"] = extra["interface"]
    resp = extra.get("response_time_ns")
    if resp is None:
        m = re.search(r"(\d+(?:\.\d+)?)\s*ns", t, flags=re.IGNORECASE)
        resp = to_number(m.group(1)) if m else None
    if resp is not None:
        attrs["response_time_ns"] = _clean_num(resp)
    if extra.get("ports"):
        attrs["ports"] = extra["ports"]
    if extra.get("surge_note"):
        attrs["surge_note"] = extra["surge_note"]
    return attrs


# 단위 표기(비교 속성 → 단위 기호)
ATTRIBUTE_UNITS: dict[str, str] = {
    "rated_current_a": "A",
    "breaking_capacity_ka": "kA",
    "poles": "P",
    "frame_af": "AF",
    "voltage_v": "V",
    "sensitivity_ma": "mA",
    "coil_voltage_v": "V",
    "power_kw": "kW",
    "power_w": "W",
    "input_voltage_v": "V",
    "secondary_voltage_v": "V",
    "response_time_ns": "ns",
    "pins": "pin",
    "conductor_area_sqmm": "mm²",
    "cores": "C",
    "length_m": "m",
    "circuits": "회로",
    "output_voltage_v": "V",
    "output_current_a": "A",
    "output_power_w": "W",
    "positions_p": "P",
    "enclosure_mm": "mm",
}


def units_for(attributes: dict[str, Any]) -> dict[str, str]:
    return {k: ATTRIBUTE_UNITS[k] for k in attributes if k in ATTRIBUTE_UNITS and not isinstance(attributes[k], (dict, list))}


def spec_summary(category: str, attrs: dict[str, Any]) -> str:
    """사람·AI가 인용하기 좋은 한 줄 규격 요약."""
    if category == "circuit-breaker":
        parts = [attrs.get("kind_ko", ""), ]
        spec = " ".join(p for p in [
            attrs.get("kind_ko", ""),
            f'{attrs["rated_current_a"]}A' if "rated_current_a" in attrs else "",
            f'{attrs["breaking_capacity_ka"]}kA' if "breaking_capacity_ka" in attrs else "",
            f'{attrs["poles"]}P' if "poles" in attrs else "",
            f'{attrs["sensitivity_ma"]}mA' if "sensitivity_ma" in attrs else "",
            f'({attrs["frame_af"]}AF)' if "frame_af" in attrs else "",
        ] if p)
        return spec or "규격 미상"
    if category == "cable":
        spec = " ".join(p for p in [
            attrs.get("cable_type", ""),
            f'{attrs["conductor_area_sqmm"]}SQ' if "conductor_area_sqmm" in attrs else "",
            f'×{attrs["cores"]}C' if "cores" in attrs else "",
            f'1m' if attrs.get("length_m") == 1 else (f'{attrs["length_m"]}m' if "length_m" in attrs else ""),
            f'({attrs["voltage_rating_kv"]}kV)' if attrs.get("voltage_rating_kv") else "",
        ] if p)
        return spec or "규격 미상"
    if category == "distribution-panel":
        parts = []
        if "circuits" in attrs:
            parts.append(f'{attrs["circuits"]}회로')
        for key in ("phase", "main_breaker", "mounting"):
            if attrs.get(key):
                parts.append(str(attrs[key]))
        if attrs.get("enclosure_mm"):
            dims = attrs["enclosure_mm"]
            if isinstance(dims, dict):
                parts.append(f'W{dims.get("w")}×H{dims.get("h")}×D{dims.get("d")}mm')
        return " / ".join(parts) or "규격 미상"
    if category == "smps":
        spec = " ".join(p for p in [
            f'DC {attrs["output_voltage_v"]}V' if "output_voltage_v" in attrs else "",
            f'{attrs["output_current_a"]}A' if "output_current_a" in attrs else "",
            f'{attrs["output_power_w"]}W' if "output_power_w" in attrs else "",
        ] if p)
        return spec or "규격 미상"
    if category == "terminal-block":
        spec = " ".join(p for p in [
            f'{attrs["rated_current_a"]}A' if "rated_current_a" in attrs else "",
            f'{attrs["positions_p"]}P' if "positions_p" in attrs else "",
            f'({attrs["bolt_size"]})' if attrs.get("bolt_size") else "",
        ] if p)
        return spec or "규격 미상"
    if category == "magnetic-contactor":
        spec = " ".join(p for p in [
            "전자접촉기",
            f'{attrs["rated_current_a"]}A' if "rated_current_a" in attrs else "",
            f'{attrs["poles"]}P' if "poles" in attrs else "",
            f'코일 {attrs["coil_voltage_v"]}V' if "coil_voltage_v" in attrs else "",
            str(attrs.get("auxiliary_contacts") or ""),
            f'{attrs["power_kw"]}kW' if "power_kw" in attrs else "",
            f'({attrs["frame_af"]}AF)' if "frame_af" in attrs else "",
        ] if p)
        return spec
    if category == "relay-timer":
        spec = " ".join(p for p in [
            attrs.get("kind_ko", "릴레이·타이머"),
            str(attrs.get("voltage_range") or ""),
            f'{attrs["voltage_v"]}V' if "voltage_v" in attrs and not attrs.get("voltage_range") else "",
            f'{attrs["rated_current_a"]}A' if "rated_current_a" in attrs else "",
            str(attrs.get("contact_form") or ""),
            f'{attrs["pins"]}pin' if "pins" in attrs else "",
        ] if p)
        return spec
    if category == "protective-relay":
        spec = " ".join(p for p in [
            attrs.get("relay_type", "보호계전기"),
            str(attrs.get("current_range") or ""),
            str(attrs.get("control_voltage") or ""),
            str(attrs.get("output_contact") or ""),
        ] if p)
        return spec
    if category == "inverter":
        pw = attrs.get("power_w")
        if isinstance(pw, (int, float)):
            power_txt = f"{pw / 1000:g}kW" if pw >= 1000 else f"{pw:g}W"
        else:
            power_txt = ""
        spec = " ".join(p for p in [
            attrs.get("device_type", "전력변환장치"),
            power_txt,
            str(attrs.get("phase") or ""),
            f'입력 {attrs["input_voltage_v"]}V' if "input_voltage_v" in attrs else "",
        ] if p)
        return spec
    if category == "spd":
        spec = " ".join(p for p in [
            "서지보호기",
            str(attrs.get("interface") or ""),
            f'반응 {attrs["response_time_ns"]}ns' if "response_time_ns" in attrs else "",
            str(attrs.get("surge_note") or ""),
        ] if p)
        return spec
    if category == "gov-support":
        parts = [attrs.get("field", ""), attrs.get("ministry", ""), attrs.get("implementing_agency", "")]
        return " / ".join(p for p in parts if p) or "공고"
    return ""


# --------------------------------------------------------------------------
# 2) 엔티티 해석(같은 품목 묶기) + 정규 ID
# --------------------------------------------------------------------------

def item_group_key(record: dict[str, Any], attrs: dict[str, Any]) -> str:
    cat = record["category"]
    if cat == "circuit-breaker":
        return "|".join([
            "breaker", str(record.get("brand") or ""), str(record.get("mpn") or "").upper(),
            str(attrs.get("rated_current_a", "")), str(attrs.get("poles", "")),
            str(attrs.get("kind", "")),
        ])
    if cat == "cable":
        return "|".join([
            "cable", str(attrs.get("cable_type", "")),
            str(attrs.get("conductor_area_sqmm", "")), str(attrs.get("cores", "")),
            str(attrs.get("length_m", 1)),
        ])
    if cat == "distribution-panel":
        return "|".join(["panel", str(record.get("brand") or ""), str(record.get("mpn") or "")])
    if cat == "smps":
        return "|".join(["smps", str(record.get("brand") or ""), str(record.get("mpn") or "").upper()])
    if cat == "terminal-block":
        mpn = str(record.get("mpn") or f'{attrs.get("rated_current_a","")}A-{attrs.get("positions_p","")}P')
        return "|".join(["terminal", str(record.get("brand") or ""), mpn.upper()])
    if cat == "gov-support":
        return "|".join(["notice", str(record.get("source_org_key") or record.get("supplier_key") or ""), str(record.get("notice_id") or record.get("mpn") or "")])
    if cat == "magnetic-contactor":
        return "|".join([
            "contactor", str(record.get("brand") or ""), str(record.get("mpn") or "").upper(),
            str(attrs.get("rated_current_a", "")), str(attrs.get("poles", "")),
            str(attrs.get("coil_voltage_v", "")), str(attrs.get("auxiliary_contacts", "")),
        ])
    if cat in CODE_GROUPED_CATEGORIES:
        # 공급처 상품코드까지 그룹 키에 넣어 같은 모델명의 다른 옵션(코일전압·타임레인지 등)이 섞이지 않게 한다.
        code = str(record.get("supplier_code") or record.get("mpn") or record.get("raw_title") or "")
        return "|".join([cat, str(record.get("brand") or ""), str(record.get("mpn") or ""), code.upper()])
    return "|".join([cat, str(record.get("brand") or ""), str(record.get("mpn") or "")])


def canonical_item_id(group_key: str, record: dict[str, Any], attrs: dict[str, Any]) -> str:
    cat = record["category"]
    short = CATEGORY_SHORT.get(cat, "item")
    if cat == "circuit-breaker":
        brand = brand_slug(record.get("brand"))
        mpn = slugify_ascii(str(record.get("mpn") or "unknown"))
        suffix = f'{mpn}-{attrs.get("rated_current_a","")}a'
        if attrs.get("poles") not in (None, ""):
            suffix += f'-{attrs.get("poles")}p'
        return f"kspec:kr:{short}:{brand}-{suffix}".lower()
    if cat == "cable":
        ctype = slugify_ascii(str(attrs.get("cable_type") or "cv"))
        area = str(attrs.get("conductor_area_sqmm", "")).replace(".", "_")
        cores = attrs.get("cores", "")
        brand = brand_slug(record.get("brand"))
        if brand == "unknown":
            return f"kspec:kr:{short}:{ctype}-{area}sq-{cores}c-1m"
        return f"kspec:kr:{short}:{brand}-{ctype}-{area}sq-{cores}c-1m"
    if cat == "distribution-panel":
        brand = brand_slug(record.get("brand"))
        mpn = slugify_ascii(str(record.get("mpn") or "panel"))
        return f"kspec:kr:{short}:{brand}-{mpn}"
    if cat == "smps":
        brand = brand_slug(record.get("brand"))
        mpn = slugify_ascii(str(record.get("mpn") or "smps"))
        return f"kspec:kr:{short}:{brand}-{mpn}"
    if cat == "terminal-block":
        brand = brand_slug(record.get("brand"))
        mpn = slugify_ascii(str(record.get("mpn") or f'{attrs.get("rated_current_a","")}a-{attrs.get("positions_p","")}p'))
        return f"kspec:kr:{short}:{brand}-{mpn}"
    if cat == "gov-support":
        org = slugify_ascii(str(record.get("source_org_key") or record.get("supplier_key") or "gov"))
        nid = slugify_ascii(str(record.get("notice_id") or record.get("mpn") or "notice"))
        return f"kspec:kr:{short}:{org}-{nid}"
    if cat == "magnetic-contactor":
        brand = brand_slug(record.get("brand"))
        mpn = slugify_ascii(str(record.get("mpn") or "mc"))
        bits = [brand, mpn]
        if attrs.get("rated_current_a") is not None:
            bits.append(f'{str(attrs["rated_current_a"]).replace(".", "_")}a')
        if attrs.get("poles") is not None:
            bits.append(f'{attrs["poles"]}p')
        if attrs.get("coil_voltage_v") is not None:
            bits.append(f'c{str(attrs["coil_voltage_v"]).replace(".", "_")}v')
        if attrs.get("auxiliary_contacts"):
            bits.append(slugify_ascii(str(attrs["auxiliary_contacts"])))
        return f"kspec:kr:{short}:" + "-".join(b for b in bits if b)
    if cat in CODE_GROUPED_CATEGORIES:
        brand = brand_slug(record.get("brand"))
        mpn = slugify_ascii(str(record.get("mpn") or "item")) or "item"
        code = slugify_ascii(str(record.get("supplier_code") or ""))
        base = f"kspec:kr:{short}:{brand}-{mpn}"
        return f"{base}-{code}" if code else base
    return f"kspec:kr:{short}:{slugify_ascii(group_key)}"


def _name_en(category: str, record: dict[str, Any], attrs: dict[str, Any]) -> str | None:
    mpn = record.get("mpn")
    brand = record.get("brand")
    if category == "circuit-breaker" and attrs.get("rated_current_a"):
        kind = "ELCB" if attrs.get("kind") == "ELCB" else ("MCCB" if attrs.get("kind") == "MCCB" else "Breaker")
        parts = [kind, f'{attrs.get("rated_current_a")}A']
        if "breaking_capacity_ka" in attrs:
            parts.append(f'{attrs["breaking_capacity_ka"]}kA')
        if "poles" in attrs:
            parts.append(f'{attrs["poles"]}P')
        if mpn:
            parts.append(f'({mpn})')
        return " ".join(parts)
    if category == "cable" and attrs.get("conductor_area_sqmm"):
        return f'{attrs.get("cable_type","CV")} {attrs.get("conductor_area_sqmm")}SQ x {attrs.get("cores","?")}C 1m'
    if category == "smps" and attrs.get("output_voltage_v"):
        return f'SMPS {attrs.get("output_voltage_v")}V {attrs.get("output_current_a","?")}A {attrs.get("output_power_w","?")}W ({mpn or brand or ""})'.strip()
    if category == "distribution-panel":
        return f'Distribution panel {attrs.get("circuits","?")}-circuit ({brand or ""} {mpn or ""})'.strip()
    if category == "terminal-block":
        return f'Terminal block {attrs.get("rated_current_a","?")}A {attrs.get("positions_p","?")}P ({brand or ""} {mpn or ""})'.strip()
    if category == "magnetic-contactor":
        bits = ["Magnetic contactor"]
        if attrs.get("rated_current_a") is not None:
            bits.append(f'{attrs["rated_current_a"]}A')
        if attrs.get("poles") is not None:
            bits.append(f'{attrs["poles"]}P')
        if attrs.get("coil_voltage_v") is not None:
            bits.append(f'coil {attrs["coil_voltage_v"]}V')
        if mpn:
            bits.append(f'({brand or ""} {mpn})'.strip())
        return " ".join(bits)
    if category == "relay-timer":
        bits = ["Relay/Timer", str(attrs.get("kind_ko") or "")]
        if attrs.get("voltage_v") is not None:
            bits.append(f'{attrs["voltage_v"]}V')
        if attrs.get("rated_current_a") is not None:
            bits.append(f'{attrs["rated_current_a"]}A')
        if mpn:
            bits.append(f'({brand or ""} {mpn})'.strip())
        return " ".join(b for b in bits if b)
    if category == "protective-relay":
        bits = ["Protective relay", str(attrs.get("relay_type") or ""), str(attrs.get("current_range") or "")]
        if mpn:
            bits.append(f'({brand or ""} {mpn})'.strip())
        return " ".join(b for b in bits if b)
    if category == "inverter":
        bits = [str(attrs.get("device_type") or "Inverter")]
        if attrs.get("power_w") is not None:
            pw = attrs["power_w"]
            bits.append(f'{pw / 1000:g}kW' if pw >= 1000 else f'{pw:g}W')
        if attrs.get("phase"):
            bits.append(str(attrs["phase"]))
        if mpn:
            bits.append(f'({brand or ""} {mpn})'.strip())
        return " ".join(b for b in bits if b)
    if category == "spd":
        bits = ["Surge protective device", str(attrs.get("interface") or "")]
        if mpn:
            bits.append(f'({brand or ""} {mpn})'.strip())
        return " ".join(b for b in bits if b)
    return None


# --------------------------------------------------------------------------
# 3) offer·요약·신선도 계산
# --------------------------------------------------------------------------

def vat_incl_price(price_krw: int, vat_included: bool | None) -> int | None:
    if vat_included is True:
        return int(price_krw)
    if vat_included is False:
        return int(round(price_krw * VAT_RATE))
    return None


def compute_price_summary(offers: list[PriceOffer]) -> PriceSummary | None:
    if not offers:
        return None
    values = [o.price_krw_vat_incl for o in offers if o.price_krw_vat_incl is not None]
    basis = "price_krw_vat_incl"
    if not values:
        values = [o.price_krw for o in offers]
        basis = "listed_price_vat_unverified"
    median = statistics.median(values)
    mn, mx = min(values), max(values)
    spread = round((mx - mn) / median * 100, 1) if median else None
    return PriceSummary(
        min_krw=int(mn),
        median_krw=int(round(median)),
        max_krw=int(mx),
        n_offers=len(offers),
        basis=basis,
        spread_pct=spread,
        comparable=len(values) >= 2,
    )


def _parse_dt(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def is_stale(verified_at: str, stale_after_days: int, at: datetime | None = None) -> bool:
    at = at or now_kst()
    return (at - _parse_dt(verified_at)) > timedelta(days=stale_after_days)


# --------------------------------------------------------------------------
# 4) 레코드 그룹 → Item
# --------------------------------------------------------------------------

def _offer_from_record(rec: dict[str, Any]) -> PriceOffer:
    vat = rec.get("vat_included")
    price = int(rec["price_krw"])
    return PriceOffer(
        supplier_id=rec.get("supplier_key") or slugify_ascii(rec.get("supplier_name", "supplier")),
        supplier_name=rec["supplier_name"],
        price_krw=price,
        vat_included=vat,
        price_krw_vat_incl=vat_incl_price(price, vat),
        price_type=rec.get("price_type", "retail_listed"),
        unit=rec.get("unit", "EA"),
        moq=rec.get("moq"),
        stock_status=rec.get("stock_status", "unknown"),
        lead_time_days=rec.get("lead_time_days"),
        shipping_fee_krw=rec.get("shipping_fee_krw"),
        source_url=rec["source_url"],
        source_kind=rec.get("source_kind", "public_crawl"),
        observed_at=rec["retrieved_at"],
        verified_at=rec.get("verified_at") or rec["retrieved_at"],
        confidence=float(rec.get("confidence", 0.8)),
        notes=rec.get("notes"),
    )


def _parse_record_specs(rec: dict[str, Any]) -> dict[str, Any]:
    cat = rec["category"]
    title = rec.get("raw_title") or rec.get("title") or ""
    extra = rec.get("extra") or {}
    if cat == "circuit-breaker":
        return parse_breaker_specs(title, extra)
    if cat == "cable":
        return parse_cable_specs(title, extra)
    if cat == "distribution-panel":
        return parse_panel_specs(title, extra)
    if cat == "smps":
        return parse_smps_specs(title, extra)
    if cat == "terminal-block":
        return parse_terminal_specs(title, extra)
    if cat == "magnetic-contactor":
        return parse_contactor_specs(title, extra)
    if cat == "relay-timer":
        return parse_relay_timer_specs(title, extra)
    if cat == "protective-relay":
        return parse_prelay_specs(title, extra)
    if cat == "inverter":
        return parse_inverter_specs(title, extra)
    if cat == "spd":
        return parse_spd_specs(title, extra)
    if cat == "gov-support":
        return dict(extra)
    return dict(extra)


def normalize_records(raw_records: list[dict[str, Any]], at: datetime | None = None) -> list[Item]:
    """평면 raw record 목록을 정규화·병합해 Item 목록으로 만든다."""
    at = at or now_kst()
    groups: dict[str, list[dict[str, Any]]] = {}
    parsed_cache: dict[int, dict[str, Any]] = {}
    for rec in raw_records:
        attrs = _parse_record_specs(rec)
        parsed_cache[id(rec)] = attrs
        key = item_group_key(rec, attrs)
        rec["_group_key"] = key
        groups.setdefault(key, []).append(rec)

    items: list[Item] = []
    used_ids: set[str] = set()
    for key, recs in groups.items():
        first = recs[0]
        cat = first["category"]
        attrs = parsed_cache[id(first)]
        meta = CATEGORIES[cat]
        item_id = first.get("item_id_override") or canonical_item_id(key, first, attrs)
        if item_id in used_ids:
            # 서로 다른 그룹(옵션·차단용량 등)이 같은 정규 ID로 계산된 경우 그룹 키 해시로 구분한다.
            suffix = hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]
            cand, n = f"{item_id}-{suffix}", 2
            while cand in used_ids:
                cand, n = f"{item_id}-{suffix}-{n}", n + 1
            item_id = cand
        used_ids.add(item_id)

        brand = first.get("brand")
        mpn = first.get("mpn")
        canonical_name = first.get("canonical_name_ko") or first.get("raw_title") or first.get("title")
        if cat == "gov-support":
            canonical_name = first.get("raw_title") or first.get("title")
        aliases: list[str] = []
        for r in recs:
            for a in [r.get("raw_title"), r.get("title")]:
                if a and a not in aliases and a != canonical_name:
                    aliases.append(a)
        if mpn and mpn not in aliases and mpn != canonical_name:
            aliases.append(mpn)

        identity = {
            "id": item_id,
            "canonical_name_ko": canonical_name,
            "name_en": first.get("name_en") or _name_en(cat, first, attrs),
            "category": cat,
            "category_path": category_path_list(cat),
            "brand": brand,
            "mpn": mpn,
            "aliases": aliases,
            "identifiers": first.get("identifiers") or {},
        }

        # 속성: 카테고리 속성 + first 레코드의 extra(공고 정보 etc.)
        final_attrs = dict(attrs)
        if cat == "gov-support":
            # gov-support는 extra 자체가 곧 속성
            final_attrs = dict(first.get("extra") or {})
        normalized_attributes = {
            "attributes": final_attrs,
            "units": units_for(final_attrs),
            "spec_summary_ko": spec_summary(cat, final_attrs) if cat != "gov-support" else _gov_summary(first),
        }

        offers = []
        seen_offers: set[tuple[Any, ...]] = set()
        for r in recs:
            if r.get("price_krw") is None:
                continue
            o = _offer_from_record(r)
            okey = (o.supplier_id, o.price_krw, o.vat_included, o.unit)
            if okey in seen_offers:
                # 같은 판매처가 같은 가격으로 상품코드만 달리 올린 중복 오퍼는 한 건으로 집계
                continue
            seen_offers.add(okey)
            offers.append(o)
        price_summary = compute_price_summary(offers)

        # provenance
        sources: list[SourceRef] = []
        for r in recs:
            sources.append(SourceRef(
                field="price" if r.get("price_krw") is not None else "attributes",
                source_name=r.get("source_name") or r.get("supplier_name") or "출처",
                url=r["source_url"],
                retrieved_at=r["retrieved_at"],
                trust_grade=r.get("trust_grade", "C"),
                snapshot_sha256=r.get("snapshot_sha256"),
            ))
        # 공고 상세 본문 출처가 따로 있으면 추가
        for extra_src in first.get("extra_sources") or []:
            sources.append(SourceRef(
                field=extra_src.get("field", "attributes"),
                source_name=extra_src["source_name"],
                url=extra_src["url"],
                retrieved_at=extra_src["retrieved_at"],
                trust_grade=extra_src.get("trust_grade", "A"),
                snapshot_sha256=extra_src.get("snapshot_sha256"),
            ))

        grade_order = {"A": 0, "B": 1, "C": 2}
        trust_grade = min((s.trust_grade for s in sources), key=lambda g: grade_order[g])
        verified_at = max(_parse_dt(s.retrieved_at) for s in sources).isoformat(timespec="seconds")
        stale_after = int(meta["stale_after_days"])

        # confidence: 공식 공고 > 공공 기록 > 교차 확인된 소매가 > 단일 소매가
        if cat == "gov-support":
            confidence = 0.98
        elif first.get("confidence") is not None:
            confidence = float(first["confidence"])
        elif trust_grade == "B":
            confidence = 0.9
        elif len(offers) >= 2:
            confidence = 0.88
        else:
            confidence = 0.8

        cross_checked = len({o.supplier_id for o in offers}) >= 2

        # null_reason ------------------------------------------------------
        null_reason: dict[str, str] = {}
        if cat == "gov-support":
            null_reason["offers"] = make_null_reason("not_applicable", "지원사업 공고에는 판매 단가가 없음")
            for field in ("support_amount", "target", "contact", "application_method"):
                if not final_attrs.get(field):
                    null_reason[f"attributes.{field}"] = make_null_reason("not_published", "공고 원문에 해당 항목 표기 없음")
            for field, val in (first.get("null_reason") or {}).items():
                null_reason[field] = val
        else:
            if offers:
                if all(o.vat_included is None for o in offers):
                    null_reason["offers.vat_included"] = make_null_reason("not_published", "판매 페이지에 VAT 포함/별도 표기 없음")
                if all(o.moq is None for o in offers):
                    null_reason["offers.moq"] = make_null_reason("not_published", "최소주문수량 표기 없음")
                if all(o.stock_status == "unknown" for o in offers):
                    null_reason["offers.stock_status"] = make_null_reason("not_published", "재고 상태 표기 없음")
                if all(o.lead_time_days is None for o in offers):
                    null_reason["offers.lead_time_days"] = make_null_reason("not_published", "납기(일) 표기 없음")
            if "certifications" not in first:
                null_reason["certifications"] = make_null_reason("not_published", "인증(KC 등) 정보 표기 없음")
            for field, val in (first.get("null_reason") or {}).items():
                null_reason[field] = val

        item = Item(
            schema_version=SCHEMA_VERSION,
            identity=identity,
            normalized_attributes=normalized_attributes,
            offers=offers,
            price_summary=price_summary,
            provenance_and_trust=ProvenanceAndTrust(
                trust_grade=trust_grade,
                confidence=round(confidence, 2),
                verified_at=verified_at,
                stale_after_days=stale_after,
                is_stale=is_stale(verified_at, stale_after, at),
                cross_checked=cross_checked,
                sources=sources,
            ),
            null_reason=null_reason,
            updated_at=iso(at),
        )
        items.append(item)

    # 정렬: 카테고리 순서 → 최저가 오름차순(공고는 마감일 순)
    cat_order = {slug: i for i, slug in enumerate(CATEGORIES.keys())}
    items.sort(key=lambda it: (cat_order.get(it.identity.category, 99), _sort_key(it)))
    return items


def _gov_summary(rec: dict[str, Any]) -> str:
    a = rec.get("extra") or {}
    parts = []
    if a.get("field"):
        parts.append(a["field"])
    if a.get("ministry"):
        parts.append(a["ministry"])
    if a.get("application_period"):
        parts.append(a["application_period"])
    return " / ".join(parts)


def _sort_key(item: Item) -> tuple:
    if item.identity.category == "gov-support":
        end = item.normalized_attributes.attributes.get("application_end") or "9999-99-99"
        return (1, end, item.identity.id)
    lowest = item.lowest_display_price()
    return (0, lowest if lowest is not None else 10**12, item.identity.id)


def build_db(raw_records: list[dict[str, Any]], at: datetime | None = None) -> ItemDB:
    at = at or now_kst()
    items = normalize_records(raw_records, at=at)
    return ItemDB(
        schema_version=SCHEMA_VERSION,
        generated_at=iso(at),
        source_note=(
            "공개 출처에서 2026-12-25 실측 수집. 가격은 각 출처 페이지 표시가이며 "
            "VAT 포함/별도·가격유형(price_type)을 함께 표기. 견적·시점에 따라 달라질 수 있음."
        ),
        items=items,
    )
