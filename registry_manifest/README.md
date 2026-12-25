# registry_manifest — MCP 레지스트리·설치 제출 패키지

Render 실배포(`https://kspechub-5usd.onrender.com`) 기준으로 도메인·GitHub 계정(`kyh0947-cpu`)이 반영된 제출용 파일들입니다(`python3 configure_domain.py --check` 17/17 통과).
도메인이나 계정이 바뀌면 `python3 configure_domain.py --domain <도메인> --github-user <계정> --apply` 로 일괄 치환·검증하세요.

| 파일 | 용도 |
|---|---|
| `server.json` | Official MCP Registry (`registry.modelcontextprotocol.io`) 제출용 서버 매니페스트 — `remotes` 에 Streamable HTTP 엔드포인트 |
| `install/install_snippets.md` | Claude Code 한 줄, JSON 설정, npx, 메타 프롬프트 등 설치 스니펫 모음 |
| `install/mcp_config.json` | Claude Desktop / Cursor / VS Code 용 `mcpServers` JSON |
| `install/cursor_deeplink.txt` | Cursor 1클릭 설치 딥링크 (`cursor://…?config=<base64>`) |
| `install/SKILL.md` | 에이전트 스킬 파일 — 언제·어떻게 이 MCP 툴을 쓰는지, 인용 규칙 |
| `npx_bridge/` | `npx -y kspechub-mcp` 용 stdio↔HTTP 경량 브리지 (Node 18+, 의존성 0) |

## 제출 순서(도메인 연결 후)

1. GitHub 공개 레포 생성 → 이 프로젝트 push(또는 `registry_manifest/`만이라도) → `server.json` 의 `name`·`repository.url` 수정.
2. Official MCP Registry: `mcp-publisher login github` → `mcp-publisher publish` (server.json 을 레포 루트 또는 지정 경로에 둠).
3. Glama: 공개 GitHub 레포 + 매니페스트가 있으면 자동 인덱스(3~7일).
4. mcp.so · MCP Market: 수동 제출(각 2분) — 엔드포인트 URL `https://kspechub-5usd.onrender.com/mcp` 와 설명 복사.
5. npm 배포(선택): `cd registry_manifest/npx_bridge && npm publish` → `npx -y kspechub-mcp` 활성화.
6. Claude Connectors Community · 카카오 PlayMCP: 각 콘솔에서 심사 제출 (PlayMCP 는 원격 Streamable HTTP + 툴 3~10개 권장 → 우리 툴 4개 fitness 양호).

## 주의

- Smithery 호스팅은 2026-10-31 종료됐으므로 의존하지 않습니다. **자체 도메인의 원격 MCP가 정본**입니다.
- 이 환경에는 node/npm 이 없어 `npx_bridge/index.js` 는 실행 검증을 못 했습니다(코드 리뷰만 완료). 배포 전 `node --check index.js` 로 문법 확인을 권장합니다.
