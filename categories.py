"""K-SpecHub 카테고리 레지스트리 (MVP v0.1).

각 카테고리의 질의형 제목·설명·비교표 컬럼·신선도 기준을 정의한다.
검색엔진/AI 인용을 노리는 문장(전략서 §3.5 "AI가 실제로 던지는 질의")을
제목·첫 문장에 그대로 쓴다.
"""

from __future__ import annotations

from typing import Any

CATEGORIES: dict[str, dict[str, Any]] = {
    "circuit-breaker": {
        "slug": "circuit-breaker",
        "name_ko": "차단기(누전·배선용)",
        "name_en": "Circuit breakers (ELCB / MCCB)",
        "category_path": ["전기·배전자재", "차단기"],
        "h1": "차단기 20A·30A 단가·규격 비교 — 누전차단기·배선용차단기 (2026년 12월)",
        "question": "차단기 20A·30A 2.5kA 단가는 얼마이고, 어느 제품이 가장 싼가?",
        "description": (
            "진흥전기·서울산전·LS일렉트릭 누전차단기(ELCB)와 배선용차단기(MCCB)의 "
            "정격전류(A)·차단용량(kA)·극수·프레임(AF)을 정규화해 판매가와 함께 비교한 표. "
            "가격은 모두 판매 페이지 표시가이며 VAT 포함/별도 여부를 분리 표기한다."
        ),
        "keywords": [
            "차단기 단가", "누전차단기 20A 2.5kA 가격", "배선용차단기 30A 단가",
            "circuit breaker price Korea", "ELCB 20A price", "MCCB 30A price",
        ],
        "stale_after_days": 7,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가(VAT환산)", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "cable": {
        "slug": "cable",
        "name_ko": "전선·케이블(TFR-CV / F-CV)",
        "name_en": "Electrical cables (TFR-CV / F-CV)",
        "category_path": ["전기·배전자재", "전선·케이블"],
        "h1": "TFR-CV 2.5SQ 4C 전선 1m 단가 비교 2026 — CV 케이블 규격별 가격",
        "question": "TFR-CV 2.5SQ 4C 전선 1m 단가는 2026년 12월 현재 얼마인가?",
        "description": (
            "0.6/1kV 가교폴리에틸렌 절연 트레이용 전력케이블(TFR-CV·F-CV) 2.5SQ의 "
            "심수(1C~4C)별 1m 단가를 판매처별로 비교한 표. 도체 단면적을 mm²로 정규화하고 "
            "1m 기준 단가로 맞췄다."
        ),
        "keywords": [
            "F-CV 2.5SQ 4C 1m 단가", "TFR-CV 2.5SQ 가격", "CV 전선 1M 단가",
            "전력케이블 가격", "2.5SQ cable price Korea",
        ],
        "stale_after_days": 7,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드/유형", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가(1m)", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "distribution-panel": {
        "slug": "distribution-panel",
        "name_ko": "분전반·분전함",
        "name_en": "Distribution panels",
        "category_path": ["전기·배전자재", "분전반·배전반"],
        "h1": "분전반 20회로 단가 비교 — 나라장터 계약단가 vs 민간 분전함 (2026)",
        "question": "분전반 20회로 가격은 얼마이고, 나라장터 계약단가는 어떻게 되나?",
        "description": (
            "나라장터 납품요구 기록에 공개된 분전반 20회로의 다수공급자계약(MAS)·제3자단가계약 "
            "계약단가와 민간 분전함 판매가를 함께 비교한 표. 나라장터 단가는 면(1면) 기준 계약단가이며 "
            "원출처는 나라장터 납품요구 기록이다."
        ),
        "keywords": [
            "분전반 20회로 가격", "분전반 단가", "나라장터 분전반 계약단가",
            "distribution panel price Korea", "MCCB 분전반 단가",
        ],
        "stale_after_days": 30,
        "answer_kind": "price",
        "columns": [
            ("brand", "제조사", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "smps": {
        "slug": "smps",
        "name_ko": "전원장치·SMPS",
        "name_en": "Switching mode power supplies (SMPS)",
        "category_path": ["전기·배전자재", "전원장치·SMPS"],
        "h1": "SMPS 24V 5A 120W 전원장치 단가 비교 (스위칭 파워서플라이, 2026년 12월)",
        "question": "SMPS 24V 5A 120W 파워서플라이 가격은 얼마인가?",
        "description": (
            "삼원액트 IOLink SMPS(PSR 시리즈)와 완제품 파워서플라이의 출력전압(V)·출력전류(A)·"
            "출력전력(W)을 정규화해 판매가와 함께 비교한 표."
        ),
        "keywords": [
            "SMPS 24V 5A 가격", "SMPS 48V 2A 단가", "스위칭파워서플라이 가격",
            "전원장치 단가", "power supply price Korea",
        ],
        "stale_after_days": 14,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "terminal-block": {
        "slug": "terminal-block",
        "name_ko": "단자대·터미널블록",
        "name_en": "Terminal blocks",
        "category_path": ["전기·배전자재", "단자대·배선기구"],
        "h1": "단자대 20A 20P 터미널블록 단가 비교 (고정식 단자대, 2026년 12월)",
        "question": "20A 20P 단자대(터미널블록) 가격은 얼마인가?",
        "description": (
            "전오전기 JOTB·동아뉴텍·보영전기 고정식 단자대의 정격전류(A)와 단자수(P), "
            "단자 볼트를 정규화해 판매가와 함께 비교한 표."
        ),
        "keywords": [
            "단자대 20P 가격", "터미널블록 20A 단가", "고정식 단자대 가격",
            "terminal block price Korea", "JOTB-20-20",
        ],
        "stale_after_days": 14,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "magnetic-contactor": {
        "slug": "magnetic-contactor",
        "name_ko": "전자접촉기(MC·마그네트)",
        "name_en": "Magnetic contactors (MC)",
        "category_path": ["전기·배전자재", "전자접촉기(MC)"],
        "h1": "전자접촉기(마그네트) 단가 비교 — LS일렉트릭 MC·슈나이더 LC1D (2026년 12월)",
        "question": "전자접촉기(마그네트) 18A·32A·50A 단가는 얼마이고, 어느 제품이 가장 싼가?",
        "description": (
            "LS일렉트릭 MC·GMC 시리즈와 슈나이더일렉트릭 TeSys LC1D 등 전자접촉기(MC, 마그네트 스위치)의 "
            "정격전류(A)·극수(P)·코일전압(V)·보조접점(a/b)·모터 용량(kW)을 정규화해 판매가와 함께 비교한 표. "
            "가격은 공개 판매 페이지 표시가이며 VAT 포함/별도 여부를 분리 표기한다."
        ),
        "keywords": [
            "전자접촉기 단가", "마그네트 단가", "전자접촉기 32A 가격",
            "MC-18b 가격", "LC1D18M7 가격", "magnetic contactor price Korea", "MC contactor price",
        ],
        "stale_after_days": 7,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "relay-timer": {
        "slug": "relay-timer",
        "name_ko": "릴레이·제어 타이머",
        "name_en": "Industrial relays, timers and counters",
        "category_path": ["전기·배전자재", "릴레이·타이머"],
        "h1": "릴레이·타이머 단가 비교 — 오므론 H3CR·오토닉스 AT8·8핀 릴레이 소켓 (2026년 12월)",
        "question": "산업용 릴레이(8핀·14핀)와 패널 타이머(오므론 H3Y·오토닉스 AT8) 가격은 얼마인가?",
        "description": (
            "오므론 H3Y·H3CR 타이머, 오토닉스 AT8·FS4E 타이머, 오므론 G2R·LY·MY 릴레이와 릴레이 소켓 등 "
            "산업용 제어 릴레이·타이머의 종류·코일/정격전압(V)·접점정격전류(A)·접점배열(SPDT·DPDT·4a4b)을 정규화해 "
            "판매가와 함께 비교한 표."
        ),
        "keywords": [
            "릴레이 단가", "타이머 가격", "오므론 H3Y-2 가격", "오토닉스 타이머 단가",
            "8핀 릴레이 소켓 가격", "릴레이 소켓 가격", "relay timer price Korea",
        ],
        "stale_after_days": 7,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "protective-relay": {
        "slug": "protective-relay",
        "name_ko": "보호계전기(EOCR·과부하)",
        "name_en": "Protective relays (EOCR, thermal overload)",
        "category_path": ["전기·배전자재", "보호계전기(EOCR)"],
        "h1": "보호계전기(EOCR·과전류·과부하) 단가 비교 — 슈나이더 EOCR·LS GMP (2026년 12월)",
        "question": "전자식 과전류계전기(EOCR) 0.5~60A 가격과 과부하계전기 단가는 얼마인가?",
        "description": (
            "슈나이더일렉트릭 EOCR·i3MZ 계열 전자식 과전류계전기와 LS일렉트릭 GMP·MT/GTH 열동형 과부하계전기 등 "
            "보호계전기의 보호 방식(과전류·과부하·모터보호·지락), 정격전류 범위(A), 조작전원(V), 출력접점을 정규화해 "
            "판매가와 함께 비교한 표."
        ),
        "keywords": [
            "EOCR 가격", "과전류계전기 단가", "과부하계전기 가격", "모터보호계전기 단가",
            "전자식 과전류계전기 가격", "protective relay price Korea", "EOCR price",
        ],
        "stale_after_days": 14,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "inverter": {
        "slug": "inverter",
        "name_ko": "인버터·변압기(전력변환장치)",
        "name_en": "Inverters and transformers",
        "category_path": ["전기·배전자재", "인버터·변압기"],
        "h1": "인버터·변압기 단가 비교 — LS LSLV 인버터·DC/AC 인버터·다운트랜스 (2026년 12월)",
        "question": "3상 400V 인버터(5.5kW·15kW)와 220V→110V 변압기 단가는 얼마인가?",
        "description": (
            "LS일렉트릭 LSLV/SV 인버터, 피앤케이하이테크 DC/AC 인버터, 한일 변압기·트랜스 등 전력변환장치의 "
            "용량(W/kW)·상수(단상/3상)·입력전압(V)을 정규화해 판매가와 함께 비교한 표."
        ),
        "keywords": [
            "인버터 가격", "LS 인버터 단가", "변압기 가격", "다운트랜스 단가",
            "DC/AC 인버터 가격", "3상 인버터 5.5kW 가격", "inverter price Korea", "transformer price Korea",
        ],
        "stale_after_days": 14,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "spd": {
        "slug": "spd",
        "name_ko": "서지보호기(SPD)",
        "name_en": "Surge protective devices (SPD)",
        "category_path": ["전기·배전자재", "서지보호기(SPD)"],
        "h1": "서지보호기(SPD) 단가 비교 — RJ-45·BNC·2극 단자형 서지 프로텍터 (2026년 12월)",
        "question": "RJ-45·BNC·2극 단자형 서지보호기(SPD) 가격은 얼마인가?",
        "description": (
            "강원전자 NM-SP 시리즈와 이지넷 서지보호기 등 서지보호기(SPD, 써지 프로텍터)의 "
            "입출력 포트(RJ-45·BNC·단자 블록), 반응속도(ns), 서지내량을 정규화해 판매가와 함께 비교한 표."
        ),
        "keywords": [
            "서지보호기 가격", "SPD 단가", "써지프로텍터 가격", "RJ-45 서지보호기",
            "BNC 서지보호기", "surge protector price Korea", "SPD price",
        ],
        "stale_after_days": 30,
        "answer_kind": "price",
        "columns": [
            ("brand", "브랜드", "brand"),
            ("mpn", "모델", "mpn"),
            ("spec_summary", "규격", "spec"),
            ("price", "최저가", "price"),
            ("offers", "출처 수", "count"),
        ],
    },
    "gov-support": {
        "slug": "gov-support",
        "name_ko": "공공조달·지원사업 공고",
        "name_en": "Korean government support programs (open notices)",
        "category_path": ["공공조달·지원사업", "모집 중 공고"],
        "h1": "2026년 12월 25일 기준 모집 중인 정부·지자체 창업·기술·수출 지원사업 공고",
        "question": "지금 신청할 수 있는 정부 지원사업 공고는 무엇이고 마감은 언제인가?",
        "description": (
            "기업마당(중소벤처기업부)과 K-Startup(창업진흥원)에 공개된 지원사업 공고 중 "
            "2026-12-25 기준 접수 중인 공고를 소관부처·수행기관·분야·접수기간으로 정규화해 정리한 표."
        ),
        "keywords": [
            "이번 달 지원사업 공고", "정부 지원사업 모집 중", "창업지원사업 공고",
            "기업마당 공고", "K-Startup 공고", "government support program Korea",
        ],
        "stale_after_days": 1,
        "answer_kind": "notice",
        "columns": [
            ("title", "공고명", "title"),
            ("field", "분야", "field"),
            ("ministry", "소관부처", "ministry"),
            ("application_period", "접수기간", "period"),
            ("d_day", "마감", "dday"),
        ],
    },
}

CATEGORY_ORDER = list(CATEGORIES.keys())


def get_category(slug: str) -> dict[str, Any] | None:
    return CATEGORIES.get(slug)


def category_path_list(slug: str) -> list[str]:
    return list(CATEGORIES[slug]["category_path"])
