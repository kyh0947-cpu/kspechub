# K-SpecHub — AI 표준 비교·유통허브 MVP v0.1

> 한국 전기·배전자재(**차단기·전선·분전반·SMPS·단자대**) 단가·규격과 **공공 지원사업 공고**를
> 하나의 표준 스키마(정규 ID · 정규화 규격 · 가격유형 · VAT · 출처 · 검증시각 · null_reason)로 정규화해
> **① SSR HTML + JSON-LD · ② 마크다운 미러 · ③ 원격 MCP** 세 표면에 동시에 내보내는 허브.
> 구현·실측일: **2026-12-25** · 폴더: `/workspace/ai-hub-mvp` (기존 폐기된 `hanjul-mvp`와 별개 프로젝트)

- 실측 데이터: **45개 항목** (전기자재 33 + 지원사업 공고 12) · 가격 오퍼 37건 · 출처 61건 · **테스트 53/53 통과**
- 토큰 절감(실측, tiktoken cl100k_base): HTML 대비 **마크다운 미러 −63.8%**, **MCP 응답 −84.4%**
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
```

```bash
# 테스트 (53개)
python3 -m unittest tests.test_mvp -v

# 데이터 재수집 (실시간 네트워크 → data/items.json 갱신)
python3 collector.py            # 실시간 수집 (36개 공개 페이지)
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

- **환경변수** (`render.yaml` 의 `envVars` / Docker `-e`): `PORT`(기본 8000) · `G2B_SERVICE_KEY`(선택, 공공데이터포털 조달청 나라장터 쇼핑몰 품목정보 OpenAPI 인증키) · `G2B_OPERATIONS`(기본 `mas,thpty,ucntrct`) · `G2B_QUERY_NAMES`(품명 후보, 쉼표 구분) · `G2B_NUM_ROWS`(100) · `G2B_MAX_PAGES`(3).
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
- **실측 데이터**: `data/items.json`(45항목) · `data/raw_records.json`(49 레코드) · `data/collection_log.json`(36 요청 + 차단 10건) · `data/cache/`(원문 HTML 스냅샷+sha256).

| 카테고리 | slug | 항목 | 예 |
|---|---|---:|---|
| 차단기 | `circuit-breaker` | 9 | 누전차단기 JEB-E2S·SEH-32·SCH-32, 배선용 BS32d·ABE32b·ABE32Fb·ABS32C |
| 전선·케이블 | `cable` | 8 | TFR-CV 2.5SQ 1C~4C, LS전선 F-CV 1C~4C (1m 단가) |
| 분전반 | `distribution-panel` | 4 | 나라장터 MAS·제3자단가 계약단가 3건(20회로), HSBOX 분전함 |
| 전원장치 | `smps` | 7 | 삼원액트 PSR120-24 등 5종, 알씨파워 24V 5A, MPS 48V 2A |
| 단자대 | `terminal-block` | 5 | 전오전기 JOTB-20-20, 동아뉴텍 20A 20P, 보영전기 10P·15P·20P |
| 지원사업 공고 | `gov-support` | 12 | 기업마당 8건 + K-Startup 4건 (2026-12-25 기준 접수중·접수예정) |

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
| `sitemap.xml` — `/compare/*`(HTML·.md) + `/item/*`(HTML·.md) 전 URL + lastmod | `GET /sitemap.xml` | ✅ 동작 (104 URL) |
| `indexnow_ping.py` — Bing·Naver(·공용) 제출, **기본 dry-run**, 형식 검증기 + self-test 9/9 | `indexnow_ping.py` · `indexnow.json` · 키 파일 `GET /{key}.txt` | ✅ dry-run 검증 / `--live`는 도메인 후 |
| Official MCP Registry `server.json` (streamable-http `remotes`) | `registry_manifest/server.json` | ✅ 작성 (placeholder 2개 교체 필요) |
| npx 브리지 (stdio↔HTTP, Node 18+, 의존성 0) | `registry_manifest/npx_bridge/{package.json,index.js}` | ⚠️ 코드 작성 완료, node 없는 환경이라 실행 검증 못 함 |
| 설치 스니펫 — `claude mcp add` 한 줄 · JSON · **Cursor 딥링크** · `SKILL.md` | `registry_manifest/install/*` | ✅ 작성 |

### ④ 자동화 테스트 & 실측 — `tests/test_mvp.py`

- **53개 통합 테스트 전부 통과** (스키마 13 · 콜드스타트 8 · Pull 8 · MCP 11 · 토큰 실측 1 · 배포 패키징 3 · configure_domain 5 · G2B 스캐폴딩 4).
- HTML 대비 마크다운/MCP 토큰 절감률 실측 (tiktoken `cl100k_base`):

| 카테고리 | HTML | .md | 절감 | MCP compare | 절감 |
|---|---:|---:|---:|---:|---:|
| circuit-breaker | 10,053 | 3,565 | −64.5% | 1,204 | −88.0% |
| cable | 9,302 | 3,232 | −65.3% | 1,372 | −85.3% |
| distribution-panel | 6,048 | 1,961 | −67.6% | 1,052 | −82.6% |
| smps | 7,725 | 2,759 | −64.3% | 1,208 | −84.4% |
| terminal-block | 6,477 | 2,153 | −66.8% | 1,246 | −80.8% |
| gov-support | 8,181 | 3,620 | −55.8% | 1,365 | −83.3% |
| **합계/평균** | **47,786** | **17,290** | **−63.8%** | — | **−84.4%** |

개별 품목 페이지(45개): 마크다운이 HTML 대비 평균 30.4% (24.8~44.3%) → −56~−75%.

---

## 3. 프로젝트 구조

```
ai-hub-mvp/
├─ README.md · test_report.md
├─ schema.py            # 3계층 표준 스키마 v0.1 (Pydantic): Identity·NormalizedAttributes·PriceOffer·PriceSummary·ProvenanceAndTrust·Item·ItemDB·null_reason
├─ categories.py        # 카테고리 6종 레지스트리 (질의형 제목·설명·키워드·신선도 기준·컬럼)
├─ normalizer.py        # 규격 파서·단위 정규화·정규 ID·오퍼 병합·VAT 환산·가격 요약·신선도·null_reason
├─ collector.py         # 실측 수집기 (httpx+BeautifulSoup, 36 페이지, data/cache 스냅샷, --offline)
├─ render.py            # SSR HTML(Jinja2)·마크다운 미러·JSON-LD
├─ server.py            # FastAPI: /compare /item /mcp /robots.txt /sitemap.xml /llms.txt /.well-known/mcp.json /data/* · 요청 로거
├─ mcp_tools.py         # MCP 툴 4종 + JSON-RPC 2.0 처리 + 서버 카드
├─ templates/           # base.html · index.html · compare.html · item.html
├─ Dockerfile · .dockerignore · render.yaml · requirements.txt   # 컨테이너·Render 무료 배포 (PORT 환경변수 1커맨드 기동)
├─ configure_domain.py  # 도메인·GitHub 계정 placeholder 일괄 치환(dry-run/--apply/--check) — domain_config.json 에 적용 기록
├─ indexnow_ping.py · indexnow.json   # IndexNow dry-run/라이브 제출 + 소유확인 키
├─ registry_manifest/   # server.json · install/(스니펫·Cursor 딥링크·SKILL.md) · npx_bridge/
├─ data/
│   ├─ items.json           # 정규화 DB (45 항목, schema v0.1)
│   ├─ raw_records.json     # 수집 평면 레코드 (49)
│   ├─ collection_log.json  # 36 요청 결과 + 차단/제외 10건
│   ├─ indexnow_payload_preview.json
│   └─ cache/               # 원문 HTML 스냅샷 + .meta.json(sha256·retrieved_at)
├─ logs/requests.jsonl      # 요청 로그 (UA·경로·ms·MCP method/tool)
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
| IndexNow `--live` | 도메인·키 파일 배포 전이라 미실행 (dry-run + self-test 9/9 통과) |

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
- [ ] `curl -s https://<도메인>/sitemap.xml` — 104 URL(compare/item HTML·.md) 확인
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

- `server.py` 의 `logs/requests.jsonl` 은 프라이버시 최소화를 위해 UA·경로·ms·MCP method/tool 만 기록(요청 본문·IP 미기록).
- `data/cache/` 에 원문 HTML 스냅샷(약 9MB)과 sha256 메타를 보관 — 수집 시점 재현·감사용. `collector.py --offline` 으로 네트워크 없이 DB 재구성 가능.
- `tests/results.json`: 마지막 테스트 실행의 토큰 계측 원본.
- 이 MVP 는 전략서(`handoffs/🌐-ai-마크다운-표준화-유통허브-전략-분석/마크다운_유통허브_전략.md`)의 1순위 첫 쐐기(한국 전기·배전자재 + 공공조달·지원사업)를 실행한 **v0.1** 이며, 유료 결제·도메인·클라우드 배포는 포함하지 않습니다.
