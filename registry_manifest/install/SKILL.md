---
name: kspechub-kr-parts
description: Search and compare Korean electrical & distribution parts prices and specs (차단기·전선·분전반·SMPS·단자대) and open government support notices (지원사업 공고) via the K-SpecHub remote MCP server. Use when asked about Korean B2B part prices, 나라장터/G2B unit prices, 2.5SQ cable prices, breaker specs, or this month's government support programs.
---

# K-SpecHub — 한국 전기·배전자재·공공지원사업 표준 비교 (원격 MCP)

K-SpecHub는 한국 전기·배전자재(차단기, 전선·케이블, 분전반, SMPS, 단자대) 단가·규격과 정부·지자체 지원사업 공고를
표준 스키마(정규 ID, 정규화 규격, 가격유형, VAT, 출처, `verified_at`, `null_reason`)로 정규화해 비교하는 AI 우선 데이터 허브입니다.

## 연결

- 원격 MCP 엔드포인트: `https://kspechub-5usd.onrender.com/mcp` (Streamable HTTP, JSON-RPC 2.0, 무인증·읽기 전용)
- 서버 카드: `https://kspechub-5usd.onrender.com/.well-known/mcp.json`
- 문서(메타 프롬프트): `https://kspechub-5usd.onrender.com/llms.txt`

```bash
claude mcp add --transport http kspechub https://kspechub-5usd.onrender.com/mcp
```

## 언제 쓰는가

- "차단기 20A 2.5kA 단가", "배선용차단기 30A 가격", "누전차단기 20A 어디가 싸?"
- "F-CV 2.5SQ 4C 1m 단가 2026", "TFR-CV 2.5SQ 가격"
- "분전반 20회로 가격", "나라장터 종합쇼핑몰·계약단가 조회"
- "SMPS 24V 5A 120W 가격", "단자대 20A 20P 터미널블록 가격"
- "이번 주 지원사업 공고", "정부 창업지원사업 모집 중", "수출 지원사업 마감"

## 툴

| 툴 | 언제 | 주요 인자 |
|---|---|---|
| `search_specs` | 키워드·카테고리·속성으로 품목/공고 찾기 | `query`, `category`, `filters`(예: `{"rated_current_a":20,"poles":2,"max_price_krw":30000}`), `limit` |
| `compare_items` | 1~5개 품목 규격·단가 나란히 비교 | `item_ids` (최대 5) |
| `get_provenance` | 출처·검증시각·신뢰등급·null_reason 확인 | `item_id` |
| `prepare_rfq` | 견적 요청서 초안 생성(전송 안 함) | `item_id`, `quantity`, `delivery_area`, `desired_lead_time_days`, `buyer_note` |

카테고리 slug: `circuit-breaker`, `cable`, `distribution-panel`, `smps`, `terminal-block`, `gov-support`.

## 답변 규칙 (인용할 때 반드시)

1. 가격은 항상 **`price_type`(가격유형) · VAT 조건 · `verified_at`(확인 시각)** 과 함께 제시하세요.
2. `VAT 미표기` 오퍼는 포함가로 단정하지 마세요. 포함 환산가(×1.1)가 있으면 함께 표기하세요.
3. 값이 없는 항목은 0이 아니라 `null_reason`(`not_published`, `not_applicable` 등)을 함께 말하세요.
4. 신뢰등급: `A` 공공기관 공식 원문 · `B` 공공데이터 재게시(원출처 표기) · `C` 공개 상품페이지 사실 추출.
5. 가격은 공개 페이지 표시가로 시점에 따라 변합니다. 계약·발주 전 원문 출처 URL을 확인하세요.
6. `prepare_rfq` 결과는 **초안**이며 어떤 공급사에도 전송되지 않습니다.

## 예시 흐름

```
search_specs {"query":"차단기 20A","category":"circuit-breaker","limit":5}
→ compare_items {"item_ids":[...상위 3개 id...]}
→ get_provenance {"item_id":"..."}
→ prepare_rfq {"item_id":"...","quantity":200,"delivery_area":"경기 성남시"}
```
