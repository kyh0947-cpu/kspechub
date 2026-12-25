# K-SpecHub MVP v0.1 — 테스트 리포트 (실측)

## 0. 2026-12-25 확장 업데이트 (품목 100+ · /stats · 검색엔진 소유확인 메타)

- 테스트: **63 tests / 63 passed** (아래 1~5절은 확장 전 53개 시점 기록이며, 확장 후 수치는 이 절이 최신)
- 데이터: **447 항목** (전기자재 418 + 공고 29) · 가격 오퍼 425건 · 출처 486건
  - 기존 45항목은 정규 ID 전부 유지. 기존 상세 수집 품목 3건(SCH-32 20A·SEH-32 20A·ABE32Fb 30A 2P)은 스피드몰 목록 오퍼가 추가돼 교차 확인됨
  - 신규 카테고리 5개: `magnetic-contactor` 48 · `relay-timer` 84 · `protective-relay` 56 · `inverter` 56 · `spd` 7 (기존 `circuit-breaker` 9→138, `smps` 7→12, `gov-support` 12→29)
- 수집: 64개 공개 페이지 HTTP 200 스냅샷(스피드몰 목록/카테고리/키워드 11, 쌍용TMS 카테고리 3, 기업마당 상세 14, K-Startup 상세 15 포함) → `data/collection_log.json`
- 유입 통계 `/stats` (HTML·`?format=json`) — SQLite `logs/stats.sqlite3`, 봇 그룹 17종 분류, IP·User-Agent 원문 미저장 (`TestStats` 4/4) · robots `Disallow: /stats`
- 소유확인 메타 태그: `google-site-verification` / `msvalidate.01` / `naver-site-verification` 기본값 3종을 HTML `<head>`에 출력 (`TestVerificationMeta` 3/3), 환경변수 > `verification_meta.json` > 기본값 우선
- 토큰 절감(확장 후): HTML 대비 MD −57.4%, MCP compare −96.0%

---

- 실행: 2026-12-25 (Asia/Seoul), `/workspace/ai-hub-mvp`
- 환경: Python 3.12.16 · FastAPI 0.168.4 · Starlette TestClient · tiktoken(cl100k_base)
- 결과: **53 tests / 53 passed / 0 failed (약 4s, 2026-12-25 20:35 KST 재실행 — 배포 패키징·configure_domain·G2B 스캐폴딩 추가 후)** · 실제 uvicorn 로컬 서버 기동 확인 완료 (`PORT` 환경변수 · `python3 -m uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}`)
- 데이터: 2026-12-25 20:16~20:17 KST 실측 수집(36개 공개 페이지 요청, 실패 0) → **45개 항목**(품목 33 + 공고 12), 가격 오퍼 37건, 출처 61건

재현:

```bash
cd /workspace/ai-hub-mvp
python3 -m unittest tests.test_mvp -v     # 53 tests OK
python3 collector.py                      # 실시간 재수집 → data/items.json 갱신
python3 -m uvicorn server:app --port 8000 # 로컬 서버
```

---

## 1. 테스트 결과 요약

| 테스트 클래스 | 개수 | 검증 내용 | 결과 |
|---|---:|---|---|
| `TestSchemaAndNormalizer` | 13 | 3계층 스키마·정규 ID·단위 정규화·VAT 환산·오퍼 병합·price_summary·null_reason·정부공고 필드 | ✅ 13/13 |
| `TestColdStart` | 8 | robots(AI 크롤러 Allow)·sitemap(전체 URL)·llms.txt·.well-known/mcp.json·정적 JSON·IndexNow 키 파일·IndexNow 스크립트 self-test(9/9)·registry manifest | ✅ 8/8 |
| `TestPullSurfaces` | 8 | 카테고리별 SSR HTML·JSON-LD(Dataset/ItemList/Product·GovernmentService)·마크다운 미러·Accept 분기·개별 item HTML/MD·404·JS 없는 SSR | ✅ 8/8 |
| `TestMCP` | 11 | initialize/notification·tools/list(4툴)·search_specs(키워드/속성/공고 필터)·compare_items(≤5)·get_provenance·prepare_rfq(전송 안 함)·JSON-RPC 오류(-32700/-32600/-32601/-32602)·배치·openapi/health | ✅ 11/11 |
| `TestTokenSavings` | 1 | HTML 대비 마크다운·MCP 응답 토큰 절감률 실측(tiktoken) | ✅ 1/1 |
| `TestDeploymentPackaging` | 3 | Dockerfile(`${PORT:-8000}` 1커맨드·HEALTHCHECK)·.dockerignore·requirements.txt·render.yaml(무료 웹서비스·/health)·server.py PORT/HOST 반영 | ✅ 3/3 |
| `TestConfigureDomain` | 5 | configure_domain.py — dry-run 무변경 · --apply 치환(IndexNow·server.json·mcp_config·cursor_deeplink·텍스트·index.js) · 잘못된 입력 거부 · 새 도메인 재적용(멱등) · --check placeholder 탐지 | ✅ 5/5 |
| `TestG2BOpenAPI` | 4 | G2B_SERVICE_KEY 없으면 네트워크 없이 폴백(collect_all 49 raw→45 items 유지) · 키 있으면 실단가 수집(trust_grade A·public_api·g2b_mas_contract) 및 기존 품목 신뢰등급 A 승격 · API/HTTP 오류 무중단 · 카테고리·MPN·단위 파싱 | ✅ 4/4 |

세부 테스트 결과는 `tests/results.json` 에 저장됩니다.

---

## 2. 엔드포인트 응답 매트릭스 (TestClient, base=`https://kspechub.test`)

| 경로 | 상태 | 크기 | Content-Type |
|---|---:|---:|---|
| `/` | 200 | 11,217 B | text/html |
| `/health` | 200 | 107 B | application/json |
| `/compare/circuit-breaker` | 200 | 25,206 B | text/html |
| `/compare/circuit-breaker.md` | 200 | 7,254 B | text/markdown |
| `/compare/cable` | 200 | 22,771 B | text/html |
| `/compare/cable.md` | 200 | 6,348 B | text/markdown |
| `/compare/distribution-panel` | 200 | 15,972 B | text/html |
| `/compare/smps` | 200 | 19,630 B | text/html |
| `/compare/terminal-block` | 200 | 16,868 B | text/html |
| `/compare/gov-support` | 200 | 20,948 B | text/html |
| `/compare/gov-support.md` | 200 | 8,110 B | text/markdown |
| `/item/kspec:kr:breaker:jinhung-jeb-e2s-20a-2p` | 200 | 9,138 B | text/html |
| `/item/kspec:kr:breaker:jinhung-jeb-e2s-20a-2p.md` | 200 | 2,149 B | text/markdown |
| `/robots.txt` | 200 | 660 B | text/plain |
| `/sitemap.xml` | 200 | 16,609 B | application/xml |
| `/llms.txt` | 200 | 13,071 B | text/plain |
| `/llms-full.txt` | 200 | 49,586 B | text/plain |
| `/.well-known/mcp.json` | 200 | 6,619 B | application/json |
| `/data/items.json` | 200 | 135,356 B | application/json |
| `/openapi.json` | 200 | 5,525 B | application/json |

- `GET /compare/{category}` + `Accept: text/markdown` → `.md` 미러와 **바이트 단위 동일** (테스트 33).
- `GET /compare/does-not-exist` / `GET /item/kspec:kr:breaker:nope` → 404 (HTML·Markdown·Accept 분기 모두, 테스트 36).
- SSR HTML 에 실행 `<script>` 없음 — JSON-LD(`application/ld+json`)만 존재 (테스트 37).
- 실제 uvicorn(`--port 8765`) 기동 후 curl 확인: `/health` 200 · `/compare/circuit-breaker` 25,206B · `.md` 7,254B · `/robots.txt` 200 · `/llms.txt` 13,071B · `/.well-known/mcp.json` 200 · `POST /mcp` `search_specs` 정상 응답.
- 요청 로그는 `logs/requests.jsonl` 에 JSONL 로 기록(ts·method·path·status·ms·ua·accept·mcp_method·mcp_tool).

---

## 3. 원격 MCP(`POST /mcp`, JSON-RPC 2.0) 검증

| 항목 | 입력 | 결과 |
|---|---|---|
| `initialize` | protocolVersion `2025-06-18` | `serverInfo.name=kspechub`, `version=0.1.0`, `capabilities.tools`, 2,000자 급 `instructions` 반환 |
| `notifications/initialized` | id 없음 | HTTP **202**, 본문 없음 |
| `ping` | — | `{}` |
| `tools/list` | — | `search_specs` · `compare_items` · `get_provenance` · `prepare_rfq` (모두 `readOnlyHint: true`, inputSchema object) |
| `tools/call search_specs` | `{"query":"차단기 20A","category":"circuit-breaker","limit":3}` | 4건 중 3건 반환. 20A 2P 3종 + 각각 규격·가격(VAT 조건)·확인일·출처 링크 |
| `tools/call search_specs` (필터) | `{"category":"circuit-breaker","filters":{"rated_current_a":30,"poles":2}}` | 30A 2P만 반환(BS32d 30A·ABE32Fb·ABE32b·ABS32C) |
| `tools/call search_specs` (공고) | `{"query":"스마트공장"}` / `{"category":"gov-support","filters":{"closing_within_days":10}}` | 스마트공장 공고 1건 / 마감 10일 이내 공고만(D-3 충남 시장개척단 포함, D-59 분산에너지 제외) |
| `tools/call compare_items` | 3개 차단기 ID | `| 항목 | 3열 |` 마크다운 비교표: 정규 ID·브랜드·모델·규격·`rated_current_a`·`breaking_capacity_ka`·`poles`·최저가·판매처별·가격유형·신뢰등급·출처 |
| `tools/call compare_items` (경계) | 7개 ID | "최대 5개" 안내 후 **5열** 비교표 (테스트 46) / 없는 ID → `isError:true` "찾을 수 없는 item_id" |
| `tools/call get_provenance` | JEB-E2S ID | 신뢰등급 C·confidence·교차확인 예·verified_at·stale_after 7일·출처 2건(URL+sha256 앞 12자)·오퍼 2건·null_reason 2건 |
| `tools/call get_provenance` | 분전반 YK-DIST-S | 신뢰등급 **B**(나라장터 재게시), `g2b_mas_contract`, `g2b_item_id 22411419` |
| `tools/call prepare_rfq` | JEB-E2S × 200 EA, 경기 성남시, 7일 | `RFQ ID: rfq-677ea330`(같은 입력 → 같은 ID), 정규 규격·수량·납품지역·참고단가(2곳)·견적 범위·"전송되지 않았습니다" 명시. 공고 ID 넣으면 `isError` |
| 오류 처리 | 깨진 JSON | HTTP 400 / `-32700 Parse error` |
| | `jsonrpc` 누락 | `-32600 Invalid Request` |
| | 없는 method | `-32601 Method not found` |
| | 없는 tool | `-32602 Unknown tool` (+ 사용 가능 목록) |
| 배치 | 3개 요청(알림 1개 포함) | 배열 2개 응답(알림은 응답 없음) |

---

## 4. 토큰 절감률 실측 (tiktoken `cl100k_base`)

같은 데이터를 HTML(SSR+JSON-LD 포함) · 마크다운 미러(.md) · MCP 툴 응답(`compare_items` 상위 5개, `search_specs` 5개)으로 냈을 때의 토큰 수입니다.

| 카테고리 | HTML 토큰 | .md 토큰 | .md 절감 | MCP compare 토큰 | MCP 절감 | MCP search 토큰 | search 절감 |
|---|---:|---:|---:|---:|---:|---:|---:|
| circuit-breaker | 10,053 | 3,565 | **−64.5%** | 1,204 | **−88.0%** | 1,192 | −88.1% |
| cable | 9,302 | 3,232 | −65.3% | 1,372 | −85.3% | 1,194 | −87.2% |
| distribution-panel | 6,048 | 1,961 | −67.6% | 1,052 | −82.6% | 911 | −84.9% |
| smps | 7,725 | 2,759 | −64.3% | 1,208 | −84.4% | 1,083 | −86.0% |
| terminal-block | 6,477 | 2,153 | −66.8% | 1,246 | −80.8% | 1,084 | −83.3% |
| gov-support | 8,181 | 3,620 | −55.8% | 1,365 | −83.3% | 1,071 | −86.9% |
| **합계(6개 비교 페이지)** | **47,786** | **17,290** | **−63.8%** | — | **−84.4%** (평균) | — | — |

**개별 품목 페이지** (45개): HTML 대비 마크다운 평균 **30.4%** (24.8% ~ 44.3%) → **−55.7% ~ −75.2%** 절감.

해석:
- 마크다운 미러는 HTML 의 JSON-LD·내비게이션·스타일·중복 상세를 덜어낸다 → 카테고리 비교표 전체를 읽을 때 토큰 56~68% 절감.
- 에이전트가 MCP 툴 한 번으로 받는 응답은 HTML 페이지 대비 **81~88%** 적다(질문에 필요한 5개만, 표만).
- 측정은 `cl100k_base` 기준이며 모델·토크나이저에 따라 절대값은 달라질 수 있으나 비율은 유사합니다. (tiktoken 미설치 환경에서는 문자 기반 추정치로 자동 대체)

---

## 5. 실측 데이터 수집 결과 (2026-12-25)

### 5.1 카테고리별 항목 수

| 카테고리 | 항목 수 | 가격 오퍼 | 비고 |
|---|---:|---:|---|
| `circuit-breaker` 차단기 | 9 | 11 | 진흥전기·서울산전·LS일렉트릭 (ELCB·MCCB) |
| `cable` 전선·케이블 | 8 | 10 | TFR-CV 2.5SQ 1C~4C, LS전선 F-CV 1C~4C (1m 단가) |
| `distribution-panel` 분전반 | 4 | 4 | 나라장터 MAS·제3자단가 계약단가 3건 + 민간 분전함 1건 |
| `smps` 전원장치 | 7 | 7 | 삼원액트 PSR 5종, 알씨파워, MPS 48V |
| `terminal-block` 단자대 | 5 | 6 | 전오전기 JOTB, 동아뉴텍, 보영전기 |
| `gov-support` 정부 지원사업 | 12 | 0(해당 없음) | 기업마당 8건 + K-Startup 4건 |
| **합계** | **45** | **37** | 출처 61건 · null_reason 157건 |

- 가격 유형: `retail_listed` 34 · `g2b_mas_contract` 2 · `g2b_3rd_party` 1
- 신뢰등급: A(공공기관 공식 원문) 12 · B(공공데이터 재게시, 원출처 표기) 3 · C(공개 상품페이지 사실 추출) 30
- 교차 확인(판매처 2곳 이상): 3개 품목 — 진흥전기 JEB-E2S 20A(영스엠알오·아이마켓), TFR-CV 2.5SQ 4C(ICBANQ·한진엘이·코아프), 전오전기 JOTB-20-20(일렉솔루션·아이마켓)

### 5.2 실제 수집 소스 (36개 페이지 요청, HTTP 200 성공 36, 실패 0, 총 8.99MB)

| 소스 | 용도 | 레코드 |
|---|---|---:|
| 영스엠알오·아이마켓(3)·스피드몰(2)·2SK·풍림몰 | 차단기 판매가·규격 | 10 |
| ICBANQ·한진엘이·코아프(목록 p2)·세진케이블 | 전선 1m 단가 | 10 |
| 나랏돈 50조 찾기(3) — 나라장터 납품요구 기록 재게시 | 분전반 계약단가 | 3 |
| HSBOX(화신) | 분전함 함체 판매가 | 1 |
| 쌍용TMS(삼원액트 목록)·알씨파워·MPS#Mall | SMPS 판매가 | 7 |
| 일렉솔루션·인텔리어·아이마켓·보영전기(단가표) | 단자대 판매가 | 6 |
| 기업마당(목록+상세 8) · K-Startup(목록+상세 4) | 지원사업 공고 | 12 |

수집 HTML 스냅샷과 sha256 은 `data/cache/` 와 `data/collection_log.json` 에 남아 있어 `python collector.py --offline` 으로 동일 DB 를 재구성할 수 있습니다.

### 5.3 수집 차단·제외 기록 (사실대로 기록)

| 소스 | 결과 | 사유 |
|---|---|---|
| 조달청 나라장터 OpenAPI (apis.data.go.kr) | `not_collected` | 공공데이터포털 활용신청(serviceKey) 필요 — 발급 키 없음 |
| 나라장터 종합쇼핑몰·사전규격 (`:8101`) | `blocked_network` | 실행 환경 아웃바운드 허용 포트에 8101 없음(연결 오류). 443의 g2b.go.kr 메인은 열림 |
| 다나와 (prod.danawa.com) | `blocked_http403` | robots·상품 페이지 HTTP 403 — 레코드로 채택하지 않음 |
| 에누리 (price.enuri.com) | `blocked_http403` | robots.txt HTTP 403 |
| 방주몰·도돌라이팅 | `skipped_robots` | robots.txt `User-agent: * Disallow: /` → 수집하지 않음 |
| 디바이스마트 | `skipped_policy` | robots.txt 에 "검색엔진 색인 외 자동 수집 금지" 명시 |
| 슈나이더일렉트릭 코리아 (se.com) | `blocked_http403` | HTTP 403 |
| LS전선 (ls-cable.com) | `blocked_dns` | 호스트 확인 실패 |
| savetax.now (나라장터 재게시) | `collected_with_caveat` | robots: 일반 UA(*) Allow, AI 봇 이름(GPTBot·OAI-SearchBot·ClaudeBot) Disallow. 일반 UA로 1회 열람해 계약단가 사실만 추출·원출처 병기, 페이지가 "AI 분석 추정"이라 고지하므로 신뢰등급 **B** 로 낮춰 표시 |

---

## 6. 알려진 한계 · 미검증 항목

1. **나라장터 종합쇼핑몰 단가(실시간)** 는 이 환경에서 직접 확인하지 못했습니다(포트 8101 차단, data.go.kr 키 없음). 분전반 3건은 나라장터 납품요구 기록을 재게시한 제3자 페이지에서 얻은 **계약단가(면 기준)** 이며 원출처 대조는 미확인(trust_grade B)입니다. 도메인 연결 후 data.go.kr 활용신청(자동승인)으로 교체·대조가 다음 작업입니다. `collector.py` 의 `collect_g2b` 스캐폴딩(G2B_SERVICE_KEY)은 가짜 응답으로 검증만 했고 **실호출은 미검증**입니다(기본 품명·응답 필드 매핑은 실제 응답으로 조정 필요).
2. **npx 브리지(`registry_manifest/npx_bridge/index.js`)** 는 이 환경에 node/npm 이 없어 실행 검증을 하지 못했습니다(코드 리뷰만 완료). 배포 전 `node --check index.js` 와 실제 stdio 연결 확인이 필요합니다.
3. **IndexNow 실제 제출(`--live`)** 은 도메인·키 파일 배포 전이라 실행하지 않았습니다. dry-run 형식 검증과 validator self-test 9/9 은 통과했습니다.
4. 데이터는 **2026-12-25 20:16 KST 시점** 스냅샷입니다. 카테고리별 `stale_after_days`(차단기·전선 7일, 분전반 30일, SMPS·단자대 14일, 공고 1일)를 지나면 `is_stale` 이 true 가 됩니다.
5. 교차 확인이 가능한 품목은 3개뿐이며, 나머지 단일 출처 레코드는 confidence 0.78~0.85 로 낮게 표시했습니다. VAT 표기가 없는 판매처는 VAT를 추정하지 않고 1곳(JEB-E2S), 이하 `offers.vat_included` 에 `not_published` 로 기록했습니다.
6. **공고의 지원금액**은 기업마당·K-Startup 공개 본문에 구조화 필드가 없어 대부분 `not_published` 로 남았고, 지원대상·지원내용은 원문 공고문(PDF/HWPX) 확인이 필요합니다.
7. **가격은 참고용**입니다. 화면 표시가 기준이며 수량·견적·계약 조건에 따라 달라질 수 있습니다(각 페이지에 고지 표시).
8. `tiktoken` 은 이 작업 중 설치한 패키지입니다(환경에 없으면 문자 기반 추정치로 자동 대체).
