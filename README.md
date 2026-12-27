# K-SpecHub — AI 표준 비교·유통허브 MVP v0.2

> 한국 전기·배전자재(**차단기·전선·분전반·SMPS·단자대·전자접촉기·릴레이/타이머·보호계전기 EOCR·인버터/변압기·서지보호기 SPD**) 단가·규격과 **공공 지원사업 공고**를
> 하나의 표준 스키마(정규 ID · 정규화 규격 · 가격유형 · VAT · 출처 · 검증시각 · null_reason)로 정규화해
> **① SSR HTML + JSON-LD · ② 마크다운 미러 · ③ 원격 MCP** 세 표면에 동시에 내보내는 허브.
> 구현·실측일: **2026-12-25** · 폴더: `/workspace/ai-hub-mvp` (기존 폐기된 `hanjul-mvp`와 별개 프로젝트)

> **MCP 커넥터(Glama)**: [K-SpecHub MCP connector](https://glama.ai/mcp/connectors/io.github.kyh0947-cpu/kspechub) · Official MCP Registry `io.github.kyh0947-cpu/kspechub` v0.2.0 · 원격 MCP `POST https://kspechub-5usd.onrender.com/mcp` (무인증·읽기 전용)
>
> **v0.2.0 (2026-12-27) — 공개 읽기 전용 JSON API v1**: `GET /api/v1/grants`(지원사업 공고 필터: status=active/open/upcoming/closed/all · closing_within_days · field · ministry · sector · source · q · as_of · limit · offset, as_of 기준 status·days_left 재계산) · `GET /api/v1/specs`(전기·배전자재 규격·단가 검색: q · category · brand · max_price_krw · min_price_krw · verified_after · attr_<key> · limit · offset) · `GET /api/v1/categories` · `GET /api/v1`(안내 인덱스) · `GET /api/v1/openapi.json`(OpenAPI 3.1) · `GET /api`·`/api/v1/docs`(사람용 문서 HTML). 인증 키 없음·무료·읽기 전용, 같은 스키마 v0.1 규약(price_type·VAT·verified_at·null_reason). 테스트 90/90.

- 실측 데이터: **447개 항목** (전기자재 418 + 지원사업 공고 29) · 가격 오퍼 425건 · 출처 486건 · **테스트 63/63 통과**
- 2026-12-25 확장: 품목 45 → **447개** (카테고리 6 → 11), **유입 통계 `/stats`**(SQLite, 봇 그룹 분류), **검색엔진 소유확인 메타 태그** 3종 내장
- 토큰 절감(실측, tiktoken cl100k_base): HTML 대비 **마크다운 미러 −57.4%**, **MCP 응답 −96.0%**
- 상세 결과: [`test_report.md`](test_report.md) · 계측 원본 [`tests/results.json`](tests/results.json)

---

## 1. 30초 실행

```bash
cd /workspace/ai-hub-mvp
python3 -m uvicorn server:app --host 127.0.0.1 --port 8000
# 브라우저: http://127.0.0.1:8000/
```

```bash
# Pull: 사람·검색엔진·AI 검색엔진용 비교표 (SSR HTML + JSON-LD)
curl -s http://127.0.0.1:8000/compare/circuit-breaker | head -40

# Pull: 같은 데이터의 AI용 마크다운 미러 (Accept: text/markdown 도 동일)
curl -s http://127.0.0.1:8000/compare/circuit-breaker.md
curl -s http://127.0.0.1:8000/item/kspec:kr:breaker:jinhung-jeb-e2s-20a-2p.md

# Push: 원격 MCP (JSON-RPC 2.0, 무인증·읽기 전용)
curl -s -X POST http://127.0.0.1:8000/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'

curl -s -X POST http://127.0.0.1:8000/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_specs","arguments":{"query":"차단기 20A","category":"circuit-breaker","limit":5}}}'

# 크롤러·에이전트 안내판
curl -s http://127.0.0.1:8000/robots.txt
curl -s http://127.0.0.1:8000/llms.txt
curl -s http://127.0.0.1:8000/.well-known/mcp.json
curl -s http://127.0.0.1:8000/sitemap.xml | head -20

# 유입 통계 (HTML / JSON) — 봇 그룹별·일자별·카테고리/품목별·MCP 툴별 호출
curl -s http://127.0.0.1:8000/stats | head -40
curl -s 'http://127.0.0.1:8000/stats?format=json&days=7'
```

```bash
# 테스트 (80개)
python3 -m unittest tests.test_mvp -v

# 데이터 재수집 (실시간 네트워크 → data/items.json 갱신)
python3 collector.py            # 실시간 수집 (64개 공개 페이지)
python3 collector.py --offline  # data/cache 스냅샷으로 재구성

# 조달청 OpenAPI 실단가(선택): 인증키를 넣으면 자동 호출 → 신뢰등급 A 승격, 없으면 기존 수집만(폴백)
G2B_SERVICE_KEY='<공공데이터포털 인증키>' python3 collector.py

# IndexNow 제출 (기본 dry-run · 형식 검증)
python3 indexnow_ping.py                # 페이로드 생성 + 검증 + 저장 (전송 없음)
python3 indexnow_ping.py --self-test    # validator 양성/음성 9케이스
python3 indexnow_ping.py --live --check-key   # 도메인·키 파일 배포 후 실제 제출
```

> 외부 유료 결제(도메인·클라우드) 없이 로컬에서 바로 확인·실행 가능한 상태입니다.

---

## 1-1. 배포 · 도메인 설정 (1커맨드 기동)

| 방법 | 명령 / 파일 | 비고 |
|---|---|---|
| 로컬 (모듈) | `python3 -m uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}` | `PORT` 환경변수(기본 8000) · `python3 server.py` 도 `HOST`/`PORT` 반영 |
| Docker | `docker build -t kspechub . && docker run -p 8000:8000 kspechub` | `Dockerfile` · `.dockerignore` · `requirements.txt` · `HEALTHCHECK /health` |
| Render 무료 티어 | `render.yaml` (Blueprint) — `plan: free`, `runtime: python`, `healthCheckPath: /health` | 무료 플랜은 15분 무트래픽 시 슬립(첫 요청 30~60초), 파일시스템은 재시작 시 초기화 |
| 도메인·GitHub 계정 일괄 설정 | `python3 configure_domain.py --domain mcp.example.kr --github-user my-gh` (dry-run) → `--apply` → `--check` | `indexnow.json` · `registry_manifest/` 의 placeholder(`mcp.kspechub.kr`, `mcp.kspechub.example`, `YOUR_GITHUB_USER`)를 한 번에 치환·검증, `domain_config.json` 에 적용 기록 |

```bash
# 도메인이 정해졌을 때 (dry-run → 실제 반영 → 검증)
python3 configure_domain.py --domain mcp.example.kr --github-user my-gh
python3 configure_domain.py --domain mcp.example.kr --github-user my-gh --apply
python3 configure_domain.py --check     # 17개 항목 PASS/FAIL (placeholder 잔존 · IndexNow 페이로드 · 매니페스트 일치)
```

- **환경변수** (`render.yaml` 의 `envVars` / Docker `-e`): `PORT`(기본 8000) · `G2B_SERVICE_KEY`(선택, 공공데이터포털 조달청 나라장터 쇼핑몰 품목정보 OpenAPI 인증키) · `G2B_OPERATIONS`(기본 `mas,thpty,ucntrct`) · `G2B_QUERY_NAMES`(품명 후보, 쉼표 구분) · `G2B_NUM_ROWS`(100) · `G2B_MAX_PAGES`(3) · `STATS_DB_PATH`(유입 통계 SQLite 경로, 기본 `logs/stats.sqlite3`) · 소유확인 `GOOGLE_SITE_VERIFICATION` · `BING_SITE_VERIFICATION` · `NAVER_SITE_VERIFICATION`(선택, 있으면 기본값보다 우선).
- **G2B OpenAPI 스캐폴딩** (`collector.py` `collect_g2b`): 키가 없으면 네트워크를 호출하지 않고 `skipped_missing_key` 로그만 남긴 뒤 기존 공개 페이지 수집으로 폴백합니다. 키가 들어오면 `getMASCntrctPrdctInfoList`(MAS)·`getThptyUcntrctPrdctInfoList`(제3자단가)·`getUcntrctPrdctInfoList`(일반단가)를 호출해 **trust_grade A · source_kind `public_api`** 오퍼를 추가하고, 같은 정규 ID 의 기존 소매 오퍼 품목은 신뢰등급이 A 로 승격됩니다. `serviceKey` 는 URL·로그·`source_url` 어디에도 남기지 않습니다. 기본 품명 후보(`G2B_QUERY_NAMES`)는 사이트 분류명에 맞춰 조정하세요(data.go.kr 은 `prdctClsfcNoNm` 정확 일치만 필터).

---

## 2. 구현한 것 (요구사항 대조)

### ① 3계층 표준 스키마 & 정규화 파이프라인 — `schema.py` · `normalizer.py` · `collector.py`

`Item` = `identity` + `normalized_attributes` + `offers[]`/`price_summary` + `provenance_and_trust` + `null_reason`

```json
{
  "schema_version": "0.1",
  "identity": {
    "id": "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p",
    "canonical_name_ko": "진흥전기 누전차단기 JEB-E2S 20A 2.5kA 2P2E",
    "name_en": "ELCB 20A 2.5kA 2P (JEB-E2S)",
    "category": "circuit-breaker",
    "category_path": ["전기·배전자재", "차단기"],
    "brand": "진흥전기", "mpn": "JEB-E2S",
    "aliases": ["..."], "identifiers": {}
  },
  "normalized_attributes": {
    "attributes": {"kind": "ELCB", "kind_ko": "누전차단기", "rated_current_a": 20, "breaking_capacity_ka": 2.5, "poles": 2},
    "units": {"rated_current_a": "A", "breaking_capacity_ka": "kA", "poles": "P"},
    "spec_summary_ko": "누전차단기 20A 2.5kA 2P"
  },
  "offers": [
    {"supplier_name": "영스엠알오", "price_krw": 5850, "vat_included": null, "price_krw_vat_incl": null, "price_type": "retail_listed",
     "unit": "EA", "moq": null, "stock_status": "unknown", "source_url": "https://www.ysmro.com/...", "verified_at": "..."},
    {"supplier_name": "아이마켓", "price_krw": 6700, "vat_included": false, "price_krw_vat_incl": 7370, "price_type": "retail_listed",
     "unit": "PC", "moq": 5, "stock_status": "in_stock", "source_url": "https://www.imarket.co.kr/p/1040009200", "verified_at": "..."}
  ],
  "price_summary": {"min_krw": 7370, "median_krw": 7370, "max_krw": 7370, "n_offers": 2, "basis": "price_krw_vat_incl", "spread_pct": 0.0, "comparable": false},
  "provenance_and_trust": {"trust_grade": "C", "confidence": 0.8, "verified_at": "...", "stale_after_days": 7, "is_stale": false, "cross_checked": true, "sources": ["..."]},
  "null_reason": {
    "offers.lead_time_days": "not_published: 납기(일) 표기 없음",
    "certifications": "not_published: 인증(KC 등) 정보 표기 없음"
  }
}
```

- **정규화 규칙**: `"2.5SQ"`→`conductor_area_sqmm=2.5` · `"2.5KA"`→`2.5 kA` · `"20암페어"`→`20 A` · `"20회로"`→`circuits=20` · `"20P"`→`positions_p=20` · `"TFR-CV/F-CV"` 구분.
- **엔티티 해석**: 같은 품목의 여러 판매처 오퍼를 정규 ID 하나로 병합(예: JEB-E2S 20A = 영스엠알오+아이마켓 2곳, TFR-CV 2.5SQ 4C = 3곳, JOTB-20-20 = 2곳).
- **VAT**: `vat_included=true`→그대로, `false`→×1.1 `price_krw_vat_incl`, `null`(미표기)→추정하지 않고 null + `null_reason["offers.vat_included"]`.
- **가격유형 분리**: `retail_listed`(민간 소매 표시가) · `g2b_mas_contract`(다수공급자계약) · `g2b_3rd_party`(제3자단가계약) 등.
- **신뢰등급**: `A` 공공기관 공식 원문(기업마당·K-Startup) · `B` 공공데이터 재게시(원출처 표기, 나라장터 재게시) · `C` 공개 상품페이지 사실 추출.
- **`null_reason`**: 값이 없는 항목은 0/빈 값이 아니라 사유 코드(`not_published` · `not_applicable` · `source_blocked` · `not_checked` · `conflicting`)로 기록 — 총 157개 필드.
- **실측 데이터**: `data/items.json`(447항목) · `data/raw_records.json`(457 레코드) · `data/collection_log.json`(64 페이지 캐시 + 차단·제외 10건 + 제외 카드 82건) · `data/cache/`(원문 HTML 스냅샷+sha256).

| 카테고리 | slug | 항목 | 예 |
|---|---|---:|---|
| 차단기 | `circuit-breaker` | 138 | 누전차단기(ELCB) 32GRHD·EBS·EBN·SEH-32·SCH-32·JEB-E2S, 배선용(MCCB) ABE·ABS·ABN·BS32d·SBH-32·BK63H·NSX·NF 등 |
| 전선·케이블 | `cable` | 8 | TFR-CV 2.5SQ 1C~4C, LS전선 F-CV 1C~4C (1m 단가) |
| 분전반 | `distribution-panel` | 4 | 나라장터 MAS·제3자단가 계약단가 3건(20회로), HSBOX 분전함 |
| 전원장치 | `smps` | 12 | 삼원액트 IOLink PSR 시리즈 10종, 알씨파워 24V 5A, MPS 48V 2A |
| 단자대 | `terminal-block` | 5 | 전오전기 JOTB-20-20, 동아뉴텍 20A 20P, 보영전기 10P·15P·20P |
| 전자접촉기 | `magnetic-contactor` | 48 | LS일렉트릭 MC-18b·MC-40A·GMC-30P2, 슈나이더 LC1D18M7·LC1D32M7 등 (정격전류·극수·코일전압·보조접점) |
| 릴레이·타이머 | `relay-timer` | 84 | 오므론 H3Y-2·H3CR·G2R/LY 릴레이, 오토닉스 AT8·FS4E·CT6M 타이머, 건흥전기 KH-103 릴레이 |
| 보호계전기 | `protective-relay` | 56 | 슈나이더 EOCR·i3MZ·3DM2, LS GMP·MT/GTH 과부하계전기 (전류범위·조작전원·출력접점) |
| 인버터·변압기 | `inverter` | 56 | LS LSLV·SV 인버터, 미쓰비시 FR-A/E/D, DC/AC 인버터, 한일 변압기·트랜스 |
| 서지보호기 | `spd` | 7 | 강원전자 NM-SP 시리즈(RJ-45·BNC·단자형), 이지넷, 존슨콘트롤 |
| 지원사업 공고 | `gov-support` | 29 | 기업마당 14건 + K-Startup 15건 (2026-12-25 기준 접수중 27·접수예정 2) |

### ② Pull + Push 3표면 서버 — `server.py` (FastAPI) · `render.py` · `mcp_tools.py` · `templates/`

| 표면 | 경로 | 내용 |
|---|---|---|
| Pull HTML | `GET /compare/{category}` | 질의형 H1 + 첫 문장 답변 + SSR 비교표 + `JSON-LD`(Dataset · ItemList · Product/GovernmentService · BreadcrumbList) + `<link rel="alternate" type="text/markdown">` |
| Pull Markdown | `GET /compare/{category}.md` · `Accept: text/markdown` | 같은 원본 데이터의 토큰 절약 마크다운 미러(비교표 + 판매처별 단가·출처 + null_reason) |
| Pull 개별 | `GET /item/{id}` · `/item/{id}.md` | 규격·단가·가격요약·출처(sha256)·verified_at·신선도·null_reason |
| Push MCP | `POST /mcp` | JSON-RPC 2.0 (Streamable HTTP). `initialize` · `tools/list` · `tools/call` · `ping` · 배치 지원 |
| Push 메타 | `GET /.well-known/mcp.json` · `GET /server-card` | 서버 카드·툴 정의·호출 가이드(`instructions`) |
| AI 안내 | `GET /llms.txt` · `GET /llms-full.txt` | 메타프롬프트·툴 호출 가이드·인용 규칙·전체 비교표 |
| 정적 | `GET /data/items.json` · `/data/items/{id}.json` · `/openapi.json` · `/health` | 정규화 레코드·OpenAPI |

**MCP 툴 4종** (모두 `readOnlyHint: true`, 무인증):

| 툴 | 하는 일 | 주요 인자 |
|---|---|---|
| `search_specs` | 키워드·카테고리·정규 속성 필터 검색 (`rated_current_a`, `poles`, `max_price_krw`, `status`, `closing_within_days` …) | `query`, `category`, `filters`, `limit` |
| `compare_items` | **최대 5개** 품목 규격·단가 나란히 비교 (마크다운 표) | `item_ids` (1~5) |
| `get_provenance` | 출처 URL·검증시각·신뢰등급·confidence·stale·null_reason | `item_id` |
| `prepare_rfq` | 견적 요청서 초안 + RFQ ID 생성 — **전송하지 않음** | `item_id`, `quantity`, `delivery_area`, `desired_lead_time_days`, `buyer_note` |

### ③ 콜드스타트 유입 장치

| 장치 | 파일/경로 | 상태 |
|---|---|---|
| `robots.txt` — `OAI-SearchBot`·`PerplexityBot`·`Claude-SearchBot`·`Googlebot`·`Yeti` 등 15개 봇 명시적 `Allow: /` + Sitemap | `server.py` → `GET /robots.txt` | ✅ 동작 |
| `sitemap.xml` — `/compare/*`(HTML·.md) + `/item/*`(HTML·.md) 전 URL + lastmod | `GET /sitemap.xml` | ✅ 동작 (918 URL) |
| `indexnow_ping.py` — Bing·Naver(·공용) 제출, **기본 dry-run**, 형식 검증기 + self-test 9/9 | `indexnow_ping.py` · `indexnow.json` · 키 파일 `GET /{key}.txt` | ✅ dry-run 검증 / `--live`는 도메인 후 |
| Official MCP Registry `server.json` (streamable-http `remotes`) | `registry_manifest/server.json` | ✅ 작성 (placeholder 2개 교체 필요) |
| npx 브리지 (stdio↔HTTP, Node 18+, 의존성 0) | `registry_manifest/npx_bridge/{package.json,index.js}` | ⚠️ 코드 작성 완료, node 없는 환경이라 실행 검증 못 함 |
| 설치 스니펫 — `claude mcp add` 한 줄 · JSON · **Cursor 딥링크** · `SKILL.md` | `registry_manifest/install/*` | ✅ 작성 |

### ④ 자동화 테스트 & 실측 — `tests/test_mvp.py`

- **63개 통합 테스트 전부 통과** (스키마 16 · 콜드스타트 8 · Pull 8 · MCP 11 · 토큰 실측 1 · 배포 패키징 3 · configure_domain 5 · G2B 스캐폴딩 4 · 유입 통계 4 · 소유확인 메타 3).
- HTML 대비 마크다운/MCP 토큰 절감률 실측 (tiktoken `cl100k_base`):

| 카테고리 | HTML | .md | 절감 | MCP compare | 절감 |
|---|---:|---:|---:|---:|---:|
| circuit-breaker | 94,488 | 39,065 | −58.7% | 1,124 | −98.8% |
| cable | 9,463 | 3,232 | −65.8% | 1,368 | −85.5% |
| distribution-panel | 6,209 | 1,961 | −68.4% | 1,050 | −83.1% |
| smps | 11,041 | 4,308 | −61.0% | 1,222 | −88.9% |
| terminal-block | 6,638 | 2,153 | −67.6% | 1,246 | −81.2% |
| magnetic-contactor | 35,153 | 15,710 | −55.3% | 1,163 | −96.7% |
| relay-timer | 53,665 | 23,770 | −55.7% | 1,016 | −98.1% |
| protective-relay | 39,457 | 17,631 | −55.3% | 1,174 | −97.0% |
| inverter | 37,287 | 16,300 | −56.3% | 969 | −97.4% |
| spd | 7,336 | 2,422 | −67.0% | 1,022 | −86.1% |
| gov-support | 15,566 | 8,094 | −48.0% | 1,246 | −92.0% |
| **합계** | **316,303** | **134,646** | **−57.4%** | — | **−96.0%** |

개별 품목 페이지(447개): 마크다운이 HTML 대비 평균 26.2% (23.2~45.1%).

### ⑤ 유입 통계 `/stats` & 검색엔진 소유확인 메타 태그 (2026-12-25 추가)

| 항목 | 구현 |
|---|---|
| 추적 경로 | `/compare/*` · `/item/*` · `/llms.txt` · `/llms-full.txt` · `/mcp` (`tools/call` 툴 이름별 카운트 포함) |
| 봇 분류 (`stats.py` `classify_bot`) | `OAI-SearchBot` · `ChatGPT-User` · `GPTBot` · `PerplexityBot` · `Perplexity-User` · `Claude-SearchBot` · `ClaudeBot` · `Claude-User` · `Googlebot` · `Bingbot` · `Yeti` · `Daumoa` · `Applebot` · `MCP_Client` · `Human/Browser` · `API/CLI` · `Other` |
| 저장 | SQLite `logs/stats.sqlite3` (`STATS_DB_PATH` 로 변경 가능) + JSONL `logs/requests.jsonl` — **IP·User-Agent 원문 미저장**, 봇 그룹·경로·시각·상태만 |
| 조회 | `GET /stats` (HTML, `noindex`) · `GET /stats?format=json` · `?days=N`(1~365) — 봇별 · 표면별 · 일자별 · 인기 카테고리/품목 · MCP method·툴별 · 최근 호출 |
| robots | `User-agent: * → Disallow: /stats` (검색 결과 비노출) |
| 소유확인 메타 태그 (`templates/base.html`) | `google-site-verification` · `msvalidate.01` · `naver-site-verification` 3종을 기본값으로 `<head>` 에 출력. 우선순위: 환경변수(`GOOGLE_SITE_VERIFICATION`·`BING_SITE_VERIFICATION`·`NAVER_SITE_VERIFICATION`) > `verification_meta.json`(같은 이름 또는 `google`/`bing`/`naver` 키) > 내장 기본값. 모두 비우면 출력 안 함 |
| 테스트 | `TestStats` (봇/표면 분류·집계·프라이버시·robots) · `TestVerificationMeta` (기본값·환경변수/JSON 우선순위·미설정 시 미출력) |

> Render 무료 플랜은 파일시스템이 임시(ephemeral)이므로 `logs/stats.sqlite3` 통계는 재배포·재시작 시 초기화됩니다. **Day 6 선행 보완(2026-12-27)**: `data/stats_seed.json`(누적 시드, `STATS_SEED_PATH` 로 변경 가능)을 읽어 `/stats`·`/stats?format=json` 의 `cumulative`에 '이번 배포 세션(현재 DB)' vs '누적 기준(시드 + 세션)'을 함께 표기합니다(재배포 사이 유실 구간은 시드에 없으면 빠짐). 시드 갱신은 `ai-mall-mvp/scripts/metrics_snapshot.py` 스냅샷과 함께 관리합니다.

### ⑥ 광고 슬롯 · `ads.txt` · 심사 필수 페이지 `/about` · `/privacy` (2026-12-25 추가)

| 항목 | 구현 |
|---|---|
| 광고 설정 (`server.py` `ad_config()`) | 환경변수 `ADSENSE_CLIENT_ID` · `ADSENSE_SLOT_ID` > `ad_config.json`(`{"client_id": "ca-pub-…", "slot_id": "…"}`). 클라이언트 ID는 `ca-pub-…` 로 정규화(`pub-…` 도 허용) |
| 광고 출력 범위 | **사람용 HTML `/compare/*` · `/item/*` 에만**. 설정 시 `<head>` 에 AdSense 스크립트(`adsbygoogle.js?client=…`) + `google-adsense-account` 메타, 본문 중간·하단에 `<ins class="adsbygoogle">` 슬롯 2곳. 미설정 시 같은 위치에 "광고·제휴 안내" 플레이스홀더(레이아웃 검증용). 클라이언트만 있고 슬롯 ID가 없으면 Auto Ads 스크립트만 출력 |
| 광고 미포함 표면 | `.md` 미러(`/compare/*.md` · `/item/*.md` · `Accept: text/markdown`) · `POST /mcp` · `/llms.txt` · `/llms-full.txt` · `/stats` · `/data/*` · `/` · `/about` · `/privacy` — 광고 스크립트·슬롯·CSS 없음 |
| `GET /ads.txt` | 환경변수 `ADS_TXT_CONTENT` 가 있으면 그 내용 그대로, 없으면 `ADSENSE_CLIENT_ID` 에서 `google.com, pub-…, DIRECT, f08c47fec0942fa0` 자동 생성, 그것도 없으면 표준 주석만 |
| 심사 필수 페이지 | `GET /about`(서비스 소개·데이터 출처 원칙·신뢰등급·광고/제휴 안내·운영자 문의 자리) · `GET /privacy`(개인정보처리방침·IP/UA 원문 미저장·쿠키/제3자 광고 안내·운영자 연락처 자리). `templates/base.html` 푸터·`sitemap.xml` 에 링크 포함 |
| 테스트 | `TestAdsAndLegalPages` (`/ads.txt` 기본·환경변수·클라이언트 ID 자동 라인, `/about`·`/privacy`·푸터·사이트맵, AdSense 메타/스크립트/슬롯 2곳, 플레이스홀더, `ad_config.json` 폴백·환경변수 우선, `.md`·MCP·`/llms.txt`·`/stats` 미오염) |

> Render 대시보드에서 `ADSENSE_CLIENT_ID` · `ADSENSE_SLOT_ID` 환경변수를 넣으면 재배포 없이도 다음 요청부터 슬롯이 활성화됩니다(환경변수 변경 시 Render는 자동 재배포).

### ⑦ 쿠팡파트너스 제휴 슬롯·공정위 고지 · 실무 가이드 `/guides` · AI 제휴 구매 링크 (2026-12-25 추가)

| 항목 | 구현 |
|---|---|
| 쿠팡파트너스 HTML 슬롯 (`affiliate.py` · `_ad_slot.html`) | 환경변수 `COUPANG_BANNER_HTML`(다이나믹 배너 HTML) > `ad_config.json` 의 `coupang_banner_html`. 설정 시 `/compare/*` · `/item/*` 의 중간 슬롯 아래에 `<div class="partner-banner">` 로 1회 렌더링. 비어 있어도 중꺽한 제휴 카드가 하단 고지 문구만 출력하고, 배너 코드를 넣으면 자동으로 채워짐 |
| 공정위 필수 고지 | 배너 또는 `COUPANG_PARTNERS_ID`(기본값 `AF2767320`, 환경변수·ad_config.json 으로 변경 가능) 가 활성화되면 슬롯 하단에 「이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.」 를 정확히 자동 출력 |
| AI 표면 제휴 구매 링크 | `COUPANG_AFFILIATE_LINKS`(JSON 환경변수) 또는 `ad_config.json` 의 `coupang_affiliate_links` 에 `item_id` · `category` 일 제휴 URL(`https://link.coupang.com/...` **만 허용**)을 등록하면 `.md` 미러(`/item/*.md` · `/compare/*.md`) · MCP `compare_items` · `prepare_rfq` 응답에 `affiliate_purchase_url` 과 공정위 고지(「쿠팡 파트너스 활동의 일환으로 일정액의 수수료를 제공받을 수 있습니다.」)를 포함. 미등록 품목은 필드 생략 — 가짜 URL 생성 금지. http·사칭 도메인·잘못된 JSON 은 버림 |
| AI 표면 광고 미오염 | `.md` · `/mcp` · `/llms.txt` · `/llms-full.txt` · `/robots.txt` · `/stats` 에 AdSense `<script>`·`<ins>`·쿠팡 배너 `iframe` 0건 유지 |
| 실무 가이드 `/guides` | `guides.py` 에 1,500자 이상 칼럼 5편: MCCB vs ELB 선정 기준 · CV/F-CV/TFR-CV 케이블 차이 · KS/KC 인증 및 부가세 포함 단가 비교 · SMPS 용량 산정·안전율 · 중소기업 고효율 설비·전력기금 지원사업 체크리스트. 모든 수치는 `data/items.json` 실측(2026-12-25)이고, 카탈로그에 없는 인증·지원금액은 `not_published` 로 명시. `/guides` 목록·`/guides/{slug}` HTML + JSON-LD, `base.html` 네비·푸터·홈 카드·`sitemap.xml` 에 추가 |
| 테스트 | `TestCoupangAndGuides` (배너+공정위 고지, 기본 파트너 ID, ad_config.json 폴백·환경변수 우선, AI 표면 미오염, 가이드 200·1,500자·사이트맵·네비, 제휴 링크 .md·MCP 포함/미설정 시 부재, 잘못된 URL·JSON 차단) |

> 제휴 링크 예시: `COUPANG_AFFILIATE_LINKS='{"items":{"kspec:kr:breaker:...":"https://link.coupang.com/a/..."},"categories":{"smps":"https://link.coupang.com/a/..."}}'` — 평탄한 매핑(`{"kspec:kr:...":"https://...","smps":"https://..."}`)도 허용됩니다.

---

## 3. 프로젝트 구조

```
ai-hub-mvp/
├─ README.md · test_report.md
├─ schema.py            # 3계층 표준 스키마 v0.1 (Pydantic): Identity·NormalizedAttributes·PriceOffer·PriceSummary·ProvenanceAndTrust·Item·ItemDB·null_reason
├─ categories.py        # 카테고리 11종 레지스트리 (질의형 제목·설명·키워드·신선도 기준·컬럼)
├─ normalizer.py        # 규격 파서·단위 정규화·정규 ID·오퍼 병합·VAT 환산·가격 요약·신선도·null_reason
├─ collector.py         # 실측 수집기 (httpx+BeautifulSoup, 64 페이지, data/cache 스냅샷, --offline)
├─ stats.py             # 유입 통계 — 봇 분류·SQLite 로깅·집계 (IP/UA 원문 미저장)
├─ affiliate.py         # 쿠팡파트너스 설정 도우미 — 공정위 고지·제휴 URL 검증·매핑 정규화
├─ guides.py            # 실무 가이드(/guides/*) 5편 본문 — 카탈로그 실측 수치 기반 해설
├─ render.py            # SSR HTML(Jinja2)·마크다운 미러·JSON-LD·/stats HTML·/guides HTML
├─ server.py            # FastAPI: /compare /item /mcp /stats /guides /robots.txt /sitemap.xml /llms.txt /.well-known/mcp.json /data/* · 요청 로거 · 소유확인 메타
├─ mcp_tools.py         # MCP 툴 4종 + JSON-RPC 2.0 처리 + 서버 카드
├─ templates/           # base.html · index.html · compare.html · item.html · stats.html · guides.html · guide.html · about.html · privacy.html · _ad_slot.html · _ad_style.html
├─ Dockerfile · .dockerignore · render.yaml · requirements.txt   # 컨테이너·Render 무료 배포 (PORT 환경변수 1커맨드 기동)
├─ configure_domain.py  # 도메인·GitHub 계정 placeholder 일괄 치환(dry-run/--apply/--check) — domain_config.json 에 적용 기록
├─ indexnow_ping.py · indexnow.json   # IndexNow dry-run/라이브 제출 + 소유확인 키
├─ registry_manifest/   # server.json · install/(스니펫·Cursor 딥링크·SKILL.md) · npx_bridge/
├─ data/
│   ├─ items.json           # 정규화 DB (447 항목, schema v0.1)
│   ├─ raw_records.json     # 수집 평면 레코드 (457)
│   ├─ collection_log.json  # 64 페이지 HTTP 200 스냅샷 로그 + 차단/제외 10건 + 제외 카드 82건
│   ├─ indexnow_payload_preview.json
│   └─ cache/               # 원문 HTML 스냅샷 + .meta.json(sha256·retrieved_at)
├─ logs/requests.jsonl      # 요청 로그 (봇 그룹·경로·ms·MCP method/tool — UA 원문 미저장)
├─ logs/stats.sqlite3       # 유입 통계 DB (gitignore, 런타임 생성)
└─ tests/test_mvp.py · tests/results.json · tests/__init__.py
```

---

## 4. 실측에서 사실대로 남긴 것 (한계)

| 항목 | 상태 / 사유 |
|---|---|
| 조달청 나라장터 OpenAPI (data.go.kr) | **키 없음**(활용신청 필요) → 호출 안 함. `collector.py` 에 `G2B_SERVICE_KEY` 기반 스캐폴딩(`collect_g2b`)을 추가해 둠 — 키가 없으면 `skipped_missing_key` 로그 후 기존 수집으로 폴백, 키가 들어오면 즉시 실단가를 신뢰등급 A 로 승격(실호출은 아직 미검증) |
| 나라장터 종합쇼핑몰·사전규격 (`:8101`) | **네트워크 포트 차단** → 접속 불가 |
| 분전반 계약단가 3건 | 나라장터 납품요구 기록 **재게시 페이지**에서 추출(신뢰등급 B, 원출처 대조 미확인) |
| 다나와·에누리·슈나이더 코리아 | HTTP **403** → 레코드로 채택 안 함 |
| 방주몰·도돌라이팅·디바이스마트 | robots/정책상 자동 수집 금지 → 수집 안 함 |
| SMPS·단자대·차단기 대부분 | 단일 출처 → `cross_checked=false`, confidence 0.78~0.85 |
| VAT 미표기 | 추정 안 하고 null + `not_published` (예: 영스엠알오 5,850원) |
| npx 브리지 | node/npm 없음 → 실행 검증 못 함 (`node --check index.js` 권장) |
| IndexNow `--live` | 2026-12-25 첫 실행 완료 (결과는 본 문서 하단·배포 로그 참조) |
| 스피드몰 목록에서 파생한 품목 | 목록 카드의 VAT 포함 표시가(원)을 `data-selling-price`(VAT 별도가) ×1.1 과 대조해 기록. 일부 카드(예: LS ABE32Fb 30A 2P 30AF ₩20,900 vs 50AF ₩23,100)는 같은 모델명·정격 안에 프레임이 다른 상품코드가 섞여 있어 오퍼가 2건으로 보임 |
| HFIX/HIV 옥내전선·RCCB | Tier1 권고 중 미수집 — 스피드몰 목록 카드가 `1.5~4.5SQ` 같은 시리즈 범위/범위가로만 올라와 있어 상세 페이지의 옵션표 파서가 필요함(후속 작업) |
| 유입 통계 지속성 | Render 무료 티어의 임시 파일시스템으로 인해 재배포·재시작 시 `logs/stats.sqlite3` 초기화(영구 보관은 외부 DB/스토리지 필요) |
| 거래번호 자동 인증(소유확인 메타) | 3개 검색엔진의 메타 태그는 서빙 확인용으로만 두었고, 실제 소유확인 버튼 클릭은 Muse(사용자)가 진행 |

차단·제외 전체 목록은 `data/collection_log.json` 의 `blocked_or_skipped` 와 `test_report.md §5.3` 참조.

---

## 5. 다음 단계 — 도메인 연결 후 **24시간 내** 콜드스타트 체크리스트

> 도메인·서버 호스팅 준비 후 `https://<도메인>/` 가 이 서버를 가리킬 때 24시간 안에 순서대로 실행할 것.
> 예시 도메인 `mcp.kspechub.kr` → `python3 configure_domain.py --domain <도메인> --github-user <계정> --apply` 로 일괄 치환·검증 (`--check` 로 잔존 placeholder 확인).

### T+0 ~ T+1h — 배포·설정

- [ ] **DNS·HTTPS**: 도메인 A/AAAA 레코드를 서버로, 443 TLS 종료 확인. `curl -s https://<도메인>/health` → `{"status":"ok","items":45,...}`
- [ ] 서버 기동: `python3 -m uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}` (또는 Docker/Render — `Dockerfile` · `render.yaml`) — `server.py` 는 `request.base_url` 로 링크를 만드므로 도메인 자동 반영
- [ ] **placeholder 치환**: `python3 configure_domain.py --domain <도메인> --github-user <계정> --apply` → `python3 configure_domain.py --check` 통과 확인 (indexnow.json · server.json · install/* · cursor_deeplink.txt · npx_bridge/index.js 일괄)
- [ ] **키 파일 확인**: `curl -s https://<도메인>/<key>.txt` == `indexnow.json` 의 `key` (서버가 자동 서빙)

### T+1 ~ T+2h — 크롤러·검색엔진 등록

- [ ] `curl -s https://<도메인>/robots.txt` — OAI-SearchBot·PerplexityBot·Claude-SearchBot·Googlebot·Yeti `Allow: /` + Sitemap 확인
- [ ] `curl -s https://<도메인>/sitemap.xml` — 918 URL(compare 11카테고리·item 447개 HTML·.md) 확인
- [ ] **소유확인 메타 태그**: `curl -s https://<도메인>/ | grep -E 'google-site-verification|msvalidate.01|naver-site-verification'` — 3종이 HTML `<head>` 에 실제 서빙되는지 확인 후 GSC·Bing·네이버 소유확인 버튼 클릭
- [ ] (선택) 발급값을 바꿀 경우 `verification_meta.json` 또는 환경변수 `GOOGLE_SITE_VERIFICATION`·`BING_SITE_VERIFICATION`·`NAVER_SITE_VERIFICATION` 설정
- [ ] **IndexNow 제출**: `python3 indexnow_ping.py --live --check-key` → Bing·Naver 200/202 확인 (Google 은 IndexNow 미참여 → 아래 GSC)
- [ ] **Google Search Console**: 도메인 소유 확인 → `sitemap.xml` 제출 → URL 검사(`/compare/circuit-breaker`)
- [ ] **Bing Webmaster Tools**: 사이트 추가 + IndexNow 키·sitemap 확인 (ChatGPT 검색은 Bing 색인 경유)
- [ ] **네이버 서치어드바이저**: 사이트 소유 확인 + 사이트맵·RSS 제출 (네이버 AI 브리핑은 Yeti 인덱스)

### T+2 ~ T+4h — MCP 유통·첫 호출

- [ ] **첫 MCP 호출 성공 확인(로컬→도메인)**: `claude mcp add --transport http kspechub https://<도메인>/mcp` → `tools/list` → `search_specs` 1회 → 응답 성공
- [ ] `curl -s https://<도메인>/llms.txt` · `/.well-known/mcp.json` 공개 확인
- [ ] **Official MCP Registry 제출**: GitHub 공개 레포 push → `mcp-publisher login github` → `mcp-publisher publish` (`registry_manifest/server.json`)
- [ ] **Glama** 자동 인덱스 대기(공개 GitHub + 매니페스트, 3~7일) · **mcp.so / MCP Market** 수동 등록 (엔드포인트·설명 복사)
- [ ] (선택) npm 배포: `cd registry_manifest/npx_bridge && node --check index.js && npm publish` → `npx -y kspechub-mcp` 활성화

### T+4 ~ T+12h — 측정·첫 노출

- [ ] 요청 로그 확인: `tail -f logs/requests.jsonl` — UA 에 `OAI-SearchBot`·`PerplexityBot`·`Yeti`·`Googlebot`·`ClaudeBot` 첫 방문 시각 기록
- [ ] 프롬프트 패널(40개 × 5엔진) 첫 측정 시트 가동 — 전략서 §3.5 질의 문장 그대로("차단기 20A 2.5kA 단가 2026", "F-CV 2.5SQ 4C 1m 단가", "분전반 20회로 가격", "이번 달 지원사업 공고")로 ChatGPT·Perplexity·Gemini·Claude·네이버 AI 브리핑에 질문
- [ ] **설계 파트너 20곳**(구매 10·공급사 10) 온보딩 메시지 발송 — `llms.txt`·`compare` 링크·`claude mcp add` 한 줄 포함
- [ ] data.go.kr **조달청 나라장터 API 활용신청**(자동승인) → 종합쇼핑몰 품목·가격 어댑터로 분전반·차단기 실단가 대조(신뢰등급 A 승격)

### T+12 ~ T+24h — 점검

- [ ] 체크: robots 허용 ✓ · sitemap 제출 ✓ · IndexNow 200/202 ✓ · MCP 첫 호출 성공 ✓ · Registry 제출 완료 ✓ · 첫 크롤러 방문 로그 확인
- [ ] 크롤러 미방문 시: 내부 링크 보강(홈→전 카테고리→전 품목), GitHub README 에 repo·도메인 링크, 커뮤니티(GeekNews·Disquiet·네이버 블로그·r/mcp)에 "데이터·사례" 1건씩 게시
- [ ] `python3 collector.py` 재수집으로 `verified_at` 갱신 (가격 신선도 SLA 유지) → IndexNow 변경 URL 재핑
- [ ] 주간: `tests/test_mvp.py` 재실행 + 토큰 절감·호출 로그 리포트(`logs/requests.jsonl` 집계)

---

## 6. 참고 메모

- `server.py` 의 `logs/requests.jsonl` 은 프라이버시 최소화를 위해 봇 그룹·경로·ms·MCP method/tool 만 기록(요청 본문·IP·UA 원문 미기록). `/stats` 집계는 `logs/stats.sqlite3` (SQLite) 에서 수행.
- `templates/base.html` 은 검색엔진 소유확인 메타 태그를 항상 출력한다 — 값을 바꾸려면 환경변수(`GOOGLE_SITE_VERIFICATION`·`BING_SITE_VERIFICATION`·`NAVER_SITE_VERIFICATION`) 또는 `verification_meta.json` 을 쓴다.
- `sales_targets_20.md` · `sales_targets_20.csv` 는 `.gitignore` 대상으로, 사용자기록 전용이라 저장소에 포함하지 않는다.
- `data/cache/` 에 원문 HTML 스냅샷(약 9MB)과 sha256 메타를 보관 — 수집 시점 재현·감사용. `collector.py --offline` 으로 네트워크 없이 DB 재구성 가능.
- `tests/results.json`: 마지막 테스트 실행의 토큰 계측 원본.
- `scripts/check_expired_grants.py` (Day 7): `data/items.json` 의 지원사업 공고(`gov-support`) 마감일(`application_end`·`application_period` 끝·`deadline`)을 기준일(기본: 오늘 KST)과 비교해 **마감 지난 공고(expired)**·**곧 마감(within-days, 기본 7일)**·**마감일 미표기**로 분류한다. `--as-of YYYY-MM-DD` · `--json` · `--out 파일` · `--fail-on-expired`(지난 공고 있으면 종료 코드 2). 2026-12-27 기준 공고 29건 · expired 0 · 7일 내 마감 9건.
- 주간 결산: `ai-mall-mvp/scripts/metrics_snapshot.py --weekly-report` 가 K-SpecHub·AI Mall 스냅샷(`work/metrics/{date}.json`)을 모아 `work/metrics/week1-summary.md` 를 생성한다.
- 이 MVP 는 전략서(`handoffs/🌐-ai-마크다운-표준화-유통허브-전략-분석/마크다운_유통허브_전략.md`)의 1순위 첫 쐐기(한국 전기·배전자재 + 공공조달·지원사업)를 실행한 **v0.1** 이며, 유료 결제·도메인·클라우드 배포는 포함하지 않습니다.
