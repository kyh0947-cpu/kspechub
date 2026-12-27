"""K-SpecHub MVP v0.1 — 통합 테스트 & 토큰 절감 실측 (unittest).

실행:
    cd ai-hub-mvp && python3 -m unittest tests.test_mvp -v

pytest 가 없어 표준 unittest + Starlette TestClient 를 사용한다.
토큰 수는 tiktoken(cl100k_base)이 있으면 실제 인코딩, 없으면 문자 기반 추정치.
결과 요약은 tests/results.json 에 저장된다.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import unittest
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402

import server  # noqa: E402
from affiliate import COUPANG_DISCLOSURE_AI, COUPANG_DISCLOSURE_HTML  # noqa: E402
from categories import CATEGORIES  # noqa: E402
from guides import GUIDES  # noqa: E402
from normalizer import (  # noqa: E402
    build_db,
    parse_breaker_specs,
    parse_cable_specs,
    parse_contactor_specs,
    parse_inverter_specs,
    parse_prelay_specs,
    parse_relay_timer_specs,
    parse_smps_specs,
    parse_spd_specs,
    parse_terminal_specs,
    vat_incl_price,
)
from schema import NULL_REASON_PREFIXES, ItemDB, null_reason_code  # noqa: E402
from stats import classify_bot, classify_surface, category_from_item_id  # noqa: E402

BASE = "https://kspechub.test"
RESULTS: dict = {"tests": {}, "token_savings": {}}

try:  # 실제 토크나이저가 있으면 사용
    import tiktoken

    _ENC = tiktoken.get_encoding("cl100k_base")

    def count_tokens(text: str) -> int:
        return len(_ENC.encode(text))

    TOKENIZER = "tiktoken:cl100k_base"
except Exception:  # pragma: no cover - fallback
    def count_tokens(text: str) -> int:
        ascii_chars = sum(1 for c in text if ord(c) < 128)
        other = len(text) - ascii_chars
        return int(ascii_chars / 4 + other * 0.75)

    TOKENIZER = "heuristic(chars)"


def record_test(name: str, ok: bool, detail: str = "") -> None:
    RESULTS["tests"][name] = {"ok": ok, "detail": detail}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 테스트 호출이 실제 유입 통계(logs/stats.sqlite3)를 오염시키지 않도록 임시 DB 를 쓴다.
        cls._stats_dir = tempfile.TemporaryDirectory(prefix="kspec_stats_")
        cls.app = server.create_app(base_url_override=BASE,
                                    stats_db_path=Path(cls._stats_dir.name) / "stats.sqlite3")
        cls.client = TestClient(cls.app)
        cls.store = cls.app.state.store
        cls.db: ItemDB = cls.store.db()
        cls.items = cls.db.items
        cls.items_by_cat: dict[str, list] = {slug: cls.store.category_items(slug) for slug in CATEGORIES}

    @classmethod
    def tearDownClass(cls):
        cls._stats_dir.cleanup()

    def rpc(self, method: str, params: dict | None = None, rpc_id: int = 1):
        body = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
        if params is not None:
            body["params"] = params
        r = self.client.post("/mcp", json=body)
        return r.status_code, (r.json() if r.content else None)

    def call_tool(self, name: str, arguments: dict, rpc_id: int = 1):
        st, r = self.rpc("tools/call", {"name": name, "arguments": arguments}, rpc_id)
        self.assertEqual(st, 200)
        self.assertIn("result", r, f"expected result, got {r}")
        return r["result"]


# ==========================================================================
# 1. 스키마 · 정규화 파이프라인
# ==========================================================================

class TestSchemaAndNormalizer(Base):
    def test_01_dataset_loaded_and_validates(self):
        self.assertIsInstance(self.db, ItemDB)
        self.assertGreaterEqual(len(self.items), 100, "실측 품목·공고가 100건 이상이어야 함")
        self.assertEqual(set(self.items_by_cat.keys()), set(CATEGORIES.keys()))
        for slug, its in self.items_by_cat.items():
            self.assertGreaterEqual(len(its), 1, f"{slug} 카테고리 비어 있음")

    def test_02_three_layer_structure(self):
        allowed_codes = set(NULL_REASON_PREFIXES)
        for it in self.items:
            raw = it.model_dump()
            for key in ("identity", "normalized_attributes", "provenance_and_trust", "null_reason"):
                self.assertIn(key, raw)
            self.assertRegex(it.identity.id, r"^kspec:kr:[a-z0-9-]+:[a-z0-9][a-z0-9._-]*$")
            self.assertTrue(it.normalized_attributes.spec_summary_ko)
            self.assertIn(it.provenance_and_trust.trust_grade, ("A", "B", "C"))
            self.assertTrue(it.provenance_and_trust.sources, f"{it.identity.id} 에 출처 없음")
            for s in it.provenance_and_trust.sources:
                self.assertTrue(s.url.startswith("http"), f"bad source url {s.url}")
            for k, v in it.null_reason.items():
                self.assertIn(null_reason_code(v), allowed_codes, f"{it.identity.id} {k}={v}")

    def test_03_unique_ids(self):
        ids = [it.identity.id for it in self.items]
        self.assertEqual(len(ids), len(set(ids)), "정규 ID 중복")

    def test_04_required_categories_have_items(self):
        for slug in ("circuit-breaker", "cable", "distribution-panel", "smps", "terminal-block", "gov-support"):
            self.assertIn(slug, CATEGORIES)
            self.assertGreaterEqual(len(self.items_by_cat[slug]), 3, f"{slug} 항목이 너무 적음")

    def test_05_breaker_family_normalized(self):
        breakers = [it for it in self.items_by_cat["circuit-breaker"]]
        for it in breakers:
            a = it.normalized_attributes.attributes
            self.assertIn("rated_current_a", a, it.identity.id)
            self.assertIn(a.get("kind"), ("ELCB", "MCCB"), it.identity.id)
            # 값이 없으면 0 이 아니라 null_reason 에 사유가 있어야 한다
            for key in ("poles", "breaking_capacity_ka"):
                if key not in a:
                    self.assertIn(f"attributes.{key}", it.null_reason, f"{it.identity.id}: {key} 누락 & null_reason 없음")

    def test_06_jeb_e2s_merged_cross_supplier(self):
        it = self.store.item("kspec:kr:breaker:jinhung-jeb-e2s-20a-2p")
        self.assertIsNotNone(it)
        self.assertGreaterEqual(len(it.offers), 2, "영스엠알오+아이마켓 오퍼가 한 정규 ID로 병합되어야 함")
        suppliers = {o.supplier_id for o in it.offers}
        self.assertGreaterEqual(len(suppliers), 2)
        self.assertTrue(it.provenance_and_trust.cross_checked)
        prices = {o.supplier_name: o.price_krw for o in it.offers}
        self.assertEqual(prices.get("아이마켓"), 6700)
        self.assertEqual(prices.get("영스엠알오"), 5850)

    def test_07_tfrcv_4c_three_suppliers(self):
        it = self.store.item("kspec:kr:cable:tfr-cv-2_5sq-4c-1m")
        self.assertIsNotNone(it)
        self.assertEqual(len(it.offers), 3)
        a = it.normalized_attributes.attributes
        self.assertEqual(a["conductor_area_sqmm"], 2.5)
        self.assertEqual(a["cores"], 4)
        self.assertEqual(a["length_m"], 1)
        self.assertEqual(a["cable_type"], "TFR-CV")

    def test_08_vat_conversion_rules(self):
        self.assertEqual(vat_incl_price(6700, False), 7370)
        self.assertEqual(vat_incl_price(4620, True), 4620)
        self.assertIsNone(vat_incl_price(5850, None))
        # 아이마켓 SCH-32: 6,100 VAT 별도 → 6,710
        it = self.store.item("kspec:kr:breaker:seoul-sanjeon-sch-32-20a-2p")
        self.assertEqual(it.offers[0].price_krw_vat_incl, 6710)

    def test_09_price_summary_consistency(self):
        for it in self.items:
            if it.offers:
                ps = it.price_summary
                self.assertIsNotNone(ps)
                self.assertEqual(ps.n_offers, len(it.offers))
                self.assertLessEqual(ps.min_krw, ps.median_krw)
                self.assertLessEqual(ps.median_krw, ps.max_krw)
                self.assertIn(ps.basis, ("price_krw_vat_incl", "listed_price_vat_unverified"))
            else:
                self.assertIsNone(it.price_summary)

    def test_10_null_reason_present_for_missing_vat(self):
        # ysmro JEB-E2S: VAT 미표기 → 오퍼는 있지만 VAT 미표기 오퍼가 섞임
        it = self.store.item("kspec:kr:breaker:jinhung-jeb-e2s-20a-2p")
        vat_flags = {o.supplier_name: o.vat_included for o in it.offers}
        self.assertIsNone(vat_flags["영스엠알오"])
        self.assertFalse(vat_flags["아이마켓"])
        # savetax 분전반(나라장터 재게시): VAT 미표기 + 등급 B
        panel = self.store.item("kspec:kr:panel:yonggwang-yk-dist-s")
        self.assertIsNotNone(panel)
        self.assertEqual(panel.provenance_and_trust.trust_grade, "B")
        self.assertEqual(panel.offers[0].price_type, "g2b_mas_contract")
        self.assertIn("offers.vat_included", panel.null_reason)
        self.assertEqual(panel.identity.identifiers.get("g2b_item_id"), "22411419")

    def test_11_gov_support_null_reason_and_fields(self):
        notices = self.items_by_cat["gov-support"]
        self.assertGreaterEqual(len(notices), 10)
        for it in notices:
            a = it.normalized_attributes.attributes
            self.assertIn(a.get("status"), ("open", "upcoming", "closed", "unknown"))
            self.assertTrue(a.get("application_end"))
            self.assertEqual(null_reason_code(it.null_reason.get("offers")), "not_applicable")
            self.assertEqual(it.provenance_and_trust.trust_grade, "A")
        open_like = [it for it in notices if it.normalized_attributes.attributes["status"] in ("open", "upcoming")]
        self.assertGreaterEqual(len(open_like), 8)

    def test_12_parser_unit_tests(self):
        b = parse_breaker_specs("누전차단기 20A 2.5kA 2P")
        self.assertEqual((b["kind"], b["rated_current_a"], b["breaking_capacity_ka"], b["poles"]), ("ELCB", 20, 2.5, 2))
        b2 = parse_breaker_specs("LS일렉트릭 배선용차단기 ABE32Fb 30A 2.5kA 2P 50AF")
        self.assertEqual(b2["kind"], "MCCB")
        self.assertEqual(b2["frame_af"], 50)
        c = parse_cable_specs("TFR-CV 2.5SQ X 4C 1M단위")
        self.assertEqual((c["cable_type"], c["conductor_area_sqmm"], c["cores"], c["length_m"]), ("TFR-CV", 2.5, 4, 1))
        c2 = parse_cable_specs("LS전선 F-CV 2.5SQ×1C 1M (트레이용)")
        self.assertEqual(c2["cable_type"], "F-CV")
        s = parse_smps_specs("삼원액트 IOLink SMPS PSR120-24 24V 5A 120W")
        self.assertEqual((s["output_voltage_v"], s["output_current_a"], s["output_power_w"]), (24, 5, 120))
        t = parse_terminal_specs("전오전기 고정식 단자대 20A 20P")
        self.assertEqual((t["rated_current_a"], t["positions_p"]), (20, 20))

    def test_13_normalizer_merges_duplicates_from_raw_records(self):
        raw = [
            {"category": "circuit-breaker", "supplier_key": "a", "supplier_name": "A", "source_url": "https://a.test/1",
             "retrieved_at": "2026-12-25T10:00:00+09:00", "trust_grade": "C", "raw_title": "테스트 누전차단기 20A 2.5kA 2P",
             "brand": "테스트전기", "mpn": "T-20", "price_krw": 10000, "vat_included": True},
            {"category": "circuit-breaker", "supplier_key": "b", "supplier_name": "B", "source_url": "https://b.test/2",
             "retrieved_at": "2026-12-25T11:00:00+09:00", "trust_grade": "C", "raw_title": "테스트 누전차단기 20A 2.5kA 2P2E",
             "brand": "테스트전기", "mpn": "T-20", "price_krw": 9000, "vat_included": False},
        ]
        db = build_db(raw)
        self.assertEqual(len(db.items), 1)
        it = db.items[0]
        self.assertEqual(len(it.offers), 2)
        self.assertEqual(it.price_summary.min_krw, 9900)  # 9000×1.1
        self.assertEqual(it.price_summary.max_krw, 10000)
        self.assertTrue(it.provenance_and_trust.cross_checked)
        self.assertEqual(it.price_summary.n_offers, 2)

    def test_14_expanded_categories_and_volume(self):
        # 2026-12-25 확장: 45개 → 100개 이상 + 신규 카테고리 5개(전자접촉기·릴레이/타이머·보호계전기·인버터·SPD)
        self.assertGreaterEqual(len(self.items_by_cat["circuit-breaker"]), 100)
        for slug, minimum in (("magnetic-contactor", 20), ("relay-timer", 20), ("protective-relay", 20),
                              ("inverter", 20), ("spd", 3), ("gov-support", 20), ("smps", 10)):
            self.assertIn(slug, CATEGORIES)
            self.assertGreaterEqual(len(self.items_by_cat[slug]), minimum, slug)
        for slug in ("magnetic-contactor", "relay-timer", "protective-relay", "inverter", "spd"):
            self.assertGreaterEqual(len(CATEGORIES[slug]["keywords"]), 5)

    def test_15_new_category_normalizers(self):
        c = parse_contactor_specs("LS일렉트릭 전자접촉기 MC-18b 18A 3P 코일 220V 1a1b",
                                  {"rated_current_a": 18, "poles": 3, "coil_voltage_v": 220, "auxiliary": "1a1b"})
        self.assertEqual((c["rated_current_a"], c["poles"], c["coil_voltage_v"], c["auxiliary_contacts"]),
                         (18, 3, 220, "1a1b"))
        # 모델명 안의 숫자(GMC-20P2)를 극수로 오인하지 않는다
        c2 = parse_contactor_specs("LS일렉트릭 전자접촉기 GMC-20P2 20A 코일 220V",
                                   {"rated_current_a": 20, "coil_voltage_v": 220})
        self.assertNotIn("poles", c2)
        r = parse_relay_timer_specs("오므론 타이머 H3Y-2 24V DPDT 8핀",
                                    {"kind_ko": "타이머", "voltage_v": 24, "contact_form": "DPDT", "pins": 8})
        self.assertEqual((r["kind_ko"], r["voltage_v"], r["contact_form"], r["pins"]), ("타이머", 24, "DPDT", 8))
        p = parse_prelay_specs("슈나이더일렉트릭 과전류계전기(EOCR) 0.5~60A DC100~240V 1a1b",
                               {"relay_type": "과전류계전기(EOCR)", "current_range": "0.5~60A",
                                "control_voltage": "DC100~240V", "output_contact": "1a1b"})
        self.assertEqual(p["current_range"], "0.5~60A")
        inv = parse_inverter_specs("LS일렉트릭 인버터 LSLV0055H100-4COFN 5.5kW 3상 입력 400V",
                                   {"device_type": "인버터", "power_w": 5500, "phase": "3상", "input_voltage_v": 400})
        self.assertEqual((inv["power_w"], inv["phase"], inv["input_voltage_v"]), (5500, "3상", 400))
        s = parse_spd_specs("강원전자 서지보호기 NM-SP006PK RJ-45", {"interface": "RJ-45", "response_time_ns": 1})
        self.assertEqual((s["interface"], s["response_time_ns"]), ("RJ-45", 1))

    def test_16_listing_derived_price_vat_and_source(self):
        it = self.store.item("kspec:kr:breaker:ls-electric-32grhd-20a-2p")
        self.assertIsNotNone(it)
        o = it.offers[0]
        self.assertEqual(o.price_krw, 15400)
        self.assertTrue(o.vat_included)
        self.assertEqual(o.price_krw_vat_incl, 15400)
        self.assertIn("speedmall.co.kr/product/L0T7V", o.source_url)
        a = it.normalized_attributes.attributes
        self.assertEqual((a["kind"], a["rated_current_a"], a["breaking_capacity_ka"], a["poles"],
                          a["sensitivity_ma"]), ("ELCB", 20, 2.5, 2, 30))
        # 누전차단기 계열이 아닌 배선용 모델(ABE32Fb)이 누전차단기로 잘못 올라온 카드는 제외됐다
        self.assertIsNone(self.store.item("kspec:kr:breaker:ls-electric-abe32fb-20a-3p"))
        # 기존 상세 수집 품목(아이마켓 VAT 별도)이 스피드몰 목록 오퍼(VAT 포함)와 교차 확인된다
        sch = self.store.item("kspec:kr:breaker:seoul-sanjeon-sch-32-20a-2p")
        self.assertEqual(len(sch.offers), 2)
        self.assertTrue(sch.provenance_and_trust.cross_checked)
        # 상세 페이지에서 이미 수집한 스피드몰 상품코드(LL7CT)는 목록에서 중복 오퍼로 들어오지 않는다
        abe = self.store.item("kspec:kr:breaker:ls-electric-abe32fb-30a-2p")
        self.assertEqual(sum(1 for s in abe.provenance_and_trust.sources if "LL7CT" in s.url), 1)


# ==========================================================================
# 2. 콜드스타트 유입 장치
# ==========================================================================

class TestColdStart(Base):
    def test_20_robots_ai_bots_allowed(self):
        r = self.client.get("/robots.txt")
        self.assertEqual(r.status_code, 200)
        txt = r.text
        for bot in ("OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "Googlebot", "Yeti"):
            block = re.search(rf"User-agent: {re.escape(bot)}\s*\nAllow: /", txt)
            self.assertIsNotNone(block, f"robots.txt 에 {bot} Allow: / 없음")
        self.assertIn(f"Sitemap: {BASE}/sitemap.xml", txt)

    def test_21_sitemap_lists_all_compare_and_item_urls(self):
        r = self.client.get("/sitemap.xml")
        self.assertEqual(r.status_code, 200)
        self.assertIn("application/xml", r.headers["content-type"])
        xml = r.text
        for slug in CATEGORIES:
            self.assertIn(f"<loc>{BASE}/compare/{slug}</loc>", xml)
        for it in self.items:
            self.assertIn(f"<loc>{BASE}/item/{it.identity.id}</loc>", xml)
        n_locs = xml.count("<loc>")
        # 홈 + compare(HTML/.md) + item(HTML/.md) + llms.txt + /about + /privacy + /guides + /guides/{slug} + /api(v0.2.0)
        self.assertEqual(n_locs, 1 + 2 * len(CATEGORIES) + 2 * len(self.items) + 1 + 2 + 1 + len(GUIDES) + 1)
        self.assertIn(f"<loc>{BASE}/api</loc>", xml)
        self.assertIn(f"<loc>{BASE}/about</loc>", xml)
        self.assertIn(f"<loc>{BASE}/privacy</loc>", xml)
        self.assertIn(f"<loc>{BASE}/guides</loc>", xml)
        for g in GUIDES:
            self.assertIn(f"<loc>{BASE}/guides/{g['slug']}</loc>", xml)

    def test_22_llms_txt_tool_guide(self):
        r = self.client.get("/llms.txt")
        self.assertEqual(r.status_code, 200)
        t = r.text
        for tool in ("search_specs", "compare_items", "get_provenance", "prepare_rfq"):
            self.assertIn(tool, t)
        self.assertIn(f"{BASE}/mcp", t)
        for slug in CATEGORIES:
            self.assertIn(f"{BASE}/compare/{slug}.md", t)
        self.assertIn("claude mcp add", t)

    def test_23_well_known_mcp_json(self):
        r = self.client.get("/.well-known/mcp.json")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["transport"]["type"], "streamable-http")
        self.assertEqual(d["transport"]["endpoint"], f"{BASE}/mcp")
        self.assertEqual(d["transport"]["authentication"], "none")
        self.assertEqual([t["name"] for t in d["tools"]], ["search_specs", "compare_items", "get_provenance", "prepare_rfq"])
        self.assertIn("instructions", d)
        self.assertEqual(d["itemCount"], len(self.items))

    def test_24_static_data_json(self):
        r = self.client.get("/data/items.json")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(len(d["items"]), len(self.items))
        it = self.items[0]
        r2 = self.client.get(f"/data/items/{it.identity.id}.json")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["identity"]["id"], it.identity.id)

    def test_25_indexnow_key_file_served(self):
        cfg = json.loads((ROOT / "indexnow.json").read_text(encoding="utf-8"))
        r = self.client.get(f"/{cfg['key']}.txt")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.text.strip(), cfg["key"])
        r2 = self.client.get("/not-the-key.txt")
        self.assertEqual(r2.status_code, 404)

    def test_26_indexnow_script_dryrun_and_selftest(self):
        import subprocess

        p = subprocess.run([sys.executable, str(ROOT / "indexnow_ping.py"), "--self-test"],
                           capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("9/9 passed", p.stdout)
        p2 = subprocess.run([sys.executable, str(ROOT / "indexnow_ping.py"), "--limit", "25"],
                            capture_output=True, text=True, cwd=str(ROOT))
        self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
        self.assertIn("DRY-RUN", p2.stdout)
        self.assertIn("형식 검증 : 통과", p2.stdout)
        preview = json.loads((ROOT / "data" / "indexnow_payload_preview.json").read_text(encoding="utf-8"))
        self.assertEqual(len(preview["urlList"]), 25)
        self.assertIn("keyLocation", preview)

    def test_27_registry_manifest_files_valid(self):
        man = ROOT / "registry_manifest"
        server_json = json.loads((man / "server.json").read_text(encoding="utf-8"))
        self.assertIn("remotes", server_json)
        self.assertEqual(server_json["remotes"][0]["type"], "streamable-http")
        self.assertEqual(server_json["version"], "0.2.0")
        # G-14/G-15 피드백: 제목·설명에 한국어/영문 핵심 검색 키워드 포함
        self.assertIn("Korea Electrical Specs, Prices & Public Grants", server_json["title"])
        self.assertIn("한국 전기자재·지원사업", server_json["title"])
        desc = server_json["description"]
        self.assertIn("Compare Korea electrical material prices, KS/KC specs & public grants", desc)
        self.assertIn("한국 전기·배전자재 단가·규격·지원사업 비교", desc)
        # 공식 MCP Registry 심사(2026-12-25): description은 100자 이하로 유지 (현재 96자)
        self.assertLessEqual(len(desc), 100, f"server.json description 은 100자 이하 (현재 {len(desc)}자)")
        cfg = json.loads((man / "install" / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertIn("kspechub", cfg["mcpServers"])
        dl = (man / "install" / "cursor_deeplink.txt").read_text(encoding="utf-8").strip()
        self.assertTrue(dl.startswith("cursor://anysphere.cursor-deeplink/mcp/install?name=kspechub&config="))
        import base64

        cfg_b64 = dl.split("config=", 1)[1]
        decoded = json.loads(base64.b64decode(cfg_b64).decode())
        url = decoded["mcpServers"]["kspechub"]["url"]
        self.assertEqual(url, cfg["mcpServers"]["kspechub"]["url"])
        self.assertEqual(url, server_json["remotes"][0]["url"])
        self.assertRegex(url, r"^https://[^/]+/mcp$")
        for tok in ("mcp.kspechub.kr", "mcp.kspechub.example", "YOUR_GITHUB_USER"):
            self.assertNotIn(tok, url, "cursor_deeplink 에 placeholder 잔존")
        self.assertTrue((man / "install" / "SKILL.md").exists())
        pkg = json.loads((man / "npx_bridge" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["bin"]["kspechub-mcp"], "./index.js")
        self.assertTrue((man / "npx_bridge" / "index.js").exists())


# ==========================================================================
# 3. Pull: SSR HTML + JSON-LD + 마크다운 미러
# ==========================================================================

class TestPullSurfaces(Base):
    def test_30_compare_html_each_category(self):
        for slug in CATEGORIES:
            r = self.client.get(f"/compare/{slug}")
            self.assertEqual(r.status_code, 200, slug)
            self.assertIn("text/html", r.headers["content-type"])
            html = r.text
            self.assertIn("<h1>", html)
            self.assertIn('id="answer"', html)
            self.assertIn(f'<link rel="alternate" type="text/markdown" href="{BASE}/compare/{slug}.md">', html)
            # 모든 항목 링크가 HTML에 있어야 크롤러가 내부 링크로 발견 가능
            for it in self.items_by_cat[slug]:
                self.assertIn(it.identity.id, html)
            self.assertIn("verified", html.lower())

    def test_31_compare_jsonld_dataset_and_items(self):
        for slug in CATEGORIES:
            html = self.client.get(f"/compare/{slug}").text
            blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
            self.assertGreaterEqual(len(blocks), 2)
            parsed = [json.loads(b) for b in blocks]
            types = [p.get("@type") for p in parsed]
            self.assertIn("Dataset", types)
            self.assertIn("ItemList", types)
            il = parsed[types.index("ItemList")]
            self.assertEqual(il["numberOfItems"], len(self.items_by_cat[slug]))
            first = il["itemListElement"][0]["item"]
            expected_type = "GovernmentService" if slug == "gov-support" else "Product"
            self.assertEqual(first["@type"], expected_type)
            if slug != "gov-support":
                self.assertIn("offers", first)
                self.assertIn("additionalProperty", first)
            ds = parsed[types.index("Dataset")]
            self.assertEqual(ds["url"], f"{BASE}/compare/{slug}")
            self.assertIn("dateModified", ds)

    def test_32_markdown_mirror_each_category(self):
        for slug in CATEGORIES:
            r = self.client.get(f"/compare/{slug}.md")
            self.assertEqual(r.status_code, 200, slug)
            self.assertIn("text/markdown", r.headers["content-type"])
            md = r.text
            self.assertTrue(md.startswith("# "))
            self.assertIn("## 비교표", md)
            self.assertIn("|---|", md)
            for it in self.items_by_cat[slug]:
                self.assertIn(it.identity.id, md)
            self.assertIn("http", md)

    def test_33_accept_text_markdown_matches_md_mirror(self):
        for slug in CATEGORIES:
            md = self.client.get(f"/compare/{slug}.md").text
            r = self.client.get(f"/compare/{slug}", headers={"Accept": "text/markdown"})
            self.assertEqual(r.status_code, 200)
            self.assertIn("text/markdown", r.headers["content-type"])
            self.assertEqual(r.text, md)

    def test_34_item_html_and_markdown(self):
        it = self.store.item("kspec:kr:breaker:jinhung-jeb-e2s-20a-2p")
        r = self.client.get(f"/item/{it.identity.id}")
        self.assertEqual(r.status_code, 200)
        html = r.text
        self.assertIn(it.identity.canonical_name_ko, html)
        self.assertIn("https://www.imarket.co.kr/p/1040009200", html)
        self.assertIn("verified_at", html)
        self.assertIn("null_reason", html)
        self.assertIn("provenance_and_trust", html)
        rmd = self.client.get(f"/item/{it.identity.id}.md")
        self.assertEqual(rmd.status_code, 200)
        self.assertIn("text/markdown", rmd.headers["content-type"])
        md = rmd.text
        self.assertIn(it.identity.id, md)
        self.assertIn("## 판매처·단가", md)
        self.assertIn("https://www.ysmro.com/goods/goods_view.php?goodsNo=1000012071", md)
        self.assertIn("## null_reason", md)
        self.assertIn("## 출처·신뢰·신선도", md)

    def test_35_gov_notice_item_page(self):
        it = self.store.item("kspec:kr:notice:bizinfo-pbln_000000000128540")
        self.assertIsNotNone(it)
        r = self.client.get(f"/item/{it.identity.id}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("한국에너지공단", r.text)
        self.assertIn("기후에너지환경부", r.text)
        rmd = self.client.get(f"/item/{it.identity.id}.md")
        self.assertIn("## 공고 정보", rmd.text)
        self.assertIn("not_applicable", rmd.text)

    def test_36_html_home_and_404(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        for slug in CATEGORIES:
            self.assertIn(f"/compare/{slug}", r.text)
        r404 = self.client.get("/compare/does-not-exist")
        self.assertEqual(r404.status_code, 404)
        r404b = self.client.get("/item/kspec:kr:breaker:nope")
        self.assertEqual(r404b.status_code, 404)
        r404c = self.client.get("/compare/does-not-exist.md")
        self.assertEqual(r404c.status_code, 404)
        r404d = self.client.get("/item/kspec:kr:breaker:nope", headers={"Accept": "text/markdown"})
        self.assertEqual(r404d.status_code, 404)
        self.assertIn("text/markdown", r404d.headers["content-type"])

    def test_37_html_is_server_rendered_without_js(self):
        html = self.client.get("/compare/smps").text
        self.assertNotIn("<script>", html.replace('<script type="application/ld+json">', ""))
        self.assertIn("PSR120-24", html)
        # JSON-LD 외의 실행 스크립트가 없어야 크롤러가 그대로 읽음
        scripts = re.findall(r"<script[^>]*>", html)
        self.assertTrue(all('type="application/ld+json"' in s for s in scripts), scripts)


# ==========================================================================
# 4. Push: 원격 MCP (JSON-RPC 2.0)
# ==========================================================================

class TestMCP(Base):
    def test_40_initialize_and_notification(self):
        st, r = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "unittest", "version": "1.0"}})
        self.assertEqual(st, 200)
        res = r["result"]
        self.assertEqual(res["protocolVersion"], "2025-06-18")
        self.assertEqual(res["serverInfo"]["name"], "kspechub")
        self.assertIn("tools", res["capabilities"])
        self.assertIn("차단기", res["instructions"])
        r_notif = self.client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(r_notif.status_code, 202)
        self.assertEqual(r_notif.content, b"")
        st, r_ping = self.rpc("ping")
        self.assertEqual(r_ping["result"], {})

    def test_41_tools_list(self):
        st, r = self.rpc("tools/list")
        self.assertEqual(st, 200)
        tools = r["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"search_specs", "compare_items", "get_provenance", "prepare_rfq"})
        for t in tools:
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.assertGreater(len(t["description"]), 80)
        self.assertEqual(tools[1]["inputSchema"]["properties"]["item_ids"]["maxItems"], 5)

    def test_42_search_specs_keyword_and_category(self):
        res = self.call_tool("search_specs", {"query": "차단기 20A", "category": "circuit-breaker", "limit": 10})
        text = res["content"][0]["text"]
        self.assertFalse(res["isError"])
        self.assertIn("kspec:kr:breaker:jinhung-jeb-e2s-20a-2p", text)
        self.assertIn("kspec:kr:breaker:seoul-sanjeon-seh-32-20a-2p", text)
        self.assertNotIn("kspec:kr:cable", text)
        self.assertIn("확인 2026-12-25", text)

    def test_43_search_specs_attribute_filters(self):
        res = self.call_tool("search_specs", {"category": "circuit-breaker",
                                               "filters": {"rated_current_a": 30, "poles": 2},
                                               "limit": 20})
        text = res["content"][0]["text"]
        self.assertIn("BS32d 30A", text)
        self.assertIn("ABE32Fb", text)
        self.assertNotIn("20A 2.5kA", text)
        res2 = self.call_tool("search_specs", {"category": "cable", "filters": {"max_price_krw": 1500}, "limit": 20})
        t2 = res2["content"][0]["text"]
        self.assertIn("tfr-cv-2_5sq-1c-1m", t2)
        self.assertNotIn("4c-1m", t2)

    def test_44_search_specs_gov_filters(self):
        res = self.call_tool("search_specs", {"query": "스마트공장"})
        self.assertIn("128526", res["content"][0]["text"])
        res2 = self.call_tool("search_specs", {"category": "gov-support", "filters": {"closing_within_days": 10}, "limit": 20})
        text = res2["content"][0]["text"]
        # D-10 이내 공고만 (예: 2026-12-28 마감 충남 시장개척단 D-3)
        self.assertIn("128527", text)
        self.assertNotIn("128540", text)  # D-59 제외
        res3 = self.call_tool("search_specs", {"category": "gov-support", "filters": {"status": "upcoming"}, "limit": 20})
        self.assertIn("128540", res3["content"][0]["text"])

    def test_45_compare_items(self):
        ids = ["kspec:kr:breaker:jinhung-jeb-e2s-20a-2p",
               "kspec:kr:breaker:seoul-sanjeon-seh-32-20a-2p",
               "kspec:kr:breaker:ls-electric-bs32d-20a-2p"]
        res = self.call_tool("compare_items", {"item_ids": ids})
        text = res["content"][0]["text"]
        self.assertFalse(res["isError"])
        header = [l for l in text.splitlines() if l.startswith("| 항목 |")][0]
        self.assertEqual(header.count("|"), 5)  # 항목 + 3열
        self.assertIn("rated_current_a", text)
        self.assertIn("breaking_capacity_ka", text)
        self.assertIn("최저 7,370원", text)
        self.assertIn("VAT 별도→7,920원", text)

    def test_46_compare_items_max_five(self):
        ids = [it.identity.id for it in self.items_by_cat["cable"][:7]]
        res = self.call_tool("compare_items", {"item_ids": ids})
        text = res["content"][0]["text"]
        self.assertIn("최대 5개", text)
        header = [l for l in text.splitlines() if l.startswith("| 항목 |")][0]
        self.assertEqual(header.count("|"), 7)  # 항목 + 5열
        ids_nonexist = self.call_tool("compare_items", {"item_ids": ["nope"]})
        self.assertTrue(ids_nonexist["isError"])
        self.assertIn("찾을 수 없는", ids_nonexist["content"][0]["text"])

    def test_47_get_provenance(self):
        res = self.call_tool("get_provenance", {"item_id": "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p"})
        text = res["content"][0]["text"]
        self.assertIn("신뢰등급: C", text)
        self.assertIn("verified_at", text)
        self.assertIn("https://www.imarket.co.kr/p/1040009200", text)
        self.assertIn("null_reason", text)
        self.assertIn("offers.lead_time_days", text)
        panel = self.call_tool("get_provenance", {"item_id": "kspec:kr:panel:yonggwang-yk-dist-s"})
        self.assertIn("신뢰등급: B", panel["content"][0]["text"])
        self.assertIn("나라장터", panel["content"][0]["text"])

    def test_48_prepare_rfq(self):
        res = self.call_tool("prepare_rfq", {"item_id": "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p",
                                              "quantity": 200, "delivery_area": "경기 성남시",
                                              "desired_lead_time_days": 7, "buyer_note": "납기 우선"})
        text = res["content"][0]["text"]
        self.assertRegex(text, r"RFQ ID: rfq-[0-9a-f]{8}")
        self.assertIn("요청 수량: 200 EA", text)
        self.assertIn("납품 지역: 경기 성남시", text)
        self.assertIn("전송되지 않았습니다", text)
        self.assertIn("참고 단가", text)
        self.assertIn("영스엠알오", text)
        # 같은 입력 → 같은 RFQ ID (멱등)
        res2 = self.call_tool("prepare_rfq", {"item_id": "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p", "quantity": 200})
        self.assertEqual(re.search(r"rfq-[0-9a-f]{8}", text).group(0), re.search(r"rfq-[0-9a-f]{8}", res2["content"][0]["text"]).group(0))
        # 공고 항목은 RFQ 대상 아님
        bad = self.call_tool("prepare_rfq", {"item_id": "kspec:kr:notice:kstartup-180030", "quantity": 1})
        self.assertTrue(bad["isError"])

    def test_49_jsonrpc_errors_and_batch(self):
        r = self.client.post("/mcp", content=b"{not json", headers={"Content-Type": "application/json"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], -32700)
        st, r2 = self.rpc("tools/call", {"name": "unknown_tool", "arguments": {}})
        self.assertEqual(r2["error"]["code"], -32602)
        st, r3 = self.rpc("no/such/method")
        self.assertEqual(r3["error"]["code"], -32601)
        r4 = self.client.post("/mcp", json={"id": 1, "method": "tools/list"})  # jsonrpc 누락
        self.assertEqual(r4.json()["error"]["code"], -32600)
        batch = [
            {"jsonrpc": "2.0", "id": 11, "method": "ping"},
            {"jsonrpc": "2.0", "id": 12, "method": "tools/list"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        ]
        r5 = self.client.post("/mcp", json=batch)
        self.assertEqual(r5.status_code, 200)
        arr = r5.json()
        self.assertEqual(len(arr), 2)
        self.assertEqual(arr[0]["id"], 11)
        self.assertEqual(arr[1]["id"], 12)
        bad_args = self.call_tool("search_specs", {"category": "nope"})
        self.assertTrue(bad_args["isError"])
        self.assertIn("unknown category", bad_args["content"][0]["text"])

    def test_50_openapi_and_health(self):
        r = self.client.get("/openapi.json")
        self.assertEqual(r.status_code, 200)
        paths = r.json()["paths"]
        for p in ("/mcp", "/compare/{category}", "/item/{item_id}", "/robots.txt", "/sitemap.xml", "/llms.txt",
                  "/.well-known/mcp.json", "/stats"):
            self.assertIn(p, paths)
        h = self.client.get("/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertEqual(h["items"], len(self.items))


# ==========================================================================
# 5. 토큰 절감 실측
# ==========================================================================

class TestTokenSavings(Base):
    def test_60_token_savings_measurement(self):
        savings: dict = {"tokenizer": TOKENIZER, "categories": {}, "items": {}}
        html_tokens_total = 0
        md_tokens_total = 0
        mcp_tokens_total = 0
        for slug in CATEGORIES:
            html = self.client.get(f"/compare/{slug}").text
            md = self.client.get(f"/compare/{slug}.md").text
            items = self.items_by_cat[slug]
            ids5 = [it.identity.id for it in items[:5]]
            res = self.call_tool("compare_items", {"item_ids": ids5})
            mcp_text = res["content"][0]["text"]
            q = {"circuit-breaker": "차단기", "cable": "전선", "distribution-panel": "분전반",
                 "smps": "SMPS", "terminal-block": "단자대", "magnetic-contactor": "전자접촉기",
                 "relay-timer": "릴레이", "protective-relay": "계전기", "inverter": "인버터",
                 "spd": "서지보호기", "gov-support": "지원사업"}[slug]
            res_s = self.call_tool("search_specs", {"query": q, "category": slug, "limit": 5})
            search_text = res_s["content"][0]["text"]
            h, m, mc, sc = count_tokens(html), count_tokens(md), count_tokens(mcp_text), count_tokens(search_text)
            html_tokens_total += h
            md_tokens_total += m
            mcp_tokens_total += mc
            savings["categories"][slug] = {
                "html_tokens": h, "markdown_tokens": m, "markdown_reduction_pct": round((1 - m / h) * 100, 1),
                "mcp_compare_tokens": mc, "mcp_compare_reduction_pct": round((1 - mc / h) * 100, 1),
                "mcp_search_tokens": sc, "mcp_search_reduction_pct": round((1 - sc / h) * 100, 1),
                "html_chars": len(html), "markdown_chars": len(md),
            }
            self.assertLess(m, h * 0.55, f"{slug}: 마크다운 미러가 HTML 대비 55% 미만이어야 함 ({m}/{h})")
            self.assertLess(mc, h * 0.30, f"{slug}: MCP compare 응답이 HTML 대비 30% 미만이어야 함 ({mc}/{h})")

        item_ratios = []
        for it in self.items:
            html = self.client.get(f"/item/{it.identity.id}").text
            md = self.client.get(f"/item/{it.identity.id}.md").text
            h, m = count_tokens(html), count_tokens(md)
            item_ratios.append((m / h, it.identity.id, h, m))
        item_ratios.sort()
        ratios = [r[0] for r in item_ratios]
        savings["items"] = {
            "n": len(item_ratios),
            "mean_markdown_to_html_pct": round(sum(ratios) / len(ratios) * 100, 1),
            "min_markdown_to_html_pct": round(min(ratios) * 100, 1),
            "max_markdown_to_html_pct": round(max(ratios) * 100, 1),
            "sample": [{"id": i, "html_tokens": h, "md_tokens": m, "ratio_pct": round(r * 100, 1)}
                       for r, i, h, m in item_ratios[:3] + item_ratios[-3:]],
        }
        savings["totals"] = {
            "html_tokens": html_tokens_total,
            "markdown_tokens": md_tokens_total,
            "markdown_reduction_pct": round((1 - md_tokens_total / html_tokens_total) * 100, 1),
            "mcp_compare_reduction_pct": round((1 - mcp_tokens_total / html_tokens_total) * 100, 1),
        }
        RESULTS["token_savings"] = savings

        for slug, v in savings["categories"].items():
            record_test(f"토큰절감 [{slug}] markdown −{v['markdown_reduction_pct']}% / MCP −{v['mcp_compare_reduction_pct']}%",
                        True, f"HTML {v['html_tokens']} → MD {v['markdown_tokens']} → MCP {v['mcp_compare_tokens']} tokens")
        record_test("토큰절감 item 페이지", True,
                    f"평균 {savings['items']['mean_markdown_to_html_pct']}% (min {savings['items']['min_markdown_to_html_pct']}% / max {savings['items']['max_markdown_to_html_pct']}%)")


# ==========================================================================
# 6. 배포 패키징 (Dockerfile · render.yaml · .dockerignore)
# ==========================================================================

class TestDeploymentPackaging(unittest.TestCase):
    def test_70_dockerfile_and_dockerignore(self):
        df = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}", df)
        self.assertIn("EXPOSE 8000", df)
        self.assertIn("HEALTHCHECK", df)
        self.assertIn("requirements.txt", df)
        di = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        for pat in (".venv/", "__pycache__/", "logs/"):
            self.assertIn(pat, di)
        req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        for pkg in ("fastapi", "uvicorn", "pydantic", "httpx", "beautifulsoup4", "lxml", "jinja2"):
            self.assertIn(pkg, req.lower())

    def test_71_render_yaml_free_web_service(self):
        ry = (ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertIn("type: web", ry)
        self.assertIn("runtime: python", ry)
        self.assertIn("plan: free", ry)
        self.assertRegex(ry, r"startCommand:\s*(?:python3 -m )?uvicorn server:app --host 0\.0\.0\.0 --port \$\{PORT:-8000\}")
        self.assertRegex(ry, r"healthCheckPath:\s*/health")
        self.assertIn("buildCommand:", ry)
        self.assertIn("G2B_SERVICE_KEY", ry)
        self.assertNotIn("\t", ry, "render.yaml 에 탭 문자 금지")

    def test_72_server_main_respects_port_env(self):
        src = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn('os.environ.get("PORT"', src)
        self.assertIn('os.environ.get("HOST"', src)


# ==========================================================================
# 7. configure_domain.py — 도메인·GitHub 계정 placeholder 치환/검증
# ==========================================================================

class TestConfigureDomain(unittest.TestCase):
    DOMAIN = "mcp.example-test.kr"
    DOMAIN2 = "spec.example-test.com"
    GH = "yeongmog"
    PLACEHOLDERS = ("mcp.kspechub.kr", "mcp.kspechub.example", "YOUR_GITHUB_USER")

    def _copy_project(self, tmp: Path, placeholder: bool = False) -> Path:
        import shutil

        shutil.copy2(ROOT / "indexnow.json", tmp / "indexnow.json")
        shutil.copytree(ROOT / "registry_manifest", tmp / "registry_manifest")
        if (ROOT / "domain_config.json").exists():
            shutil.copy2(ROOT / "domain_config.json", tmp / "domain_config.json")
        if placeholder:
            # 실제 도메인이 반영된 저장소에서도 미설정(placeholder) 상태를 재현한다
            self._reset_to_placeholder(tmp)
        return tmp

    def _reset_to_placeholder(self, tmp: Path) -> None:
        import base64

        state_path = tmp / "domain_config.json"
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
        dom = state.get("domain") or json.loads((tmp / "indexnow.json").read_text(encoding="utf-8"))["host"]
        gh = state.get("github_user")
        if not gh:
            name = json.loads((tmp / "registry_manifest/server.json").read_text(encoding="utf-8"))["name"]
            gh = name.split("/", 1)[0].split("io.github.", 1)[-1]
        targets = ("indexnow.json", "registry_manifest/server.json", "registry_manifest/install/mcp_config.json",
                   "registry_manifest/install/install_snippets.md", "registry_manifest/install/SKILL.md",
                   "registry_manifest/README.md", "registry_manifest/npx_bridge/index.js")
        for rel in targets:
            p = tmp / rel
            text = p.read_text(encoding="utf-8")
            text = text.replace(dom, "mcp.kspechub.kr").replace(gh, "YOUR_GITHUB_USER")
            p.write_text(text, encoding="utf-8")
        cfg = json.loads((tmp / "registry_manifest/install/mcp_config.json").read_text(encoding="utf-8"))
        raw = json.dumps(cfg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        dl = "cursor://anysphere.cursor-deeplink/mcp/install?name=kspechub&config=" + base64.b64encode(raw).decode("ascii")
        (tmp / "registry_manifest/install/cursor_deeplink.txt").write_text(dl, encoding="utf-8")
        if state_path.exists():
            state_path.unlink()

    def _run(self, tmp: Path, *args: str):
        import subprocess

        return subprocess.run([sys.executable, str(ROOT / "configure_domain.py"), "--root", str(tmp), *args],
                              capture_output=True, text=True, cwd=str(ROOT))

    def _snapshot(self, tmp: Path) -> dict[str, bytes]:
        files = ["indexnow.json", "domain_config.json", "registry_manifest/server.json",
                 "registry_manifest/install/mcp_config.json", "registry_manifest/install/cursor_deeplink.txt",
                 "registry_manifest/install/install_snippets.md", "registry_manifest/install/SKILL.md",
                 "registry_manifest/README.md", "registry_manifest/npx_bridge/index.js"]
        return {f: (tmp / f).read_bytes() for f in files if (tmp / f).exists()}

    def test_73_dry_run_reports_without_writing(self):
        import tempfile

        real_before = (ROOT / "indexnow.json").read_bytes()
        with tempfile.TemporaryDirectory() as td:
            tmp = self._copy_project(Path(td))
            before = self._snapshot(tmp)
            p = self._run(tmp, "--domain", self.DOMAIN, "--github-user", self.GH)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("DRY-RUN", p.stdout)
            self.assertIn("IndexNow 페이로드 통과", p.stdout)
            self.assertEqual(before, self._snapshot(tmp), "dry-run 은 파일을 바꾸면 안 됨")
        self.assertEqual(real_before, (ROOT / "indexnow.json").read_bytes(), "실제 프로젝트 파일이 바뀌면 안 됨")

    def test_74_apply_replaces_placeholders_and_check_passes(self):
        import base64
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            tmp = self._copy_project(Path(td))
            p = self._run(tmp, "--domain", f"https://{self.DOMAIN}/", "--github-user", "@" + self.GH, "--apply")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("쓰기 완료", p.stdout)
            self.assertIn("사후 검증", p.stdout)

            idx = json.loads((tmp / "indexnow.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["host"], self.DOMAIN)
            self.assertEqual(idx["key_location"], f"https://{self.DOMAIN}/{idx['key']}.txt")
            srv = json.loads((tmp / "registry_manifest/server.json").read_text(encoding="utf-8"))
            self.assertEqual(srv["name"], f"io.github.{self.GH}/kspechub")
            self.assertEqual(srv["repository"]["url"], f"https://github.com/{self.GH}/kspechub")
            self.assertEqual(srv["remotes"][0]["url"], f"https://{self.DOMAIN}/mcp")
            cfg = json.loads((tmp / "registry_manifest/install/mcp_config.json").read_text(encoding="utf-8"))
            self.assertEqual(cfg["mcpServers"]["kspechub"]["url"], f"https://{self.DOMAIN}/mcp")
            dl = (tmp / "registry_manifest/install/cursor_deeplink.txt").read_text(encoding="utf-8").strip()
            decoded = json.loads(base64.b64decode(dl.split("config=", 1)[1]).decode())
            self.assertEqual(decoded, cfg)
            for rel in ("registry_manifest/install/install_snippets.md", "registry_manifest/install/SKILL.md",
                        "registry_manifest/npx_bridge/index.js"):
                text = (tmp / rel).read_text(encoding="utf-8")
                self.assertIn(f"https://{self.DOMAIN}/mcp", text, rel)
            # placeholder 잔존 없음 (JSON·텍스트 전체)
            for rel in ("indexnow.json", "registry_manifest/server.json", "registry_manifest/install/mcp_config.json",
                        "registry_manifest/install/cursor_deeplink.txt", "registry_manifest/install/install_snippets.md",
                        "registry_manifest/install/SKILL.md", "registry_manifest/README.md",
                        "registry_manifest/npx_bridge/index.js"):
                text = (tmp / rel).read_text(encoding="utf-8")
                for tok in self.PLACEHOLDERS:
                    self.assertNotIn(tok, text, f"{rel} 에 placeholder {tok} 잔존")

            c = self._run(tmp, "--check")
            self.assertEqual(c.returncode, 0, c.stdout + c.stderr)
            self.assertNotIn("[FAIL]", c.stdout)
            self.assertIn("통과", c.stdout)

    def test_75_invalid_inputs_rejected(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            tmp = self._copy_project(Path(td), placeholder=True)
            for bad in (["--domain", "not a domain", "--github-user", self.GH],
                        ["--domain", "https://x.example.kr/path", "--github-user", self.GH],
                        ["--domain", self.DOMAIN, "--github-user", "bad--user"]):
                p = self._run(tmp, *bad)
                self.assertEqual(p.returncode, 1, f"{bad} → {p.stdout}")
                self.assertIn("오류", p.stdout)
            # 필수 인자 누락
            p = self._run(tmp)
            self.assertEqual(p.returncode, 1)

    def test_76_reconfigure_idempotent_to_new_domain(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            tmp = self._copy_project(Path(td))
            p1 = self._run(tmp, "--domain", self.DOMAIN, "--github-user", self.GH, "--apply")
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)
            p2 = self._run(tmp, "--domain", self.DOMAIN2, "--github-user", self.GH, "--apply")
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            idx = json.loads((tmp / "indexnow.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["host"], self.DOMAIN2)
            self.assertEqual(idx["key_location"], f"https://{self.DOMAIN2}/{idx['key']}.txt")
            for rel in ("registry_manifest/server.json", "registry_manifest/install/mcp_config.json",
                        "registry_manifest/install/install_snippets.md", "registry_manifest/install/SKILL.md",
                        "registry_manifest/npx_bridge/index.js"):
                text = (tmp / rel).read_text(encoding="utf-8")
                self.assertIn(f"https://{self.DOMAIN2}/mcp", text, rel)
                self.assertNotIn(self.DOMAIN, text, f"{rel} 에 이전 도메인 잔존")
            c = self._run(tmp, "--domain", self.DOMAIN2, "--github-user", self.GH, "--check")
            self.assertEqual(c.returncode, 0, c.stdout + c.stderr)

    def test_77_check_detects_unconfigured_placeholders(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            tmp = self._copy_project(Path(td), placeholder=True)
            # 아직 설정 안 된 상태에서는 placeholder 를 잡아내고 실패해야 한다
            c = self._run(tmp, "--check")
            self.assertEqual(c.returncode, 1, c.stdout)
            self.assertIn("[FAIL]", c.stdout)
            self.assertIn("placeholder 잔존 없음", c.stdout)


# ==========================================================================
# 8. 조달청 나라장터 OpenAPI (G2B_SERVICE_KEY) 스캐폴딩
# ==========================================================================

class TestG2BOpenAPI(unittest.TestCase):
    def test_78_missing_key_falls_back_without_network(self):
        import collector

        def boom(url, params):  # 키가 없으면 호출되면 안 된다
            raise AssertionError("transport must not be called without key")

        log: list = []
        recs = collector.collect_g2b(service_key="", transport=boom, log=log)
        self.assertEqual(recs, [])
        self.assertEqual(log[0]["outcome"], "skipped_missing_key")

        # collect_all 오프라인 재구성: 기존 수집 그대로(49 raw → 45 items) + G2B 건너뜀 기록
        saved = os.environ.pop("G2B_SERVICE_KEY", None)
        try:
            raw, cl = collector.collect_all(offline=True)
        finally:
            if saved is not None:
                os.environ["G2B_SERVICE_KEY"] = saved
        self.assertEqual(len(raw), 457)
        self.assertEqual(len(build_db(raw).items), 447)
        self.assertFalse(cl["g2b_openapi"]["enabled"])
        self.assertEqual(cl["g2b_openapi"]["records"], 0)
        self.assertTrue(any(r.get("key") == "g2b_openapi" and r.get("outcome") == "skipped_missing_key"
                            for r in cl["requests"]))
        self.assertTrue(any("조달청 나라장터 OpenAPI" in b["source"] for b in cl["blocked_or_skipped"]))

    def test_79_key_present_fetches_and_promotes_trust_grade_A(self):
        import collector

        calls: list = []
        rows = [
            {"prdctClsfcNoNm": "누전차단기", "prdctSpecNm": "진흥전기 JEB-E2S 20A 2.5kA 2P2E", "prdctUnit": "개",
             "prdctUprc": 6150, "cntrctCorpNm": "한국전기주식회사", "cntrctCorpBizno": "1234567890",
             "prdctIdntNo": "22400001", "cntrctMthdNm": "다수공급자계약", "cntrctNo": "R26TA001",
             "cntrctBgnDate": "2026-01-01", "cntrctEndDate": "2026-12-31"},
            {"prdctClsfcNoNm": "누전차단기", "prdctSpecNm": "서울산전 SEH-32 20A 2.5kA 2P", "prdctUnit": "개",
             "prdctUprc": "6,600", "cntrctCorpNm": "대한전기", "cntrctCorpBizno": "9998887777", "prdctIdntNo": "22400002"},
            {"prdctClsfcNoNm": "사무용품", "prdctSpecNm": "볼펜 0.5mm", "prdctUprc": 500},  # 대상 카테고리 아님 → 제외
        ]
        payload = {"response": {"header": {"resultCode": "00", "resultMsg": "NORMAL_CODE"},
                               "body": {"items": {"item": rows}, "totalCount": 3}}}

        def transport(url, params):
            calls.append((url, params))
            return 200, payload

        env = {"G2B_OPERATIONS": "mas", "G2B_QUERY_NAMES": "누전차단기", "G2B_MAX_PAGES": "1"}
        from unittest.mock import patch

        log: list = []
        with patch.dict(os.environ, env):
            recs = collector.collect_g2b(service_key="KEY%2B123%2Fabc%3D%3D", transport=transport, log=log)
        self.assertEqual(len(calls), 1)
        url, params = calls[0]
        self.assertTrue(url.endswith("/getMASCntrctPrdctInfoList"))
        self.assertEqual(params["serviceKey"], "KEY+123/abc==", "이미 인코딩된 키는 한 번 풀어서 넘김")
        self.assertEqual(params["inqryDiv"], 1)
        self.assertEqual(len(recs), 2)
        r0 = recs[0]
        self.assertEqual(r0["category"], "circuit-breaker")
        self.assertEqual(r0["trust_grade"], "A")
        self.assertEqual(r0["source_kind"], "public_api")
        self.assertEqual(r0["price_type"], "g2b_mas_contract")
        self.assertEqual(r0["brand"], "진흥전기")
        self.assertEqual(r0["mpn"], "JEB-E2S")
        self.assertEqual(r0["price_krw"], 6150)
        self.assertEqual(r0["unit"], "EA")
        self.assertIsNone(r0["vat_included"])
        self.assertIn("offers.vat_included", r0["null_reason"])
        self.assertEqual(r0["identifiers"]["g2b_item_id"], "22400001")
        self.assertEqual(r0["identifiers"]["g2b_contract_no"], "R26TA001")
        self.assertEqual(recs[1]["price_krw"], 6600)
        self.assertEqual(recs[1]["mpn"], "SEH-32")
        # 로그·source_url 어디에도 serviceKey 원문이 남지 않는다
        blob = json.dumps(log, ensure_ascii=False) + json.dumps(recs, ensure_ascii=False)
        self.assertNotIn("KEY+123", blob)
        self.assertNotIn("KEY%2B", blob)
        self.assertNotIn("serviceKey", blob)

        # 기존 소매 레코드와 병합 → 신뢰등급 C → A 승격 + 공식 오퍼 추가
        existing = json.loads((ROOT / "data/raw_records.json").read_text(encoding="utf-8"))
        db = build_db(existing + recs)
        by_id = {it.identity.id: it for it in db.items}
        jeb = by_id["kspec:kr:breaker:jinhung-jeb-e2s-20a-2p"]
        self.assertEqual(jeb.provenance_and_trust.trust_grade, "A")
        self.assertTrue(any(o.source_kind == "public_api" and o.price_type == "g2b_mas_contract"
                            and o.price_krw == 6150 for o in jeb.offers))
        seh = by_id["kspec:kr:breaker:seoul-sanjeon-seh-32-20a-2p"]
        self.assertEqual(seh.provenance_and_trust.trust_grade, "A")
        self.assertIn(6600, [o.price_krw for o in seh.offers])

    def test_80_api_error_and_http_error_do_not_crash(self):
        import collector

        err_payload = {"OpenAPI_ServiceResponse": {"cmmMsgHeader": {
            "errMsg": "SERVICE ERROR", "returnAuthMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR", "returnReasonCode": "30"}}}
        from unittest.mock import patch

        log: list = []
        with patch.dict(os.environ, {"G2B_OPERATIONS": "mas", "G2B_QUERY_NAMES": "누전차단기", "G2B_MAX_PAGES": "1"}):
            recs = collector.collect_g2b(service_key="k" * 20, transport=lambda u, p: (200, err_payload), log=log)
            self.assertEqual(recs, [])
            self.assertEqual(log[0]["outcome"], "api_error")
            self.assertIn("SERVICE_KEY_IS_NOT_REGISTERED_ERROR", log[0]["resultCode"])

            log2: list = []
            recs2 = collector.collect_g2b(service_key="k" * 20, transport=lambda u, p: (500, {}), log=log2)
            self.assertEqual(recs2, [])
            self.assertEqual(log2[0]["outcome"], "http_500")

            log3: list = []
            recs3 = collector.collect_g2b(service_key="k" * 20,
                                          transport=lambda u, p: (_ for _ in ()).throw(RuntimeError("timeout")), log=log3)
            self.assertEqual(recs3, [])
            self.assertEqual(log3[0]["outcome"], "error")

    def test_81_g2b_parse_helpers(self):
        import collector

        self.assertEqual(collector._g2b_category("누전차단기", "20A"), "circuit-breaker")
        self.assertEqual(collector._g2b_category("분전반용차단기", "30A"), "circuit-breaker")
        self.assertEqual(collector._g2b_category("분전반", "20회로"), "distribution-panel")
        self.assertEqual(collector._g2b_category("전력케이블", "TFR-CV 2.5SQ 4C"), "cable")
        self.assertEqual(collector._g2b_category("직류전원장치", "SMPS 24V 5A"), "smps")
        self.assertEqual(collector._g2b_category("단자대", "20A 20P"), "terminal-block")
        self.assertIsNone(collector._g2b_category("사무용품", "볼펜"))
        self.assertEqual(collector._g2b_guess_mpn("진흥전기 JEB-E2S 20A 2.5kA 2P2E"), "JEB-E2S")
        self.assertEqual(collector._g2b_guess_mpn("서울산전 SEH-32 20A 2.5kA 2P"), "SEH-32")
        self.assertEqual(collector._g2b_guess_mpn("LS일렉트릭 BS32d 15A 2.5kA 2P"), "BS32d")
        self.assertEqual(collector._g2b_guess_mpn("용광전기 YK-DIST-S 20회로"), "YK-DIST-S")
        self.assertIsNone(collector._g2b_guess_mpn("20A 2.5kA 2P 50AF"))
        self.assertEqual(collector._g2b_unit("개"), "EA")
        self.assertEqual(collector._g2b_unit("미터"), "M")
        items, meta = collector._g2b_extract_items({"response": {"header": {"resultCode": "00"},
                                                                  "body": {"items": {"item": {"a": 1}}, "totalCount": "1"}}})
        self.assertEqual(items, [{"a": 1}])
        self.assertEqual(meta["totalCount"], 1)
        self.assertEqual(collector._g2b_extract_items({"response": {"header": {"resultCode": "00"}, "body": {"items": ""}}})[0], [])


# ==========================================================================
# 9. 유입 통계(/stats) — 봇 분류·SQLite 집계·프라이버시
# ==========================================================================

class TestStats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._dir = tempfile.TemporaryDirectory(prefix="kspec_stats_test_")
        cls.db_path = Path(cls._dir.name) / "stats.sqlite3"
        cls.app = server.create_app(base_url_override=BASE, stats_db_path=cls.db_path)
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls._dir.cleanup()

    def setUp(self):
        self.app.state.stats.reset()

    def test_90_bot_and_surface_classification(self):
        self.assertEqual(classify_bot("Mozilla/5.0 (compatible; OAI-SearchBot/1.0; +https://openai.com)"), "OAI-SearchBot")
        self.assertEqual(classify_bot("ChatGPT-User/1.0"), "ChatGPT-User")
        self.assertEqual(classify_bot("Mozilla/5.0 (compatible; PerplexityBot/1.0)"), "PerplexityBot")
        self.assertEqual(classify_bot("ClaudeBot/1.0"), "ClaudeBot")
        self.assertEqual(classify_bot("Mozilla/5.0 (compatible; Claude-SearchBot/1.0)"), "Claude-SearchBot")
        self.assertEqual(classify_bot("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"), "Googlebot")
        self.assertEqual(classify_bot("Mozilla/5.0 (compatible; Yeti/1.1; +https://naver.me/spd)"), "Yeti")
        self.assertEqual(classify_bot("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)"), "Bingbot")
        self.assertEqual(classify_bot("kspechub-mcp/0.1"), "MCP_Client")
        self.assertEqual(classify_bot("python-httpx/0.27", "/mcp"), "MCP_Client")
        self.assertEqual(classify_bot("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36"), "Human/Browser")
        self.assertEqual(classify_bot("curl/8.4.0", "/llms.txt"), "API/CLI")
        self.assertEqual(classify_surface("/compare/circuit-breaker"), ("compare", "circuit-breaker", None))
        self.assertEqual(classify_surface("/compare/spd.md"), ("compare", "spd", None))
        self.assertEqual(classify_surface("/item/kspec:kr:breaker:x.md"), ("item", None, "kspec:kr:breaker:x"))
        self.assertEqual(classify_surface("/llms.txt")[0], "llms")
        self.assertEqual(classify_surface("/mcp")[0], "mcp")
        self.assertEqual(category_from_item_id("kspec:kr:breaker:x"), "circuit-breaker")
        self.assertEqual(category_from_item_id("kspec:kr:prelay:x"), "protective-relay")
        self.assertIsNone(classify_surface("/stats")[0])
        self.assertIsNone(classify_surface("/health")[0])

    def test_91_tracking_and_json_summary(self):
        self.client.get("/compare/circuit-breaker", headers={"User-Agent": "Mozilla/5.0 (compatible; Yeti/1.1)"})
        self.client.get("/compare/circuit-breaker.md", headers={"User-Agent": "Mozilla/5.0 (compatible; OAI-SearchBot/1.0)"})
        self.client.get("/item/kspec:kr:breaker:seoul-sanjeon-seh-32-20a-2p",
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/131 Safari/537.36"})
        self.client.get("/llms.txt", headers={"User-Agent": "PerplexityBot/1.0"})
        self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": "search_specs", "arguments": {"query": "차단기 20A"}}},
                         headers={"User-Agent": "kspechub-mcp/0.1"})
        self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                         headers={"User-Agent": "kspechub-mcp/0.1"})
        # 추적 대상이 아닌 요청은 집계되지 않는다
        self.client.get("/health")
        self.client.get("/")
        r = self.client.get("/stats?format=json")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["total_hits"], 6)
        self.assertEqual(d["by_bot"]["Yeti"], 1)
        self.assertEqual(d["by_bot"]["OAI-SearchBot"], 1)
        self.assertEqual(d["by_bot"]["PerplexityBot"], 1)
        self.assertEqual(d["by_bot"]["Human/Browser"], 1)
        self.assertEqual(d["by_bot"]["MCP_Client"], 2)
        self.assertEqual(d["by_surface"]["compare"], 2)
        self.assertEqual(d["by_surface"]["item"], 1)
        self.assertEqual(d["by_surface"]["llms"], 1)
        self.assertEqual(d["by_surface"]["mcp"], 2)
        cats = {c["category"]: c["hits"] for c in d["top_categories"]}
        # 비교 페이지 2건 + 해당 카테고리 품목 페이지 1건
        self.assertEqual(cats["circuit-breaker"], 3)
        self.assertEqual(d["top_items"][0]["item_id"], "kspec:kr:breaker:seoul-sanjeon-seh-32-20a-2p")
        self.assertEqual(d["top_items"][0]["category"], "circuit-breaker")
        self.assertEqual(d["mcp"]["requests"], 2)
        self.assertEqual(d["mcp"]["by_method"].get("tools/call"), 1)
        self.assertEqual(d["mcp"]["by_method"].get("tools/list"), 1)
        self.assertEqual(d["mcp"]["tools"].get("search_specs"), 1)
        self.assertEqual(len(d["by_day"]), 1)
        self.assertEqual(d["by_day"][0]["total"], 6)
        self.assertEqual(len(d["recent"]), 6)

    def test_91b_cumulative_seed_with_session(self):
        # Day 6 선행: data/stats_seed.json(누적 시드) + 이번 세션 = 누적 기준
        d = self.client.get("/stats?format=json").json()
        cum = d["cumulative"]
        self.assertTrue(cum["seed_loaded"])
        self.assertEqual(cum["seed_as_of"], "2026-12-27T16:17:00+09:00")
        self.assertEqual(cum["total_hits"], 152 + d["total_hits"])
        self.assertEqual(cum["mcp_requests"], 148 + d["mcp"]["requests"])
        html = self.client.get("/stats").text
        self.assertIn("이번 배포 세션", html)
        self.assertIn("누적 기준", html)
        self.assertIn("시드 기준 2026-12-27T16:17:00+09:00", html)

    def test_92_html_page_and_privacy(self):
        import sqlite3

        self.client.get("/compare/smps", headers={"User-Agent": "Mozilla/5.0 (compatible; ClaudeBot/1.0)"})
        r = self.client.get("/stats")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers["content-type"])
        self.assertIn("noindex", r.text)
        self.assertIn("ClaudeBot", r.text)
        # 저장소에는 봇 그룹·경로·시각만 — IP·User-Agent 원문 컬럼이 없다
        conn = sqlite3.connect(str(self.db_path))
        cols = [row[1] for row in conn.execute("PRAGMA table_info(hits)")]
        conn.close()
        self.assertEqual(sorted(cols), sorted(["id", "ts", "date", "bot", "surface", "path", "category",
                                                "item_id", "status", "mcp_method", "mcp_tool"]))
        self.assertNotIn("ua", cols)
        self.assertNotIn("ip", cols)
        js = self.client.get("/stats?format=json&days=7").json()
        self.assertEqual(js["days"], 7)
        self.assertGreaterEqual(js["total_hits"], 1)
        self.assertIn("privacy_note", js)

    def test_93_robots_disallow_stats(self):
        txt = self.client.get("/robots.txt").text
        self.assertIn("Disallow: /stats", txt)
        for bot in ("OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "Googlebot", "Yeti"):
            self.assertRegex(txt, rf"User-agent: {re.escape(bot)}\s*\nAllow: /", f"robots.txt 에 {bot} Allow: / 유지")


# ==========================================================================
# 10. 검색엔진 소유확인 메타 태그 (google / bing / naver)
# ==========================================================================

class TestVerificationMeta(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.pop(k, None) for k in server.VERIFICATION_ENV}

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_95_default_meta_tags_in_head(self):
        from unittest.mock import patch

        with patch.object(server, "VERIFICATION_FILE", ROOT / "no-such-verification.json"):
            meta = server.verification_meta()
            self.assertEqual(meta["google-site-verification"], "NxLexoJlmF12vnTMy8Kn2vk2HNR3s90YPlAMnMA6sS0")
            self.assertEqual(meta["msvalidate.01"], "8D2180163C8D604B8740A501BA4C561F")
            self.assertEqual(meta["naver-site-verification"], "f6589f6a4f101236fdbfc1f90511877fc2c3c435")
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(base_url_override=BASE, stats_db_path=Path(td) / "s.db")
                c = TestClient(app)
                for path in ("/", "/compare/smps", "/item/kspec:kr:breaker:jinhung-jeb-e2s-20a-2p", "/stats"):
                    head = c.get(path).text.split("</head>")[0]
                    self.assertIn('<meta name="google-site-verification" content="NxLexoJlmF12vnTMy8Kn2vk2HNR3s90YPlAMnMA6sS0">', head, path)
                    self.assertIn('<meta name="msvalidate.01" content="8D2180163C8D604B8740A501BA4C561F">', head, path)
                    self.assertIn('<meta name="naver-site-verification" content="f6589f6a4f101236fdbfc1f90511877fc2c3c435">', head, path)

    def test_96_env_overrides_and_json_fallback(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            vf = Path(td) / "verification_meta.json"
            vf.write_text(json.dumps({"google": "JSON-GOOGLE", "msvalidate.01": "JSON-BING",
                                      "naver-site-verification": "JSON-NAVER"}), encoding="utf-8")
            with patch.object(server, "VERIFICATION_FILE", vf):
                meta = server.verification_meta()
                self.assertEqual(meta["google-site-verification"], "JSON-GOOGLE")
                self.assertEqual(meta["msvalidate.01"], "JSON-BING")
                self.assertEqual(meta["naver-site-verification"], "JSON-NAVER")
                os.environ["GOOGLE_SITE_VERIFICATION"] = "ENV-GOOGLE"
                try:
                    meta2 = server.verification_meta()
                finally:
                    os.environ.pop("GOOGLE_SITE_VERIFICATION", None)
                self.assertEqual(meta2["google-site-verification"], "ENV-GOOGLE")  # 환경변수 우선
                self.assertEqual(meta2["msvalidate.01"], "JSON-BING")

    def test_97_unset_defaults_render_nothing(self):
        from unittest.mock import patch

        with patch.object(server, "VERIFICATION_DEFAULTS", {}), \
             patch.object(server, "VERIFICATION_FILE", ROOT / "no-such-verification.json"):
            with tempfile.TemporaryDirectory() as td:
                app = server.create_app(base_url_override=BASE, stats_db_path=Path(td) / "s.db")
                html = TestClient(app).get("/").text
                self.assertNotIn("google-site-verification", html)
                self.assertNotIn("msvalidate.01", html)
                self.assertNotIn("naver-site-verification", html)


# ==========================================================================
# 11. 광고 슬롯 · ads.txt · 심사 필수 페이지 (/about · /privacy)
# ==========================================================================

class TestAdsAndLegalPages(unittest.TestCase):
    ENV_KEYS = ("ADSENSE_CLIENT_ID", "ADSENSE_SLOT_ID", "ADS_TXT_CONTENT")
    ITEM_ID = "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p"
    FORBIDDEN = ("adsbygoogle", "googlesyndication", "pagead2", "data-ad-client", "data-ad-slot",
                 "ad-slot", "광고·제휴 안내", "google-adsense-account")

    def setUp(self):
        from unittest.mock import patch

        self._env = {k: os.environ.pop(k, None) for k in self.ENV_KEYS}
        self._cfg = patch.object(server, "AD_CONFIG_FILE", ROOT / "no-such-ad-config.json")
        self._cfg.start()
        self._td = tempfile.TemporaryDirectory(prefix="kspec_ads_")
        app = server.create_app(base_url_override=BASE,
                                stats_db_path=Path(self._td.name) / "stats.sqlite3")
        self.client = TestClient(app)

    def tearDown(self):
        self._cfg.stop()
        self._td.cleanup()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _enable_ads(self):
        os.environ["ADSENSE_CLIENT_ID"] = "ca-pub-1234567890123456"
        os.environ["ADSENSE_SLOT_ID"] = "1234567890"

    def test_98_ads_txt_comment_when_unconfigured(self):
        r = self.client.get("/ads.txt")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/plain", r.headers["content-type"])
        body = r.text
        self.assertTrue(body.startswith("#"))
        self.assertIn("K-SpecHub ads.txt", body)
        self.assertIn("ADSENSE_CLIENT_ID", body)
        self.assertNotIn("google.com,", body)
        self.assertNotIn("<html", body.lower())

    def test_99_ads_txt_env_content_and_client_id_line(self):
        os.environ["ADS_TXT_CONTENT"] = "google.com, pub-0000000000000000, DIRECT, f08c47fec0942fa0"
        r = self.client.get("/ads.txt")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.text.strip(), "google.com, pub-0000000000000000, DIRECT, f08c47fec0942fa0")
        self.assertTrue(r.text.endswith("\n"))
        # ADS_TXT_CONTENT 가 없으면 ADSENSE_CLIENT_ID 에서 google.com 라인을 자동 생성
        os.environ.pop("ADS_TXT_CONTENT", None)
        os.environ["ADSENSE_CLIENT_ID"] = "ca-pub-1234567890123456"
        body = self.client.get("/ads.txt").text
        self.assertIn("google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0", body)
        # pub- 접두만 넣어도 동일하게 정규화
        os.environ["ADSENSE_CLIENT_ID"] = "pub-1234567890123456"
        self.assertIn("google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0", self.client.get("/ads.txt").text)

    def test_100_about_and_privacy_pages_and_footer_links(self):
        about = self.client.get("/about")
        self.assertEqual(about.status_code, 200)
        self.assertIn("text/html", about.headers["content-type"])
        self.assertIn("서비스 소개", about.text)
        self.assertIn("데이터 출처 원칙", about.text)
        self.assertIn("신뢰등급", about.text)
        self.assertIn("id=\"contact\"", about.text)
        self.assertIn("운영자 연락처", about.text)
        self.assertIn('<link rel="canonical" href="https://kspechub.test/about">', about.text)
        # Glama MCP 커넥터 백링크 (awesome-remote-mcp-servers PR 요건)
        self.assertIn("https://glama.ai/mcp/connectors/io.github.kyh0947-cpu/kspechub", about.text)
        self.assertIn("https://glama.ai/mcp/connectors/io.github.kyh0947-cpu/kspechub", self.client.get("/").text)

        privacy = self.client.get("/privacy")
        self.assertEqual(privacy.status_code, 200)
        self.assertIn("text/html", privacy.headers["content-type"])
        self.assertIn("개인정보처리방침", privacy.text)
        self.assertIn("IP 주소", privacy.text)
        self.assertIn("쿠키", privacy.text)
        self.assertIn("Google AdSense", privacy.text)
        self.assertIn("운영자 연락처", privacy.text)
        self.assertIn('<link rel="canonical" href="https://kspechub.test/privacy">', privacy.text)

        # 푸터에 /about · /privacy 링크가 모든 HTML 페이지에 달려 있다
        for path in ("/", "/compare/smps", f"/item/{self.ITEM_ID}", "/stats", "/about", "/privacy"):
            html = self.client.get(path).text
            self.assertIn(f'href="{BASE}/about"', html, path)
            self.assertIn(f'href="{BASE}/privacy"', html, path)

    def test_101_sitemap_lists_about_and_privacy(self):
        r = self.client.get("/sitemap.xml")
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"<loc>{BASE}/about</loc>", r.text)
        self.assertIn(f"<loc>{BASE}/privacy</loc>", r.text)
        # 기존 표면 유지
        self.assertIn(f"<loc>{BASE}/compare/smps</loc>", r.text)
        self.assertIn(f"<loc>{BASE}/llms.txt</loc>", r.text)

    def test_102_adsense_env_renders_head_script_and_slots(self):
        self._enable_ads()
        for path in ("/compare/smps", f"/item/{self.ITEM_ID}", "/compare/gov-support"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            head, body = r.text.split("</head>", 1)
            self.assertIn('<meta name="google-adsense-account" content="ca-pub-1234567890123456">', head, path)
            self.assertIn('src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1234567890123456"', head, path)
            self.assertIn('crossorigin="anonymous"', head, path)
            self.assertIn('class="adsbygoogle"', body, path)
            self.assertEqual(body.count('<ins class="adsbygoogle"'), 2, f"{path}: 중간·하단 2개 슬롯")
            self.assertIn('data-ad-client="ca-pub-1234567890123456"', body, path)
            self.assertIn('data-ad-slot="1234567890"', body, path)
            self.assertIn('data-ad-format="auto"', body, path)
            self.assertEqual(body.count("(adsbygoogle = window.adsbygoogle || []).push({});"), 2, path)
            self.assertNotIn("광고 게재 설정 전 안내 영역", body, path)

    def test_103_placeholder_when_unconfigured_and_no_script(self):
        for path in ("/compare/smps", f"/item/{self.ITEM_ID}"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            html = r.text
            self.assertNotIn("googlesyndication", html, path)
            self.assertNotIn("adsbygoogle", html, path)
            self.assertNotIn("data-ad-client", html, path)
            self.assertNotIn("google-adsense-account", html, path)
            # 레이아웃 검증용 플레이스홀더가 중간·하단 2곳에 깔끔하게 표시된다
            self.assertEqual(html.count('class="ad-slot ad-placeholder"'), 2, path)
            self.assertEqual(html.count("이 영역은 광고·파트너십 슬롯입니다"), 2, path)
            self.assertEqual(html.count("광고·제휴 안내"), 2, path)

    def test_104_ad_config_json_fallback_and_env_priority(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "ad_config.json"
            cfg.write_text(json.dumps({"client_id": "pub-9998887776665555", "slot_id": "777"}), encoding="utf-8")
            with patch.object(server, "AD_CONFIG_FILE", cfg):
                c = server.ad_config()
                self.assertEqual(c["client_id"], "ca-pub-9998887776665555")
                self.assertEqual(c["slot_id"], "777")
                self.assertTrue(c["enabled"])
                html = self.client.get("/compare/smps").text
                self.assertIn("adsbygoogle.js?client=ca-pub-9998887776665555", html)
                self.assertIn('data-ad-slot="777"', html)
                self.assertIn("google.com, pub-9998887776665555, DIRECT, f08c47fec0942fa0",
                              self.client.get("/ads.txt").text)
                # 환경변수가 ad_config.json 보다 우선
                os.environ["ADSENSE_CLIENT_ID"] = "ca-pub-1111222233334444"
                os.environ["ADSENSE_SLOT_ID"] = "888"
                c2 = server.ad_config()
                self.assertEqual(c2["client_id"], "ca-pub-1111222233334444")
                self.assertEqual(c2["slot_id"], "888")
        # 클라이언트 ID만 있고 슬롯 ID가 없으면 Auto Ads 스크립트만, ins 는 출력하지 않는다
        os.environ.pop("ADSENSE_SLOT_ID", None)
        os.environ["ADSENSE_CLIENT_ID"] = "ca-pub-1234567890123456"
        html = self.client.get("/compare/smps").text
        self.assertIn("adsbygoogle.js?client=ca-pub-1234567890123456", html)
        self.assertNotIn('<ins class="adsbygoogle"', html)
        self.assertIn("광고·제휴 안내", html)

    def test_105_ai_surfaces_never_get_ads(self):
        self._enable_ads()
        responses: list[tuple[str, str]] = []
        for path in ("/compare/smps.md", f"/item/{self.ITEM_ID}.md", "/llms.txt", "/llms-full.txt",
                     "/data/items.json", "/robots.txt", "/sitemap.xml", "/.well-known/mcp.json", "/health",
                     "/stats", "/stats?format=json", "/"):
            responses.append((path, self.client.get(path).text))
        responses.append(("compare Accept md", self.client.get("/compare/smps", headers={"Accept": "text/markdown"}).text))
        responses.append(("item Accept md", self.client.get(f"/item/{self.ITEM_ID}", headers={"Accept": "text/markdown"}).text))
        rpc_list = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        responses.append(("mcp tools/list", rpc_list.text))
        rpc_call = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                              "params": {"name": "search_specs", "arguments": {"query": "차단기", "limit": 2}}})
        responses.append(("mcp tools/call", rpc_call.text))
        for name, text in responses:
            for tok in self.FORBIDDEN:
                self.assertNotIn(tok, text, f"{name} 에 광고 흔적({tok})이 있으면 안 된다")
        # AI용 미러는 광고 없는 평문이어야 한다
        self.assertTrue(self.client.get("/compare/smps.md").text.startswith("# "))
        self.assertTrue(self.client.get("/llms.txt").text.startswith("# K-SpecHub"))

    def test_106_home_about_privacy_stats_no_ads_even_when_enabled(self):
        self._enable_ads()
        for path in ("/", "/about", "/privacy", "/stats"):
            html = self.client.get(path).text
            for tok in ("adsbygoogle", "googlesyndication", "pagead2", "data-ad-client", "data-ad-slot",
                        "ad-slot", "google-adsense-account"):
                self.assertNotIn(tok, html, f"{path} 에 광고 스크립트/슬롯({tok})이 있으면 안 된다")


# ==========================================================================
# 12. 쿠팡파트너스 제휴 슬롯 · 공정위 고지 · 실무 가이드 · AI 제휴 링크
# ==========================================================================

class TestCoupangAndGuides(unittest.TestCase):
    ENV_KEYS = ("COUPANG_BANNER_HTML", "COUPANG_PARTNERS_ID", "COUPANG_AFFILIATE_LINKS",
                "ADSENSE_CLIENT_ID", "ADSENSE_SLOT_ID", "ADS_TXT_CONTENT")
    ITEM_ID = "kspec:kr:breaker:jinhung-jeb-e2s-20a-2p"
    ITEM_ID2 = "kspec:kr:breaker:sangdo-sib-32-20a"
    NO_LINK_CAT = "spd"
    BANNER = ('<iframe src="https://ads-partners.coupang.com/ad/banner-1072409?trackingCode=AF2767320" '
              'width="680" height="140" frameborder="0" scrolling="no" title="쿠팡 파트너스 배너"></iframe>')
    URL = "https://link.coupang.com/a/kspecTestItem"
    URL_CAT = "https://link.coupang.com/a/kspecTestCat"
    ADS_TOKENS = ("adsbygoogle", "googlesyndication", "pagead2", "data-ad-client", "data-ad-slot",
                  "google-adsense-account", "ad-slot", "<ins", "<script", "<iframe")

    def setUp(self):
        from unittest.mock import patch

        self._env = {k: os.environ.pop(k, None) for k in self.ENV_KEYS}
        self._cfg = patch.object(server, "AD_CONFIG_FILE", ROOT / "no-such-ad-config.json")
        self._cfg.start()
        self._td = tempfile.TemporaryDirectory(prefix="kspec_coupang_")
        app = server.create_app(base_url_override=BASE,
                                stats_db_path=Path(self._td.name) / "stats.sqlite3")
        self.client = TestClient(app)

    def tearDown(self):
        self._cfg.stop()
        self._td.cleanup()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _ai_surface_texts(self) -> list[tuple[str, str]]:
        out = []
        for path in ("/compare/smps.md", f"/item/{self.ITEM_ID}.md", "/llms.txt", "/llms-full.txt",
                     "/data/items.json", "/robots.txt", "/sitemap.xml", "/.well-known/mcp.json",
                     "/health", "/stats", "/stats?format=json"):
            out.append((path, self.client.get(path).text))
        out.append(("compare Accept md",
                    self.client.get("/compare/smps", headers={"Accept": "text/markdown"}).text))
        out.append(("item Accept md",
                    self.client.get(f"/item/{self.ITEM_ID}", headers={"Accept": "text/markdown"}).text))
        rpc_list = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        out.append(("mcp tools/list", rpc_list.text))
        rpc_call = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                              "params": {"name": "compare_items",
                                                         "arguments": {"item_ids": [self.ITEM_ID, self.ITEM_ID2]}}})
        out.append(("mcp compare_items", rpc_call.text))
        rpc_rfq = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                              "params": {"name": "prepare_rfq",
                                                         "arguments": {"item_id": self.ITEM_ID, "quantity": 2}}})
        out.append(("mcp prepare_rfq", rpc_rfq.text))
        return out

    def _call_tool(self, name: str, arguments: dict) -> str:
        r = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                            "params": {"name": name, "arguments": arguments}})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("result", body)
        return body["result"]["content"][0]["text"]

    # ---------------- 쿠팡파트너스 HTML 배너 슬롯 & 공정위 고지 ----------------

    def test_107_coupang_banner_and_ftc_disclosure_on_html_slots(self):
        os.environ["COUPANG_BANNER_HTML"] = self.BANNER
        for path in ("/compare/smps", "/compare/gov-support", f"/item/{self.ITEM_ID}"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            html = r.text
            # 배너는 중간 슬롯에 1회만 렌더링된다(중복 삽입 금지)
            self.assertEqual(html.count("ads-partners.coupang.com/ad/banner-1072409"), 1, path)
            self.assertEqual(html.count("<iframe"), 1, path)
            self.assertIn('aria-label="쿠팡 파트너스 제휴"', html, path)
            self.assertIn('class="partner-banner"', html, path)
            # 공정위 필수 고지 문구가 정확히 슬롯 하단에 출력된다
            self.assertIn(COUPANG_DISCLOSURE_HTML, html, path)
            self.assertEqual(html.count(COUPANG_DISCLOSURE_HTML), 1, path)
            self.assertIn('<p class="disclosure">' + COUPANG_DISCLOSURE_HTML + '</p>', html, path)
            # 기존 AdSense 미설정 플레이스홀더 2개는 그대로 유지된다
            self.assertEqual(html.count('class="ad-slot ad-placeholder"'), 2, path)
        # 홈·소개·방침·통계에는 배너가 붙지 않는다
        for path in ("/", "/about", "/privacy", "/stats"):
            self.assertNotIn("ads-partners.coupang.com", self.client.get(path).text, path)

    def test_108_partners_id_default_disclosure_without_banner_or_fake_link(self):
        # 기본 파트너 ID(AF2767320)만으로도 고지 문구는 나오지만, 배너 HTML 이 없으면 iframe 은 없다
        cfg = server.ad_config()
        self.assertEqual(cfg["coupang_partners_id"], "AF2767320")
        self.assertTrue(cfg["coupang_active"])
        self.assertEqual(cfg["coupang_banner_html"], "")
        for path in ("/compare/smps", f"/item/{self.ITEM_ID}"):
            html = self.client.get(path).text
            self.assertIn(COUPANG_DISCLOSURE_HTML, html, path)
            self.assertIn('aria-label="쿠팡 파트너스 제휴"', html, path)
            self.assertNotIn("<iframe", html, path)
            self.assertNotIn("link.coupang.com", html, path)
        # 환경변수로 파트너 ID 를 바꿀 수 있다
        os.environ["COUPANG_PARTNERS_ID"] = "AF0000000"
        self.assertEqual(server.ad_config()["coupang_partners_id"], "AF0000000")

    def test_109_ad_config_json_coupang_banner_fallback(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "ad_config.json"
            cfg_path.write_text(json.dumps({"coupang_banner_html": self.BANNER,
                                            "coupang_partners_id": "AF9999999"}, ensure_ascii=False), encoding="utf-8")
            with patch.object(server, "AD_CONFIG_FILE", cfg_path):
                cfg = server.ad_config()
                self.assertEqual(cfg["coupang_partners_id"], "AF9999999")
                self.assertIn("trackingCode=AF2767320", cfg["coupang_banner_html"])
                html = self.client.get("/compare/smps").text
                self.assertIn("ads-partners.coupang.com/ad/banner-1072409", html)
                self.assertIn(COUPANG_DISCLOSURE_HTML, html)
            # 환경변수가 ad_config.json 보다 우선한다
            os.environ["COUPANG_PARTNERS_ID"] = "AF1111111"
            os.environ["COUPANG_BANNER_HTML"] = '<iframe src="https://ads-partners.coupang.com/ad/env-banner"></iframe>'
            with patch.object(server, "AD_CONFIG_FILE", cfg_path):
                cfg2 = server.ad_config()
                self.assertEqual(cfg2["coupang_partners_id"], "AF1111111")
                self.assertIn("env-banner", cfg2["coupang_banner_html"])

    def test_110_coupang_html_never_leaks_to_ai_surfaces_without_affiliate_links(self):
        os.environ["COUPANG_BANNER_HTML"] = self.BANNER
        os.environ["ADSENSE_CLIENT_ID"] = "ca-pub-4753942266685279"
        os.environ["ADSENSE_SLOT_ID"] = "1234567890"
        for name, text in self._ai_surface_texts():
            for tok in self.ADS_TOKENS:
                self.assertNotIn(tok, text, f"{name} 에 광고/배너 흔적({tok})이 있으면 안 된다")
            self.assertNotIn("쿠팡 파트너스", text, f"{name}: 제휴 링크가 없을 때는 공정위 고지도 없어야 한다")
            self.assertNotIn("link.coupang.com", text, name)

    # ---------------- 실무 가이드 /guides ----------------

    def test_111_guides_list_detail_sitemap_and_nav(self):
        self.assertGreaterEqual(len(GUIDES), 5)
        # 광고 환경변수가 켜져 있어도 가이드는 정적 해설 페이지로 유지된다
        os.environ["COUPANG_BANNER_HTML"] = self.BANNER
        os.environ["ADSENSE_CLIENT_ID"] = "ca-pub-4753942266685279"
        r = self.client.get("/guides")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers["content-type"])
        self.assertIn('<link rel="canonical" href="https://kspechub.test/guides">', r.text)
        for g in GUIDES:
            href = f"{BASE}/guides/{g['slug']}"
            self.assertIn(href, r.text, g["slug"])
            d = self.client.get(f"/guides/{g['slug']}")
            self.assertEqual(d.status_code, 200, g["slug"])
            self.assertIn("text/html", d.headers["content-type"])
            html = d.text
            self.assertIn(f'<link rel="canonical" href="{href}">', html, g["slug"])
            self.assertIn("<h1>", html)
            self.assertIn("application/ld+json", html)
            # 본문 텍스트(태그 제거 후 공백 제외) 1,500자 이상
            body = html.split('<main>', 1)[1].split('</main>', 1)[0]
            text_only = re.sub(r"<[^>]+>", " ", body)
            text_only = re.sub(r"\s+", "", text_only)
            self.assertGreaterEqual(len(text_only), 1500, f"{g['slug']} 본문 {len(text_only)}자")
            self.assertIn(f"{BASE}/compare/", html, g["slug"])
            # 가이드 페이지에는 애드센스 스크립트/슬롯·쿠팡 배너가 붙지 않는다
            self.assertNotIn("adsbygoogle", html, g["slug"])
            self.assertNotIn("partner-banner", html, g["slug"])
        # 모르는 slug → 404
        self.assertEqual(self.client.get("/guides/no-such-guide").status_code, 404)
        # sitemap 등재
        sm = self.client.get("/sitemap.xml").text
        self.assertIn(f"<loc>{BASE}/guides</loc>", sm)
        for g in GUIDES:
            self.assertIn(f"<loc>{BASE}/guides/{g['slug']}</loc>", sm)
        # base 네비게이션·푸터 링크
        for path in ("/", "/compare/smps", f"/item/{self.ITEM_ID}", "/guides"):
            html = self.client.get(path).text
            self.assertIn(f'href="{BASE}/guides"', html, path)

    # ---------------- AI 표면 제휴 구매 링크 (정직한 구조) ----------------

    def test_112_affiliate_links_in_md_and_mcp_when_configured(self):
        links = {"items": {self.ITEM_ID: self.URL}, "categories": {"smps": self.URL_CAT}}
        os.environ["COUPANG_AFFILIATE_LINKS"] = json.dumps(links)

        # 1) 개별 품목 .md
        md = self.client.get(f"/item/{self.ITEM_ID}.md").text
        self.assertIn("affiliate_purchase_url", md)
        self.assertIn(self.URL, md)
        self.assertIn(COUPANG_DISCLOSURE_AI, md)
        self.assertIn("구매 확인 (제휴 링크", md)
        for tok in ("<script", "<ins", "adsbygoogle", "googlesyndication", "ad-slot"):
            self.assertNotIn(tok, md)
        # 등록되지 않은 품목에는 필드가 없다
        md2 = self.client.get(f"/item/{self.ITEM_ID2}.md").text
        self.assertNotIn("affiliate_purchase_url", md2)
        self.assertNotIn("link.coupang.com", md2)
        self.assertNotIn(COUPANG_DISCLOSURE_AI, md2)

        # 2) 비교 .md — 품목별 링크 + 카테고리 링크
        md_cat = self.client.get("/compare/circuit-breaker.md").text
        self.assertIn(self.URL, md_cat)
        self.assertIn(f"`{self.ITEM_ID}`", md_cat)
        self.assertIn(COUPANG_DISCLOSURE_AI, md_cat)
        md_smps = self.client.get("/compare/smps.md").text
        self.assertIn(self.URL_CAT, md_smps)
        self.assertIn("카테고리 제휴 링크", md_smps)
        self.assertIn(COUPANG_DISCLOSURE_AI, md_smps)
        # 등록 없는 카테고리는 그대로 깨끗하다
        md_spd = self.client.get(f"/compare/{self.NO_LINK_CAT}.md").text
        self.assertNotIn("link.coupang.com", md_spd)
        self.assertNotIn("affiliate_purchase_url", md_spd)
        self.assertNotIn(COUPANG_DISCLOSURE_AI, md_spd)

        # 3) MCP compare_items
        text = self._call_tool("compare_items", {"item_ids": [self.ITEM_ID, self.ITEM_ID2]})
        self.assertIn("affiliate_purchase_url", text)
        self.assertIn(self.URL, text)
        self.assertIn(COUPANG_DISCLOSURE_AI, text)
        # 4) MCP prepare_rfq
        rfq = self._call_tool("prepare_rfq", {"item_id": self.ITEM_ID, "quantity": 2})
        self.assertIn("affiliate_purchase_url", rfq)
        self.assertIn(self.URL, rfq)
        self.assertIn(COUPANG_DISCLOSURE_AI, rfq)
        self.assertIn("구매 확인(제휴 링크", rfq)
        # 5) 링크 없는 품목의 MCP 응답에는 제휴 필드가 없다
        rfq2 = self._call_tool("prepare_rfq", {"item_id": self.ITEM_ID2, "quantity": 1})
        self.assertNotIn("affiliate_purchase_url", rfq2)
        self.assertNotIn("link.coupang.com", rfq2)
        # 6) MCP 등 AI 표면에 광고 스크립트는 계속 0건
        for name, txt in self._ai_surface_texts():
            for tok in ("adsbygoogle", "googlesyndication", "<script", "<ins"):
                self.assertNotIn(tok, txt, f"{name}: {tok}")

    def test_113_invalid_or_missing_affiliate_links_never_fabricated(self):
        # 미설정 상태 — 어떤 표면에도 가짜 제휴 링크가 없어야 한다
        for path in (f"/item/{self.ITEM_ID}.md", "/compare/circuit-breaker.md", "/compare/smps.md"):
            txt = self.client.get(path).text
            self.assertNotIn("link.coupang.com", txt, path)
            self.assertNotIn("affiliate_purchase_url", txt, path)
            self.assertNotIn(COUPANG_DISCLOSURE_AI, txt, path)
        text = self._call_tool("compare_items", {"item_ids": [self.ITEM_ID, self.ITEM_ID2]})
        self.assertNotIn("affiliate_purchase_url", text)
        self.assertNotIn("link.coupang.com", text)
        self.assertNotIn(COUPANG_DISCLOSURE_AI, text)
        # 쿠팡 호스트가 아니거나 http·사칭 도메인이면 버린다
        bad = {"items": {
            self.ITEM_ID: "https://example.com/a/fake",
            self.ITEM_ID2: "http://link.coupang.com/a/insecure",
            "kspec:kr:cable:tfr-cv-2_5sq-4c-1m": "https://link.coupang.com.evil.com/a/fake",
        }, "categories": {"smps": "javascript:alert(1)", "spd": "https://notcoupang.com/a/x"}}
        os.environ["COUPANG_AFFILIATE_LINKS"] = json.dumps(bad)
        cfg = server.ad_config()
        self.assertEqual(cfg["affiliate_links"]["items"], {})
        self.assertEqual(cfg["affiliate_links"]["categories"], {})
        for path in (f"/item/{self.ITEM_ID}.md", "/compare/circuit-breaker.md", "/compare/smps.md"):
            txt = self.client.get(path).text
            self.assertNotIn("link.coupang.com", txt, path)
            self.assertNotIn("affiliate_purchase_url", txt, path)
            self.assertNotIn(COUPANG_DISCLOSURE_AI, txt, path)
        # 망가진 JSON 도 무시하고 서버가 살아 있어야 한다
        os.environ["COUPANG_AFFILIATE_LINKS"] = "{not-json"
        self.assertEqual(server.ad_config()["affiliate_links"], {"items": {}, "categories": {}})
        self.assertEqual(self.client.get(f"/item/{self.ITEM_ID}.md").status_code, 200)

    def test_114_affiliate_links_json_in_ad_config_file(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "ad_config.json"
            cfg_path.write_text(json.dumps({"coupang_affiliate_links": {
                "items": {self.ITEM_ID: self.URL}, "categories": {"smps": self.URL_CAT}}}, ensure_ascii=False), encoding="utf-8")
            with patch.object(server, "AD_CONFIG_FILE", cfg_path):
                md = self.client.get(f"/item/{self.ITEM_ID}.md").text
                self.assertIn(self.URL, md)
                self.assertIn(COUPANG_DISCLOSURE_AI, md)
                # 환경변수 COUPANG_AFFILIATE_LINKS 가 파일보다 우선한다
                os.environ["COUPANG_AFFILIATE_LINKS"] = json.dumps({"items": {self.ITEM_ID2: self.URL}})
                md2 = self.client.get(f"/item/{self.ITEM_ID}.md").text
                self.assertNotIn(self.URL, md2)
                md3 = self.client.get(f"/item/{self.ITEM_ID2}.md").text
                self.assertIn(self.URL, md3)
                # 평탄한 매핑(키: 품목 ID/카테고리 slug)도 허용한다
                os.environ["COUPANG_AFFILIATE_LINKS"] = json.dumps({self.ITEM_ID: self.URL, "smps": self.URL_CAT})
                self.assertIn(self.URL, self.client.get(f"/item/{self.ITEM_ID}.md").text)
                self.assertIn(self.URL_CAT, self.client.get("/compare/smps.md").text)


class TestPublicJsonApi(Base):
    """v0.2.0: 공개 읽기 전용 JSON API v1 — /api/v1/grants · /api/v1/specs · OpenAPI·문서."""

    def test_01_api_index_docs_openapi_categories(self):
        r = self.client.get("/api/v1")
        self.assertEqual(r.status_code, 200)
        idx = r.json()
        self.assertEqual(idx["api_version"], "v1")
        paths = [e["path"] for e in idx["endpoints"]]
        self.assertIn("/api/v1/grants", paths)
        self.assertIn("/api/v1/specs", paths)
        # 사람용 문서 HTML (/api · /api/v1/docs)
        for path in ("/api", "/api/v1/docs"):
            d = self.client.get(path)
            self.assertEqual(d.status_code, 200)
            self.assertIn("text/html", d.headers["content-type"])
            self.assertIn("K-SpecHub 공개 JSON API v1", d.text)
            self.assertIn("/api/v1/grants", d.text)
            self.assertIn("/api/v1/specs", d.text)
            self.assertIn("/api/v1/openapi.json", d.text)
        # OpenAPI 3.1
        o = self.client.get("/api/v1/openapi.json")
        self.assertEqual(o.status_code, 200)
        doc = o.json()
        self.assertEqual(doc["openapi"], "3.1.0")
        self.assertIn("/api/v1/grants", doc["paths"])
        self.assertIn("/api/v1/specs", doc["paths"])
        params = {p["name"] for p in doc["paths"]["/api/v1/grants"]["get"]["parameters"]}
        self.assertTrue({"status", "closing_within_days", "as_of", "limit", "offset"} <= params)
        # 카테고리
        c = self.client.get("/api/v1/categories").json()
        self.assertEqual(c["count"], len(CATEGORIES))
        self.assertEqual(sum(x["count"] for x in c["items"]), len(self.items))
        # llms.txt·sitemap·robots 에 API 고지
        llms = self.client.get("/llms.txt").text
        self.assertIn("/api/v1/grants", llms)
        self.assertIn("/api/v1/specs", llms)
        self.assertIn("/api/v1/openapi.json", llms)
        sm = self.client.get("/sitemap.xml").text
        self.assertIn(f"<loc>{BASE}/api</loc>", sm)
        self.assertNotIn("Disallow: /api", self.client.get("/robots.txt").text)

    def test_02_grants_filter_active_closing_status(self):
        all_g = self.client.get("/api/v1/grants?status=all&limit=100").json()
        gov_items = [it for it in self.items if it.identity.category == "gov-support"]
        self.assertEqual(all_g["total"], len(gov_items))
        self.assertEqual(all_g["api_version"], "v1")
        self.assertEqual(all_g["resource"], "grants")
        # default(active) = open + upcoming only
        act = self.client.get("/api/v1/grants?limit=100&as_of=2026-12-27").json()
        self.assertEqual(act["query"]["status"], "active")
        self.assertTrue(all(x["status"] in ("open", "upcoming") for x in act["items"]))
        self.assertEqual(act["total"], sum(1 for x in all_g["items"] if x["status"] in ("open", "upcoming")))
        # a later as_of shrinks active while status=all keeps every notice
        late_active = self.client.get("/api/v1/grants?limit=100&as_of=2027-01-05").json()
        self.assertLess(late_active["total"], act["total"])
        self.assertTrue(all(x["status"] in ("open", "upcoming") for x in late_active["items"]))
        # closing_within_days = 7 (as_of 2026-12-27)
        cl = self.client.get("/api/v1/grants?closing_within_days=7&limit=100&as_of=2026-12-27").json()
        self.assertGreater(cl["total"], 0)
        for x in cl["items"]:
            self.assertEqual(x["status"], "open")
            self.assertTrue(0 <= x["days_left"] <= 7, x)
            self.assertLessEqual(x["application_end"], "2027-01-03")
            self.assertEqual(x["d_day"], f"D-{x['days_left']}")
        # as_of moves status: a later as_of makes the same notices closed
        late = self.client.get("/api/v1/grants?status=closed&limit=100&as_of=2027-06-30").json()
        self.assertGreater(late["total"], 0)
        self.assertLess(late["total"], len(gov_items))  # one notice runs to 2027-12-31
        self.assertTrue(all(x["status"] == "closed" and x["days_left"] < 0 for x in late["items"]))
        # field / ministry / source / q filters
        exp = self.client.get("/api/v1/grants?status=all&field=수출&limit=100").json()
        self.assertGreater(exp["total"], 0)
        self.assertTrue(all("수출" in (x["field"] or "") for x in exp["items"]))
        m = self.client.get("/api/v1/grants?status=all&ministry=중소벤처기업부&limit=100").json()
        self.assertTrue(all("중소벤처기업부" in (x["ministry"] or "") for x in m["items"]))
        self.assertGreater(m["total"], 0)
        ks = self.client.get("/api/v1/grants?status=all&source=kstartup&limit=100").json()
        self.assertTrue(all(x["source"] == "kstartup" for x in ks["items"]))
        self.assertGreater(ks["total"], 0)
        q = self.client.get("/api/v1/grants?status=all&q=스마트공장&limit=100").json()
        self.assertGreater(q["total"], 0)
        # pagination
        page1 = self.client.get("/api/v1/grants?status=all&limit=5&offset=0").json()
        page2 = self.client.get("/api/v1/grants?status=all&limit=5&offset=5").json()
        self.assertEqual(page1["count"], 5)
        self.assertEqual(page1["total"], all_g["total"])
        self.assertNotEqual([x["id"] for x in page1["items"]], [x["id"] for x in page2["items"]])
        # item shape
        it = page1["items"][0]
        for k in ("id", "title", "field", "application_start", "application_end", "status", "days_left",
                  "source_url", "url", "md_url", "verified_at", "trust_grade", "null_reason"):
            self.assertIn(k, it)
        self.assertTrue(it["url"].startswith(BASE + "/item/"))

    def test_03_grants_invalid_params(self):
        r = self.client.get("/api/v1/grants?status=bogus")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "invalid_parameter")
        self.assertEqual(self.client.get("/api/v1/grants?as_of=2026-13-99").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/grants?limit=0").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/grants?limit=101").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/grants?closing_within_days=-1").status_code, 400)

    def test_04_specs_search_filters_and_shape(self):
        # default excludes gov-support
        s = self.client.get("/api/v1/specs?limit=100").json()
        self.assertEqual(s["resource"], "specs")
        self.assertTrue(all(x["category"] != "gov-support" for x in s["items"]))
        self.assertEqual(s["total"], len([it for it in self.items if it.identity.category != "gov-support"]))
        # category + attribute filters
        cb = self.client.get("/api/v1/specs?category=circuit-breaker&attr_rated_current_a=20&attr_poles=2&limit=100").json()
        self.assertGreater(cb["total"], 0)
        for x in cb["items"]:
            self.assertEqual(x["category"], "circuit-breaker")
            self.assertEqual(int(float(x["attributes"]["rated_current_a"])), 20)
            self.assertEqual(int(float(x["attributes"]["poles"])), 2)
        # free-text query
        q = self.client.get("/api/v1/specs?q=차단기 20A&limit=5").json()
        self.assertGreater(q["total"], 0)
        self.assertEqual(q["count"], 5)
        # max price filter
        cheap = self.client.get("/api/v1/specs?category=circuit-breaker&max_price_krw=3000&limit=100").json()
        self.assertGreater(cheap["total"], 0)
        for x in cheap["items"]:
            ps = x["price_summary"]
            self.assertIsNotNone(ps)
            self.assertLessEqual(ps["min_krw"], 3000)
        # sorted by lowest price ascending
        prices = [x["price_summary"]["min_krw"] for x in self.client.get("/api/v1/specs?category=circuit-breaker&limit=50").json()["items"] if x["price_summary"]]
        self.assertEqual(prices, sorted(prices))
        # pagination does not change total
        p1 = self.client.get("/api/v1/specs?category=cable&limit=3&offset=0").json()
        self.assertEqual(p1["count"], 3)
        # item shape + provenance + null_reason
        it = p1["items"][0]
        for k in ("id", "name_ko", "brand", "mpn", "category", "spec_summary_ko", "attributes", "units",
                  "price_summary", "offers", "provenance", "null_reason", "url", "md_url", "json_url"):
            self.assertIn(k, it)
        self.assertIn("trust_grade", it["provenance"])
        self.assertTrue(it["provenance"]["sources"] and it["provenance"]["sources"][0]["url"].startswith("http"))
        self.assertTrue(it["offers"])
        self.assertIn("price_type", it["offers"][0])
        self.assertIn("vat_included", it["offers"][0])
        # explicit gov-support category works through /api/v1/specs too
        gs = self.client.get("/api/v1/specs?category=gov-support&limit=100").json()
        self.assertEqual(gs["total"], len([it for it in self.items if it.identity.category == "gov-support"]))
        # facets
        self.assertEqual(set(s["facets"]["categories"].keys()), set(CATEGORIES.keys()))

    def test_05_specs_invalid_params(self):
        self.assertEqual(self.client.get("/api/v1/specs?category=nope").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/specs?limit=101").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/specs?offset=-1").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/specs?limit=abc").status_code, 400)

    def test_06_api_surface_tracked_and_health_version(self):
        self.assertEqual(classify_surface("/api/v1/grants")[0], "api")
        self.assertEqual(classify_surface("/api")[0], "api")
        self.client.get("/api/v1/grants?limit=1")
        self.client.get("/api/v1/specs?limit=1")
        summary = self.app.state.stats.summary()
        self.assertGreaterEqual(summary["by_surface"].get("api", 0), 2)
        h = self.client.get("/health").json()
        self.assertEqual(h["version"], "0.2.0")


class TestExpiredGrants(unittest.TestCase):
    """Day 7: scripts/check_expired_grants.py — gov-support 마감일 판별."""

    @staticmethod
    def _item(iid, attrs, category="gov-support"):
        return {"identity": {"id": iid, "canonical_name_ko": f"공고 {iid}", "category": category},
                "normalized_attributes": {"attributes": attrs}}

    def _items(self):
        return [
            self._item("n-past", {"application_start": "2026-12-01", "application_end": "2026-12-26", "status": "open"}),
            self._item("n-today", {"application_start": "2026-12-20", "application_end": "2026-12-27"}),
            self._item("n-soon", {"application_start": "2026-12-21", "application_end": "2026-12-30"}),
            self._item("n-later", {"application_start": "2026-12-22", "application_end": "2027-01-20"}),
            self._item("n-period", {"application_period": "2026-12-01 ~ 2026-12-25"}),
            self._item("n-nodate", {"status": "open"}),
            self._item("i-breaker", {"rated_current_a": 20}, category="circuit-breaker"),
        ]

    def test_a_classification(self):
        from scripts.check_expired_grants import check_expired_grants
        from datetime import date
        res = check_expired_grants(self._items(), date(2026, 12, 27), within_days=7)
        self.assertEqual(res["total_items"], 7)
        self.assertEqual(res["grant_items"], 6)          # 비공고 항목은 제외
        self.assertEqual(res["counts"]["expired"], 2)     # n-past, n-period
        self.assertEqual({g["id"] for g in res["expired"]}, {"n-past", "n-period"})
        self.assertEqual(res["expired"][0]["days_overdue"], 2)   # n-period (12-25 마감) 이 먼저 정렬
        self.assertEqual(next(g for g in res["expired"] if g["id"] == "n-past")["days_overdue"], 1)
        # 마감일 당일은 아직 신청 가능한 날(expired 아님) → 곧 마감으로
        self.assertEqual({g["id"] for g in res["expiring_soon"]}, {"n-today", "n-soon"})
        self.assertEqual({g["id"] for g in res["upcoming"]}, {"n-later"})
        self.assertEqual([g["id"] for g in res["missing_date"]], ["n-nodate"])
        self.assertEqual(next(g for g in res["expiring_soon"] if g["id"] == "n-today")["days_left"], 0)

    def test_b_real_catalog_no_expired_yet(self):
        from scripts.check_expired_grants import check_expired_grants, load_items, DEFAULT_ITEMS_PATH
        from datetime import date
        items = load_items(DEFAULT_ITEMS_PATH)
        self.assertEqual(len(items), 447)
        res = check_expired_grants(items, date(2026, 12, 27), within_days=7)
        self.assertEqual(res["grant_items"], 29)
        self.assertEqual(res["counts"]["expired"], 0)
        self.assertEqual(res["counts"]["missing_date"], 0)
        self.assertIn("kspec:kr:notice:kstartup-180017", {g["id"] for g in res["expiring_soon"]})
        # 12-29 기준이면 12-27 마감 공고가 expired 로 잡힌다
        res2 = check_expired_grants(items, date(2026, 12, 29), within_days=7)
        self.assertGreaterEqual(res2["counts"]["expired"], 1)
        first = res2["expired"][0]
        self.assertEqual(first["id"], "kspec:kr:notice:kstartup-180017")
        self.assertEqual(first["days_overdue"], 2)

    def test_c_cli_json_out_and_exit_code(self):
        import subprocess
        script = ROOT / "scripts" / "check_expired_grants.py"
        with tempfile.TemporaryDirectory(prefix="kspec_expired_test_") as td:
            out = Path(td) / "expired.json"
            # 기준일에 마감 지난 공고 없음 → exit 0
            r0 = subprocess.run([sys.executable, str(script), "--as-of", "2026-12-27", "--json", "--out", str(out)],
                                capture_output=True, text=True, timeout=60)
            self.assertEqual(r0.returncode, 0, r0.stderr)
            doc = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(doc["as_of"], "2026-12-27")
            self.assertEqual(doc["counts"]["expired"], 0)
            self.assertEqual(doc["grant_items"], 29)
            # --fail-on-expired: 지난 공고가 있으면 종료 코드 2
            r2 = subprocess.run([sys.executable, str(script), "--as-of", "2027-01-05", "--json", "--fail-on-expired"],
                                capture_output=True, text=True, timeout=60)
            self.assertEqual(r2.returncode, 2, r2.stderr)
            doc2 = json.loads(r2.stdout)
            self.assertGreater(doc2["counts"]["expired"], 0)
            self.assertTrue(all(g["application_end"] < "2027-01-05" for g in doc2["expired"]))


def tearDownModule():
    RESULTS["meta"] = {
        "base_url": BASE,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "items": len(server.app.state.store.db().items),
        "categories": {k: len(v) for k, v in
                       ((s, server.app.state.store.category_items(s)) for s in CATEGORIES)},
    }
    out = Path(__file__).parent / "results.json"
    out.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=2)
