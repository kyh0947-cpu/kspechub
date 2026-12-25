# K-SpecHub 설치 스니펫 (복사해 붙여넣기)

> 도메인 연결 전 로컬 확인용 기본 주소는 `http://127.0.0.1:8000/mcp` 입니다.
> 아래 스니펫의 원격 주소 `https://kspechub-5usd.onrender.com/mcp` 는 Render 실배포 엔드포인트입니다. 도메인이 바뀌면 `python3 configure_domain.py --domain <도메인> --github-user <계정> --apply` 로 일괄 치환하세요.

## 1) Claude Code — 한 줄

```bash
claude mcp add --transport http kspechub https://kspechub-5usd.onrender.com/mcp
```

로컬 서버로 먼저 확인할 때:

```bash
claude mcp add --transport http kspechub http://127.0.0.1:8000/mcp
```

## 2) Claude Desktop / Cursor / VS Code / Gemini CLI / ChatGPT(커스텀 MCP) — JSON

`mcp_config.json` 과 같은 내용:

```json
{
  "mcpServers": {
    "kspechub": {
      "type": "http",
      "url": "https://kspechub-5usd.onrender.com/mcp"
    }
  }
}
```

- Claude Desktop: **Customize > Connectors > + Add > Add custom connector** 에 URL 붙여넣기 (무료 플랜은 커스텀 1개).
- Cursor: Settings > MCP > Add new MCP Server 에서 위 JSON 사용, 또는 아래 1클릭 딥링크.
- VS Code: `.vscode/mcp.json` (또는 사용자 설정)에 `"servers": {"kspechub": {"type": "http", "url": "..."}}`.
- ChatGPT: **Plugins > + > Add custom MCP server** (Business/Enterprise 워크스페이스)에 URL 입력.

## 3) Cursor 1클릭 딥링크

`cursor_deeplink.txt` 의 한 줄을 브라우저에 붙여넣기:

```
cursor://anysphere.cursor-deeplink/mcp/install?name=kspechub&config=eyJtY3BTZXJ2ZXJzIjp7ImtzcGVjaHViIjp7InR5cGUiOiJodHRwIiwidXJsIjoiaHR0cHM6Ly9tY3Aua3NwZWNodWIua3IvbWNwIn19fQ==
```

## 4) npx (stdio 브리지) — npm 배포 후

```bash
npx -y kspechub-mcp
# 원격 주소를 바꾸려면:
KSPEC_HUB_URL=http://127.0.0.1:8000/mcp npx -y kspechub-mcp
```

`registry_manifest/npx_bridge/` 를 `npm publish` 한 뒤 동작합니다. (현재 이 환경에는 node/npm 이 없어 브리지는 코드 리뷰만 완료·실행 검증은 못 함)

## 5) 문서 메타 프롬프트 — 에이전트가 읽고 바로 호출

```bash
curl -s https://kspechub-5usd.onrender.com/llms.txt
# 또는 서버 카드
curl -s https://kspechub-5usd.onrender.com/.well-known/mcp.json
```

## 6) 첫 데모 호출 3개

```bash
# (a) 차단기 20A 검색
curl -s -X POST https://kspechub-5usd.onrender.com/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search_specs","arguments":{"query":"차단기 20A","category":"circuit-breaker","limit":5}}}'

# (b) 3개 품목 나란히 비교
curl -s -X POST https://kspechub-5usd.onrender.com/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"compare_items","arguments":{"item_ids":["kspec:kr:breaker:jinhung-jeb-e2s-20a-2p","kspec:kr:breaker:seoul-sanjeon-seh-32-20a-2p","kspec:kr:breaker:ls-electric-bs32d-20a-2p"]}}}'

# (c) 견적 요청서 초안 (전송 안 함)
curl -s -X POST https://kspechub-5usd.onrender.com/mcp -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"prepare_rfq","arguments":{"item_id":"kspec:kr:breaker:jinhung-jeb-e2s-20a-2p","quantity":200,"delivery_area":"경기 성남시"}}}'
```
