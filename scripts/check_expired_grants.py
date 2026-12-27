#!/usr/bin/env python3
"""K-SpecHub — 지원사업 공고(gov-support) 마감일 점검 스크립트.

`data/items.json` 의 447품목 중 지원사업 공고(gov-support)의 신청 마감일
(`normalized_attributes.attributes.application_end`, 없으면 `application_period` 끝 날짜,
없으면 `deadline`)을 기준일과 비교해 **마감이 지난 공고(expired)** 와 **곧 마감(expiring soon)**
공고를 판별한다.

- 마감일 당일(end == as_of)은 아직 신청 가능한 날로 본다(마감은 그날 23:59 KST 가정).
- 마감일이 없거나 해석할 수 없는 공고는 `missing_date` 로 분리해 지우지 않고 보고만 한다.
- `--out` 으로 JSON 리포트를 저장하고, `--fail-on-expired` 를 주면 지난 공고가 있을 때
  종료 코드 2를 돌려준다(자동 점검·scheduled action 에서 사용).

사용:
  python3 scripts/check_expired_grants.py                      # 오늘(KST) 기준 요약 출력
  python3 scripts/check_expired_grants.py --as-of 2027-01-05   # 특정 날짜 기준
  python3 scripts/check_expired_grants.py --json               # JSON 출력
  python3 scripts/check_expired_grants.py --out work/metrics/expired_grants.json
  python3 scripts/check_expired_grants.py --within-days 14 --fail-on-expired
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parents[1]          # kspechub repo root
DEFAULT_ITEMS_PATH = ROOT / "data" / "items.json"
GOV_CATEGORY = "gov-support"

_DATE_RE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")


def parse_date(value: Any) -> date | None:
    """'2026-12-28' · '2026.12.28' · '2026/12/28' · '2026-12-28 23:59' 등을 date 로."""
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    m = _DATE_RE.search(str(value))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def end_date_of(item: dict[str, Any]) -> date | None:
    """공고 항목에서 신청 마감일을 뽑는다(application_end → application_period 끝 → deadline)."""
    attrs = ((item.get("normalized_attributes") or {}).get("attributes") or {}) if isinstance(item, dict) else {}
    for key in ("application_end", "deadline", "application_deadline", "close_date"):
        d = parse_date(attrs.get(key))
        if d:
            return d
    period = attrs.get("application_period")
    if period:
        parts = re.split(r"[~∼\-–—]|까지", str(period))
        # '2026-12-21 ~ 2026-12-27' → 마지막 날짜 조각. 날짜 안의 '-' 는 _DATE_RE 가 처리한다.
        dates = _DATE_RE.findall(str(period))
        if len(dates) >= 2:
            y, m, dd = dates[-1]
            try:
                return date(int(y), int(m), int(dd))
            except ValueError:
                return None
        if parts:
            return parse_date(parts[-1])
    return parse_date(attrs.get("application_date_end"))


def start_date_of(item: dict[str, Any]) -> date | None:
    attrs = ((item.get("normalized_attributes") or {}).get("attributes") or {}) if isinstance(item, dict) else {}
    d = parse_date(attrs.get("application_start"))
    if d:
        return d
    dates = _DATE_RE.findall(str(attrs.get("application_period") or ""))
    if dates:
        y, m, dd = dates[0]
        try:
            return date(int(y), int(m), int(dd))
        except ValueError:
            return None
    return None


def _item_brief(item: dict[str, Any], as_of: date, end: date | None) -> dict[str, Any]:
    ident = item.get("identity") or {}
    attrs = ((item.get("normalized_attributes") or {}).get("attributes") or {})
    days_left = (end - as_of).days if end else None
    return {
        "id": ident.get("id"),
        "name": ident.get("canonical_name_ko") or ident.get("name_en"),
        "category": ident.get("category"),
        "application_start": attrs.get("application_start"),
        "application_end": end.isoformat() if end else attrs.get("application_end"),
        "status": attrs.get("status"),
        "d_day_recomputed": days_left,
        "d_day_recorded": attrs.get("d_day"),
        "days_left": days_left,
    }


def check_expired_grants(items: list[dict[str, Any]], as_of: date, within_days: int = 7) -> dict[str, Any]:
    """gov-support 공고를 마감 여부로 분류한다.

    Returns: {
      "as_of": "YYYY-MM-DD", "total_items": 전체 품목 수, "grant_items": 공고 수,
      "expired": [...], "expiring_soon": [...], "upcoming": [...], "missing_date": [...],
      "counts": {"expired": n, ...}
    }
    """
    expired: list[dict[str, Any]] = []
    expiring: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    grant_count = 0
    for item in items or []:
        if not isinstance(item, dict):
            continue
        cat = (item.get("identity") or {}).get("category")
        if cat != GOV_CATEGORY:
            continue
        grant_count += 1
        end = end_date_of(item)
        brief = _item_brief(item, as_of, end)
        if end is None:
            brief["reason"] = "no application_end / deadline field"
            missing.append(brief)
        elif end < as_of:
            brief["days_overdue"] = (as_of - end).days
            expired.append(brief)
        elif (end - as_of).days <= within_days:
            expiring.append(brief)
        else:
            upcoming.append(brief)
    expired.sort(key=lambda x: (x.get("application_end") or "", x.get("id") or ""))
    expiring.sort(key=lambda x: (x.get("application_end") or "", x.get("id") or ""))
    upcoming.sort(key=lambda x: (x.get("application_end") or "", x.get("id") or ""))
    return {
        "as_of": as_of.isoformat(),
        "within_days": within_days,
        "total_items": len(items or []),
        "grant_items": grant_count,
        "counts": {
            "expired": len(expired), "expiring_soon": len(expiring),
            "upcoming": len(upcoming), "missing_date": len(missing),
        },
        "expired": expired,
        "expiring_soon": expiring,
        "upcoming": upcoming,
        "missing_date": missing,
    }


def load_items(path: Path) -> list[dict[str, Any]]:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(doc, dict):
        return list(doc.get("items") or [])
    if isinstance(doc, list):
        return doc
    return []


def format_report(result: dict[str, Any]) -> str:
    c = result["counts"]
    lines = [
        f"[check_expired_grants] 기준일 {result['as_of']} (KST) · 전체 {result['total_items']}품목 중 지원사업 공고 {result['grant_items']}건",
        f"  마감 지남 {c['expired']}건 · {result['within_days']}일 내 마감 {c['expiring_soon']}건 · 진행 중 {c['upcoming']}건 · 마감일 미표기 {c['missing_date']}건",
    ]
    if result["expired"]:
        lines.append("  [마감 지남 — 정리·갱신 대상]")
        for g in result["expired"]:
            lines.append(f"   - {g['id']} · 마감 {g['application_end']} ({g['days_overdue']}일 지남) · {g['name']}")
    if result["expiring_soon"]:
        lines.append(f"  [곧 마감 — {result['within_days']}일 내]")
        for g in result["expiring_soon"]:
            lines.append(f"   - {g['id']} · 마감 {g['application_end']} (D-{g['days_left']}) · {g['name']}")
    if result["missing_date"]:
        lines.append("  [마감일 미표기]")
        for g in result["missing_date"]:
            lines.append(f"   - {g['id']} · {g['name']}")
    if c["expired"] == 0:
        lines.append("  → 마감 지난 지원사업 공고 없음.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="K-SpecHub 지원사업 공고 마감일 점검")
    ap.add_argument("--items", default=str(DEFAULT_ITEMS_PATH), help="items.json 경로")
    ap.add_argument("--as-of", default=None, help="기준일 YYYY-MM-DD (기본: 오늘 KST)")
    ap.add_argument("--within-days", type=int, default=7, help="곧 마감으로 볼 일수 (기본 7)")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    ap.add_argument("--out", default=None, help="결과 JSON 저장 경로")
    ap.add_argument("--fail-on-expired", action="store_true", help="마감 지난 공고가 있으면 종료 코드 2")
    args = ap.parse_args(argv)

    as_of = parse_date(args.as_of) if args.as_of else datetime.now(KST).date()
    if as_of is None:
        print(f"invalid --as-of: {args.as_of}", file=sys.stderr)
        return 1
    items = load_items(Path(args.items))
    result = check_expired_grants(items, as_of, within_days=args.within_days)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_report(result))
        if args.out:
            print(f"  저장: {args.out}")
    if args.fail_on_expired and result["counts"]["expired"] > 0:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
