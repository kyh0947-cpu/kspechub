#!/usr/bin/env python3
"""IndexNow 제출 스크립트 — Bing + Naver 동시 반영용 (K-SpecHub).

IndexNow 규격(https://www.indexnow.org/documentation):
  POST https://<endpoint>/indexnow
  Content-Type: application/json; charset=utf-8
  { "host": "...", "key": "...", "keyLocation": "https://<host>/<key>.txt", "urlList": ["https://<host>/...", ...] }
  - urlList 최대 10,000개, host 와 같은 호스트만, key 는 8~128자 [a-zA-Z0-9-], keyLocation 파일에 key 값이 그대로 있어야 함.
  - Google 은 IndexNow 미참여(사이트맵·GSC 별도). Bing·Naver·Yandex 등 참여.

사용법:
  python indexnow_ping.py               # DRY-RUN (기본): 페이로드 생성·검증만, 네트워크 전송 없음
  python indexnow_ping.py --live        # Bing + Naver (+ 공용 api.indexnow.org) 로 실제 제출
  python indexnow_ping.py --check-key   # keyLocation 파일이 실제로 key 를 서빙하는지 확인 (live 네트워크)
  python indexnow_ping.py --self-test   # 검증기 자체 테스트(양성/음성 케이스), 네트워크 없음
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "items.json"
CONFIG_FILE = ROOT / "indexnow.json"
KEY_RE = re.compile(r"^[A-Za-z0-9-]{8,128}$")
MAX_URLS = 10_000


def load_config(path: Path = CONFIG_FILE) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"indexnow.json 이 없습니다: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def load_urls(cfg: dict[str, Any], limit: int | None = None, include_md: bool = False,
              only_compare: bool = False) -> list[str]:
    host = cfg["host"].strip().rstrip("/")
    base = f"https://{host}"
    db = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    urls: list[str] = [f"{base}/", f"{base}/llms.txt"]
    cats: list[str] = []
    for it in db["items"]:
        c = it["identity"]["category"]
        if c not in cats:
            cats.append(c)
    for c in cats:
        urls.append(f"{base}/compare/{c}")
        if include_md:
            urls.append(f"{base}/compare/{c}.md")
    if not only_compare:
        for it in db["items"]:
            iid = it["identity"]["id"]
            urls.append(f"{base}/item/{iid}")
            if include_md:
                urls.append(f"{base}/item/{iid}.md")
    # 중복 제거(순서 유지)
    seen: set[str] = set()
    out: list[str] = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    if limit is not None:
        out = out[:limit]
    return out


def build_payload(cfg: dict[str, Any], url_list: list[str]) -> dict[str, Any]:
    key = cfg["key"]
    host = cfg["host"].strip().rstrip("/")
    key_location = cfg.get("key_location") or f"https://{host}/{key}.txt"
    return {"host": host, "key": key, "keyLocation": key_location, "urlList": url_list}


def validate_payload(payload: dict[str, Any]) -> list[str]:
    """IndexNow 페이로드 형식 검증. 문제 목록(빈 리스트 = 통과)을 반환."""
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["payload must be a JSON object"]
    for required in ("host", "key", "keyLocation", "urlList"):
        if required not in payload:
            errors.append(f"missing required field: {required}")
    if errors:
        return errors

    host = payload["host"]
    key = payload["key"]
    key_location = payload["keyLocation"]
    url_list = payload["urlList"]

    if not isinstance(host, str) or not host or "/" in host or ":" in host:
        errors.append("host must be a bare hostname (no scheme, no path, no port)")
    if not isinstance(key, str) or not KEY_RE.match(key):
        errors.append("key must match ^[A-Za-z0-9-]{8,128}$")
    if not isinstance(key_location, str) or not key_location.startswith("https://"):
        errors.append("keyLocation must be an https URL")
    else:
        kl_host = key_location.split("://", 1)[1].split("/", 1)[0]
        if kl_host != host:
            errors.append(f"keyLocation host ({kl_host}) must equal host ({host})")
        if not key_location.endswith(f"/{key}.txt"):
            errors.append("keyLocation must end with /{key}.txt")
    if not isinstance(url_list, list) or not url_list:
        errors.append("urlList must be a non-empty array")
        return errors
    if len(url_list) > MAX_URLS:
        errors.append(f"urlList exceeds {MAX_URLS} URLs ({len(url_list)})")
    if len(set(url_list)) != len(url_list):
        errors.append("urlList contains duplicate URLs")
    for u in url_list:
        if not isinstance(u, str) or not u.startswith("https://"):
            errors.append(f"URL must be https: {u!r}")
            continue
        u_host = u.split("://", 1)[1].split("/", 1)[0]
        if u_host != host:
            errors.append(f"URL host mismatch: {u}")
        if " " in u or "?" in u or "#" in u:
            errors.append(f"URL should not contain spaces/query/fragment: {u}")
    return errors


def run_self_test(cfg: dict[str, Any]) -> int:
    """검증기 양성/음성 케이스 자체 테스트 (네트워크 없음)."""
    urls = load_urls(cfg, limit=18)
    payload = build_payload(cfg, urls)
    cases: list[tuple[str, dict[str, Any], bool]] = [
        ("정상 페이로드", payload, True),
        ("host 불일치 URL", {**payload, "urlList": payload["urlList"] + ["https://evil.example/x"]}, False),
        ("빈 urlList", {**payload, "urlList": []}, False),
        ("잘못된 key(짧음)", {**payload, "key": "abc"}, False),
        ("http URL", {**payload, "urlList": ["http://" + cfg["host"] + "/a"]}, False),
        ("중복 URL", {**payload, "urlList": [payload["urlList"][0], payload["urlList"][0]]}, False),
        ("query 포함 URL", {**payload, "urlList": [f"https://{cfg['host']}/a?x=1"]}, False),
        ("keyLocation 불일치", {**payload, "keyLocation": f"https://{cfg['host']}/other.txt"}, False),
        ("필드 누락", {k: v for k, v in payload.items() if k != "urlList"}, False),
    ]
    failed = 0
    for name, p, expect_ok in cases:
        errs = validate_payload(p)
        ok = (len(errs) == 0) == expect_ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: errors={len(errs)}" + (f" → {errs[0]}" if errs else ""))
        if not ok:
            failed += 1
    print(f"\nself-test: {len(cases) - failed}/{len(cases)} passed")
    return 0 if failed == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="IndexNow 제출 (Bing + Naver) — K-SpecHub")
    ap.add_argument("--live", action="store_true", help="실제로 엔드포인트에 POST (미지정 시 dry-run)")
    ap.add_argument("--limit", type=int, default=None, help="제출 URL 수 제한")
    ap.add_argument("--include-md", action="store_true", help=".md 미러 URL 도 함께 제출")
    ap.add_argument("--only-compare", action="store_true", help="비교 페이지 URL만 제출")
    ap.add_argument("--check-key", action="store_true", help="keyLocation 파일 서빙 확인")
    ap.add_argument("--self-test", action="store_true", help="검증기 자체 테스트만 실행")
    ap.add_argument("--config", default=str(CONFIG_FILE))
    args = ap.parse_args()

    cfg = load_config(Path(args.config))
    if args.self_test:
        return run_self_test(cfg)

    urls = load_urls(cfg, limit=args.limit, include_md=args.include_md, only_compare=args.only_compare)
    payload = build_payload(cfg, urls)
    errors = validate_payload(payload)

    print("== K-SpecHub IndexNow ==")
    print(f"host      : {payload['host']}")
    print(f"key       : {payload['key'][:6]}…({len(payload['key'])}자)")
    print(f"keyLocation: {payload['keyLocation']}")
    print(f"urlList   : {len(payload['urlList'])}개 (최대 {MAX_URLS})")
    print("샘플 URL  :", payload["urlList"][:3], "…")
    if ".example" in payload["host"]:
        print("⚠ host 가 예시 도메인(*.example)입니다. 도메인 연결 후 indexnow.json 의 host·key_location 을 바꾸세요.")
    print("형식 검증 :", "통과" if not errors else f"실패 {len(errors)}건")
    for e in errors[:10]:
        print("   -", e)

    if args.live:
        if errors:
            print("검증 실패로 전송하지 않음.")
            return 1
        import httpx

        endpoints: dict[str, str] = cfg.get("endpoints") or {
            "bing": "https://www.bing.com/indexnow",
            "naver": "https://searchadvisor.naver.com/indexnow",
        }
        all_ok = True
        for name, ep in endpoints.items():
            try:
                r = httpx.post(ep, json=payload, headers={"Content-Type": "application/json; charset=utf-8"}, timeout=30.0)
                accepted = r.status_code in (200, 202)
                all_ok = all_ok and accepted
                print(f"[{'ACCEPTED' if accepted else 'FAILED'}] {name}: HTTP {r.status_code} {r.text[:120]}")
            except Exception as e:  # noqa: BLE001
                all_ok = False
                print(f"[ERROR] {name}: {e!r}")
        if args.check_key:
            try:
                kr = httpx.get(payload["keyLocation"], timeout=20.0)
                ok = kr.status_code == 200 and kr.text.strip() == payload["key"]
                print(f"[{'OK' if ok else 'FAIL'}] key 파일 확인: HTTP {kr.status_code}")
                all_ok = all_ok and ok
            except Exception as e:  # noqa: BLE001
                all_ok = False
                print(f"[ERROR] key 파일 확인: {e!r}")
        return 0 if all_ok else 2

    # dry-run: 페이로드를 파일로 저장
    out_file = ROOT / "data" / "indexnow_payload_preview.json"
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"DRY-RUN — 전송하지 않았습니다. 페이로드 미리보기 저장: {out_file}")
    print("엔드포인트:", ", ".join(f"{k}={v}" for k, v in (cfg.get("endpoints") or {}).items()))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
