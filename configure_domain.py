#!/usr/bin/env python3
"""K-SpecHub 도메인·GitHub 계정 일괄 설정 CLI.

도메인과 GitHub 계정이 정해졌을 때 placeholder 를 한 번에 실제 값으로 치환하고 검증한다.

치환 대상
---------
- indexnow.json                                  host · key_location
- registry_manifest/server.json                  name · repository.url · remotes[0].url
- registry_manifest/install/mcp_config.json     mcpServers.kspechub.url
- registry_manifest/install/cursor_deeplink.txt  mcp_config.json 기준 base64 재생성
- registry_manifest/install/install_snippets.md  https://mcp.kspechub.kr → 실제 도메인
- registry_manifest/install/SKILL.md             https://mcp.kspechub.kr → 실제 도메인
- registry_manifest/README.md                    https://mcp.kspechub.kr → 실제 도메인
- registry_manifest/npx_bridge/index.js          기본 KSPEC_HUB_URL
- domain_config.json (적용 기록 — 재실행 시 이전 도메인도 새 도메인으로 치환)

사용법
------
    python3 configure_domain.py --domain mcp.kspechub.kr --github-user my-gh        # DRY-RUN(기본): 변경 예정만 출력
    python3 configure_domain.py --domain mcp.kspechub.kr --github-user my-gh --apply  # 실제 파일 쓰기
    python3 configure_domain.py --check                                              # 현재 설정 검증
    python3 configure_domain.py --domain mcp.kspechub.kr --github-user my-gh --check   # 지정 값과 일치하는지 검증
    python3 configure_domain.py --domain ... --github-user ... --root /tmp/copy --apply # 다른 루트에 적용(테스트용)

종료 코드: 0 = 성공/검증 통과, 1 = 검증 실패 또는 입력 오류
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
STATE_FILE = "domain_config.json"

# 도메인 placeholder(둘 다 실제 값으로 치환 대상)
PLACEHOLDER_DOMAINS = ("mcp.kspechub.kr", "mcp.kspechub.example")
PLACEHOLDER_GITHUB = "YOUR_GITHUB_USER"
DEFAULT_REPO = "kspechub"
MCP_NAME = "kspechub"
CURSOR_PREFIX = "cursor://anysphere.cursor-deeplink/mcp/install?name=kspechub&config="

# 텍스트(host·GitHub 계정 문자열 치환) 대상 — 프로젝트 루트 기준 상대 경로
TEXT_FILES = (
    "registry_manifest/install/install_snippets.md",
    "registry_manifest/install/SKILL.md",
    "registry_manifest/README.md",
    "registry_manifest/npx_bridge/index.js",
)
# placeholder 잔존 검사 대상(JSON 포함)
CONFIG_FILES = (
    "indexnow.json",
    "registry_manifest/server.json",
    "registry_manifest/install/mcp_config.json",
    "registry_manifest/install/cursor_deeplink.txt",
) + TEXT_FILES

HOST_RE = re.compile(r"^(?=.{4,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))+$")
GITHUB_USER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")


class DomainConfigError(ValueError):
    """입력값 검증 오류."""


# ---------------------------------------------------------------------------
# 입력 검증
# ---------------------------------------------------------------------------

def normalize_domain(raw: str) -> str:
    """'https://MCP.example.kr/' 처럼 들어와도 bare hostname 으로 정규화한다."""
    s = (raw or "").strip()
    if not s:
        raise DomainConfigError("도메인이 비어 있습니다.")
    if "://" in s:
        p = urlparse(s)
        if p.scheme not in ("http", "https"):
            raise DomainConfigError(f"지원하지 않는 scheme: {p.scheme}")
        if p.path not in ("", "/") or p.params or p.query or p.fragment:
            raise DomainConfigError("도메인에는 경로·쿼리·프래그먼트를 넣지 말고 호스트만 주세요(예: mcp.example.kr).")
        s = p.netloc
    s = s.strip().rstrip("/").lower()
    if ":" in s or "/" in s:
        raise DomainConfigError("도메인에는 포트·슬래시를 넣지 마세요(예: mcp.example.kr).")
    if s.startswith("www."):
        # www 도 허용하되 그대로 쓴다(임의로 떼지 않음)
        pass
    if not HOST_RE.match(s):
        raise DomainConfigError(f"올바른 호스트 형식이 아닙니다: {raw!r}")
    return s


def validate_github_user(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("@"):
        s = s[1:]
    if not GITHUB_USER_RE.match(s) or "--" in s:
        raise DomainConfigError(f"올바른 GitHub 사용자명이 아닙니다: {raw!r}")
    return s


def validate_repo(raw: str) -> str:
    s = (raw or "").strip()
    if not REPO_RE.match(s):
        raise DomainConfigError(f"올바른 저장소 이름이 아닙니다: {raw!r}")
    return s


# ---------------------------------------------------------------------------
# 읽기/쓰기 헬퍼
# ---------------------------------------------------------------------------

def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump_json(obj: dict[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def _read_state(root: Path) -> dict[str, Any]:
    p = root / STATE_FILE
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def is_placeholder_domain(domain: str) -> bool:
    """예시/문서용 도메인인지 판별한다(RFC 2606 예약 TLD·예제 도메인 + 이 프로젝트의 placeholder)."""
    d = (domain or "").lower().rstrip(".")
    if d in PLACEHOLDER_DOMAINS:
        return True
    if d.endswith((".example", ".test", ".invalid")):
        return True
    return d in ("example.com", "example.org", "example.net") or d.endswith((".example.com", ".example.org", ".example.net"))


def build_deeplink(mcp_config: dict[str, Any]) -> str:
    raw = json.dumps(mcp_config, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return CURSOR_PREFIX + base64.b64encode(raw).decode("ascii")


def decode_deeplink(deeplink: str) -> dict[str, Any]:
    line = deeplink.strip()
    if not line.startswith(CURSOR_PREFIX):
        raise DomainConfigError("cursor_deeplink.txt 형식이 아닙니다.")
    b64 = line[len(CURSOR_PREFIX):]
    return json.loads(base64.b64decode(b64).decode("utf-8"))


def _hosts_to_replace(root: Path) -> set[str]:
    """placeholder + 이전 적용 도메인 + 현재 파일에 적힌 도메인을 모두 치환 대상으로 모은다."""
    hosts: set[str] = set(PLACEHOLDER_DOMAINS)
    state = _read_state(root)
    if state.get("domain"):
        hosts.add(str(state["domain"]).lower())
    idx = root / "indexnow.json"
    if idx.exists():
        try:
            h = str(_read_json(idx).get("host", "")).strip().lower()
            if h:
                hosts.add(h)
        except json.JSONDecodeError:
            pass
    srv = root / "registry_manifest" / "server.json"
    if srv.exists():
        try:
            remotes = _read_json(srv).get("remotes") or []
            if remotes and isinstance(remotes[0], dict):
                u = urlparse(str(remotes[0].get("url", "")))
                if u.hostname:
                    hosts.add(u.hostname.lower())
        except (json.JSONDecodeError, IndexError):
            pass
    hosts.discard("")
    return hosts


# ---------------------------------------------------------------------------
# 변경 계획 (dry-run / apply 공용)
# ---------------------------------------------------------------------------

def plan_changes(root: Path, domain: str, github_user: str, repo: str = DEFAULT_REPO) -> dict[str, str]:
    """치환 후 파일 내용(상대 경로 → 새 내용)을 계산한다. 디스크에는 쓰지 않는다."""
    root = Path(root)
    domain = normalize_domain(domain)
    github_user = validate_github_user(github_user)
    repo = validate_repo(repo)

    old_hosts = _hosts_to_replace(root)
    base = f"https://{domain}"
    planned: dict[str, str] = {}

    # 1) indexnow.json
    idx_path = root / "indexnow.json"
    idx = _read_json(idx_path)
    key = str(idx.get("key", "")).strip()
    if not KEY_RE.match(key):
        raise DomainConfigError(f"indexnow.json 의 key 가 IndexNow 규칙(8~128자 [A-Za-z0-9-])에 맞지 않습니다: {key!r}")
    idx["host"] = domain
    idx["key_location"] = f"{base}/{key}.txt"
    planned["indexnow.json"] = _dump_json(idx)

    # 2) registry_manifest/server.json
    srv_path = root / "registry_manifest" / "server.json"
    srv = _read_json(srv_path)
    srv["name"] = f"io.github.{github_user}/{repo}"
    srv.setdefault("repository", {})
    srv["repository"]["url"] = f"https://github.com/{github_user}/{repo}"
    srv["repository"].setdefault("source", "github")
    remotes = srv.get("remotes")
    if not isinstance(remotes, list) or not remotes:
        remotes = [{"type": "streamable-http", "url": f"{base}/mcp"}]
        srv["remotes"] = remotes
    remotes[0]["type"] = "streamable-http"
    remotes[0]["url"] = f"{base}/mcp"
    planned["registry_manifest/server.json"] = _dump_json(srv)

    # 3) install/mcp_config.json + 4) cursor_deeplink.txt (재생성)
    cfg_path = root / "registry_manifest" / "install" / "mcp_config.json"
    mcp_cfg = _read_json(cfg_path)
    server_cfg = mcp_cfg.setdefault("mcpServers", {}).setdefault(MCP_NAME, {})
    server_cfg.setdefault("type", "http")
    server_cfg["url"] = f"{base}/mcp"
    planned["registry_manifest/install/mcp_config.json"] = _dump_json(mcp_cfg)
    planned["registry_manifest/install/cursor_deeplink.txt"] = build_deeplink(mcp_cfg) + "\n"

    # 5) 텍스트 파일 — 이전 도메인/placeholder 를 새 도메인·계정으로
    for rel in TEXT_FILES:
        p = root / rel
        text = p.read_text(encoding="utf-8")
        new = text.replace(PLACEHOLDER_GITHUB, github_user)
        for h in sorted(old_hosts, key=len, reverse=True):
            if h and h != domain:
                new = new.replace(h, domain)
        planned[rel] = new

    return planned


def apply_changes(root: Path, planned: dict[str, str], domain: str, github_user: str,
                  repo: str = DEFAULT_REPO) -> list[str]:
    """계획된 내용을 디스크에 쓴다. 실제로 바뀐 파일 목록을 반환."""
    root = Path(root)
    changed: list[str] = []
    for rel, new_text in planned.items():
        p = root / rel
        old_text = p.read_text(encoding="utf-8") if p.exists() else None
        if old_text != new_text:
            _atomic_write(p, new_text)
            changed.append(rel)
    state = {
        "domain": domain,
        "github_user": github_user,
        "repo": repo,
        "mcp_endpoint": f"https://{domain}/mcp",
        "applied_at": datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds"),
    }
    state_path = root / STATE_FILE
    new_state = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    if not state_path.exists() or state_path.read_text(encoding="utf-8") != new_state:
        _atomic_write(state_path, new_state)
        changed.append(STATE_FILE)
    return changed


# ---------------------------------------------------------------------------
# 검증
# ---------------------------------------------------------------------------

def _infer_current(root: Path) -> dict[str, str | None]:
    """현재 파일에 적힌 도메인·GitHub 계정을 추정한다."""
    root = Path(root)
    domain: str | None = None
    github: str | None = None
    repo: str | None = None
    idx_p = root / "indexnow.json"
    if idx_p.exists():
        try:
            domain = str(_read_json(idx_p).get("host", "")).strip().lower() or None
        except json.JSONDecodeError:
            domain = None
    srv_p = root / "registry_manifest" / "server.json"
    if srv_p.exists():
        try:
            srv = _read_json(srv_p)
            name = str(srv.get("name", ""))
            m = re.match(r"^io\.github\.([^/]+)/(.+)$", name)
            if m:
                github, repo = m.group(1), m.group(2)
        except json.JSONDecodeError:
            pass
    state = _read_state(root)
    domain = domain or state.get("domain")
    github = github or state.get("github_user")
    repo = repo or state.get("repo") or DEFAULT_REPO
    return {"domain": domain, "github_user": github, "repo": repo}


def check_config(root: Path | None = None, domain: str | None = None,
                 github_user: str | None = None, repo: str | None = None) -> list[tuple[bool, str, str]]:
    """설정 상태를 검사해 (통과여부, 항목, 상세) 목록을 반환한다."""
    root = Path(root) if root is not None else ROOT
    inferred = _infer_current(root)
    dom = normalize_domain(domain) if domain else (inferred["domain"] or "")
    gh = validate_github_user(github_user) if github_user else (inferred["github_user"] or "")
    rp = validate_repo(repo) if repo else (inferred["repo"] or DEFAULT_REPO)
    results: list[tuple[bool, str, str]] = []

    def add(ok: bool, name: str, detail: str = "") -> None:
        results.append((bool(ok), name, detail))

    # 1) placeholder 잔존
    leftover: list[str] = []
    for rel in CONFIG_FILES:
        p = root / rel
        if not p.exists():
            leftover.append(f"{rel} (파일 없음)")
            continue
        text = p.read_text(encoding="utf-8")
        hits = [tok for tok in (*PLACEHOLDER_DOMAINS, PLACEHOLDER_GITHUB) if tok in text]
        if hits:
            leftover.append(f"{rel}: {', '.join(sorted(set(hits)))}")
    add(not leftover, "placeholder 잔존 없음",
        "; ".join(leftover) if leftover else "indexnow.json · registry_manifest 전 파일에서 placeholder 제거 확인")

    if not dom:
        add(False, "도메인 확인", "도메인을 알 수 없습니다")
        return results
    if not gh:
        add(False, "GitHub 계정 확인", "GitHub 사용자명을 알 수 없습니다")
        return results

    base = f"https://{dom}"
    placeholder_dom = is_placeholder_domain(dom)
    add(not placeholder_dom, "도메인 실값",
        f"domain={dom}" + (" (아직 예시/placeholder 도메인입니다)" if placeholder_dom else ""))

    # 2) indexnow.json
    try:
        idx = _read_json(root / "indexnow.json")
        key = str(idx.get("key", ""))
        add(idx.get("host") == dom, "indexnow.json host", f"{idx.get('host')!r} == {dom!r}")
        add(idx.get("key_location") == f"{base}/{key}.txt", "indexnow.json key_location",
            f"{idx.get('key_location')!r} == '{base}/{key}.txt'")
        add(bool(KEY_RE.match(key)), "indexnow.json key 형식", f"{len(key)}자, ^[A-Za-z0-9-]{{8,128}}$")
        # indexnow_ping 검증기로 페이로드 형식까지 확인 (네트워크 없음)
        sys.path.insert(0, str(ROOT))
        import indexnow_ping  # noqa: PLC0415

        payload = {"host": idx.get("host", ""), "key": key, "keyLocation": idx.get("key_location", ""),
                   "urlList": [f"{base}/", f"{base}/llms.txt"]}
        errs = indexnow_ping.validate_payload(payload)
        add(not errs, "IndexNow 페이로드 형식", "통과" if not errs else "; ".join(errs[:3]))
    except Exception as e:  # noqa: BLE001
        add(False, "indexnow.json 읽기/검증", repr(e))

    # 3) server.json
    try:
        srv = _read_json(root / "registry_manifest" / "server.json")
        add(srv.get("name") == f"io.github.{gh}/{rp}", "server.json name", f"{srv.get('name')!r}")
        add((srv.get("repository") or {}).get("url") == f"https://github.com/{gh}/{rp}", "server.json repository.url",
            f"{(srv.get('repository') or {}).get('url')!r}")
        remotes = srv.get("remotes") or []
        ok_remote = bool(remotes) and remotes[0].get("type") == "streamable-http" and remotes[0].get("url") == f"{base}/mcp"
        add(ok_remote, "server.json remotes[0]", f"{remotes[0] if remotes else None}")
        add(bool(srv.get("version")), "server.json version", str(srv.get("version")))
    except Exception as e:  # noqa: BLE001
        add(False, "server.json 읽기/검증", repr(e))

    # 4) mcp_config.json
    try:
        cfg = _read_json(root / "registry_manifest" / "install" / "mcp_config.json")
        url = ((cfg.get("mcpServers") or {}).get(MCP_NAME) or {}).get("url")
        add(url == f"{base}/mcp", "mcp_config.json url", f"{url!r}")
    except Exception as e:  # noqa: BLE001
        cfg = None
        add(False, "mcp_config.json 읽기/검증", repr(e))

    # 5) cursor deeplink = mcp_config.json 의 base64
    try:
        dl = (root / "registry_manifest" / "install" / "cursor_deeplink.txt").read_text(encoding="utf-8")
        decoded = decode_deeplink(dl)
        add(decoded == cfg, "cursor_deeplink ↔ mcp_config.json 일치",
            f"url={((decoded.get('mcpServers') or {}).get(MCP_NAME) or {}).get('url')!r}")
    except Exception as e:  # noqa: BLE001
        add(False, "cursor_deeplink 검증", repr(e))

    # 6) 텍스트 파일에 실제 엔드포인트 반영
    for rel in TEXT_FILES:
        p = root / rel
        try:
            text = p.read_text(encoding="utf-8")
            add(f"https://{dom}/mcp" in text, f"{rel} 엔드포인트", f"'{base}/mcp' 포함" if f"https://{dom}/mcp" in text else "미포함")
        except Exception as e:  # noqa: BLE001
            add(False, f"{rel} 읽기", repr(e))

    # 7) 적용 기록
    state = _read_state(root)
    add(state.get("domain") == dom and state.get("github_user") == gh and state.get("repo") == rp,
        "domain_config.json 적용 기록",
        f"domain={state.get('domain')!r}, github_user={state.get('github_user')!r}, repo={state.get('repo')!r}")

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="K-SpecHub 도메인·GitHub 계정 placeholder 일괄 치환/검증")
    ap.add_argument("--domain", help="실제 도메인(호스트만, 예: mcp.kspechub.kr) 또는 https://<도메인>")
    ap.add_argument("--github-user", help="GitHub 사용자명(예: yeongmog)")
    ap.add_argument("--repo", default=DEFAULT_REPO, help=f"GitHub 저장소 이름(기본: {DEFAULT_REPO})")
    ap.add_argument("--apply", action="store_true", help="실제 파일에 쓰기(미지정 시 DRY-RUN)")
    ap.add_argument("--check", action="store_true", help="치환하지 않고 현재 설정만 검증")
    ap.add_argument("--root", default=str(ROOT), help="프로젝트 루트(기본: 이 스크립트 폴더)")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    root = Path(args.root).resolve()

    if args.check:
        try:
            results = check_config(root, args.domain, args.github_user, args.repo if args.repo != DEFAULT_REPO else None)
        except DomainConfigError as e:
            print(f"[FAIL] 입력 오류: {e}")
            return 1
        print("== K-SpecHub 도메인 설정 검증 ==")
        inferred = _infer_current(root)
        print(f"root   : {root}")
        print(f"domain : {inferred['domain']} · github : {inferred['github_user']}")
        failed = 0
        for ok, name, detail in results:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
            failed += 0 if ok else 1
        print(f"\n결과: {len(results) - failed}/{len(results)} 통과" + ("" if failed == 0 else f" · 실패 {failed}건"))
        if failed:
            print("→ 아직 도메인 미설정 상태라면: python3 configure_domain.py --domain <도메인> --github-user <계정> --apply")
        return 0 if failed == 0 else 1

    # 설정(치환) 모드 — domain/github-user 필수(없으면 적용 기록에서 보충)
    state = _read_state(root)
    raw_domain = args.domain or state.get("domain")
    raw_gh = args.github_user or state.get("github_user")
    if not raw_domain or not raw_gh:
        print("[오류] --domain 과 --github-user 가 필요합니다. (예: python3 configure_domain.py --domain mcp.example.kr --github-user my-gh)")
        return 1
    try:
        domain = normalize_domain(raw_domain)
        gh = validate_github_user(raw_gh)
        repo = validate_repo(args.repo)
        planned = plan_changes(root, domain, gh, repo)
    except DomainConfigError as e:
        print(f"[오류] {e}")
        return 1

    # 변경 요약
    mode = "APPLY" if args.apply else "DRY-RUN"
    print(f"== K-SpecHub 도메인 설정 ({mode}) ==")
    print(f"root        : {root}")
    print(f"domain      : {domain}")
    print(f"mcp endpoint: https://{domain}/mcp")
    print(f"github      : io.github.{gh}/{repo}  (https://github.com/{gh}/{repo})")
    print(f"indexnow    : host={domain} · key_location=https://{domain}/<key>.txt")
    print("\n파일별 변경:")
    changed_preview: list[str] = []
    for rel, new_text in planned.items():
        p = root / rel
        old_text = p.read_text(encoding="utf-8") if p.exists() else None
        if old_text == new_text:
            print(f"  = {rel} (변경 없음)")
        else:
            changed_preview.append(rel)
            if old_text is None:
                print(f"  + {rel} (신규)")
            else:
                old_lines = old_text.splitlines()
                new_lines = new_text.splitlines()
                diffs = sum(1 for a, b in zip(old_lines, new_lines) if a != b) + abs(len(old_lines) - len(new_lines))
                print(f"  ~ {rel} ({diffs}줄 변경)")

    # 적용 예정 내용이 IndexNow·매니페스트 규칙을 만족하는지 미리 검증
    import indexnow_ping  # noqa: PLC0415

    idx_new = json.loads(planned["indexnow.json"])
    errs = indexnow_ping.validate_payload({
        "host": idx_new["host"], "key": idx_new["key"], "keyLocation": idx_new["key_location"],
        "urlList": [f"https://{domain}/", f"https://{domain}/llms.txt"],
    })
    print("\n사전 검증: IndexNow 페이로드", "통과" if not errs else f"실패({'; '.join(errs[:3])})")

    if args.apply:
        changed = apply_changes(root, planned, domain, gh, repo)
        print(f"\n쓰기 완료: {len(changed)}개 파일 변경 → {', '.join(changed) if changed else '없음'}")
        results = check_config(root, domain, gh, repo)
        failed = sum(1 for ok, _, _ in results if not ok)
        print(f"사후 검증: {len(results) - failed}/{len(results)} 통과")
        for ok, name, detail in results:
            if not ok:
                print(f"  [FAIL] {name} — {detail}")
        return 0 if failed == 0 and not errs else 1

    print("\nDRY-RUN — 파일을 쓰지 않았습니다. 실제 반영하려면 --apply 를 붙이세요.")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
