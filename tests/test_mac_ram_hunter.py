import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mac_ram_hunter.parser import detect_chip, detect_form_factor, parse_ram_gb, parse_ssd


class TestMacRamHunter(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ROOT / "mac_ram_hunter.py"), *args],
            text=True,
            capture_output=True,
            timeout=15,
        )

    def test_spec_parsers_do_not_confuse_ssd_with_ram(self) -> None:
        self.assertEqual(parse_ram_gb("MacBook Pro 14 M4 Max 128GB RAM / 8TB SSD"), 128)
        self.assertEqual(parse_ram_gb("Mac Studio M1 Max 64 gb 2 tb"), 64)
        self.assertEqual(parse_ram_gb("Mac mini M4 24/512"), 24)
        self.assertIsNone(parse_ram_gb("MacBook Air M5 512GB SSD sealed"))
        self.assertEqual(parse_ssd("MacBook Pro 14 M4 Max 128GB RAM / 8TB SSD"), "8 TB")
        self.assertEqual(parse_ssd("Mac mini M4 24/512"), "512 GB")
        self.assertEqual(detect_chip("Apple Mac Studio M3 Ultra 96 GB"), "M3 Ultra")
        self.assertEqual(detect_chip("MacBook Pro M6 16GB"), "M6")
        self.assertEqual(detect_form_factor("Mac Studio M1 Max"), "Mac Studio")
        self.assertEqual(detect_form_factor("Apple Mac mini M4 Pro"), "Mac mini")

    def test_ingest_filters_intel_and_other_cities_and_keeps_unknown_ram_studio(self) -> None:
        res = self.run_cli(
            "ingest",
            str(ROOT / "examples" / "sample_search.json"),
            "--city",
            "mumbai",
            "--min-ram",
            "16",
            "--out",
            str(self.work),
            "--json",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        stats = json.loads(res.stdout)
        # 8 raw items: minus 1 Intel Touch Bar i9, minus 1 Surat = 6 Mumbai Apple Silicon items
        self.assertEqual(stats["total"], 6)
        self.assertEqual(stats["known_ram"], 5)
        self.assertEqual(stats["unknown_ram"], 1)  # Mac Studio M1 Max with hidden RAM

    def test_analyze_recovers_hidden_ram_and_flags_scam_mdm_and_high_cycles(self) -> None:
        self.run_cli("ingest", str(ROOT / "examples" / "sample_search.json"), "--city", "mumbai", "--out", str(self.work))
        res = self.run_cli(
            "analyze",
            str(self.work / "candidates.json"),
            "--descriptions",
            str(ROOT / "examples" / "sample_descriptions.json"),
            "--city",
            "mumbai",
            "--ref-year",
            "2027",
            "--out",
            str(self.work),
            "--json",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        summary = json.loads(res.stdout)
        self.assertEqual(summary["counts"].get("VERIFIED"), 3)
        self.assertEqual(summary["counts"].get("CAUTION"), 1)
        self.assertEqual(summary["counts"].get("MDM_LOCKED"), 1)
        self.assertEqual(summary["counts"].get("LIKELY_SCAM"), 1)

        analyzed = json.loads((self.work / "deals_analyzed.json").read_text(encoding="utf-8"))
        by_url = {x["url"]: x for x in analyzed}

        # Hidden RAM recovered from description on Mac Studio 100002
        studio = by_url["https://www.facebook.com/marketplace/item/100002/"]
        self.assertEqual(studio["ram_gb"], 64)
        self.assertEqual(studio["ssd"], "2 TB")
        self.assertEqual(studio["price_per_gb"], 3516)
        self.assertEqual(studio["verdict"], "VERIFIED")

        # High cycle count triggers CAUTION on M2 Max 100005
        m2 = by_url["https://www.facebook.com/marketplace/item/100005/"]
        self.assertEqual(m2["cycle_count"], 540)
        self.assertEqual(m2["verdict"], "CAUTION")

        # OLX M3 Ultra scam caught via RAM mismatch + new account + 80 ads + impossible price
        scam = by_url["https://www.olx.in/item/sample-studio-scam-iid-900001"]
        self.assertEqual(scam["verdict"], "LIKELY_SCAM")
        self.assertTrue(any("RAM mismatch" in f for f in scam["risk_flags"]))
        self.assertTrue(any("New account" in f for f in scam["risk_flags"]))

        # OLX MDM-locked M3 Max caught
        mdm = by_url["https://www.olx.in/item/sample-m3max-mdm-iid-900002"]
        self.assertEqual(mdm["verdict"], "MDM_LOCKED")

        # Markdown report exists and separates verified from red-flagged
        md = (self.work / "mumbai-mac-deals.md").read_text(encoding="utf-8")
        self.assertIn("₹2,164/GB", md)
        self.assertIn("Red-Flag / Scam / MDM-Locked", md)
        self.assertIn("profiles status -type enrollment", md)

    def test_browsermcp_script_generators_and_shell_wrapper(self) -> None:
        r_search = subprocess.run(
            [str(ROOT / "mh.sh"), "search-cmd", "--city", "mumbai", "--fb-tab", "111", "--olx-tab", "222", "--out", str(self.work / "scripts")],
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(r_search.returncode, 0, r_search.stderr)
        fb_txt = (self.work / "scripts" / "fb_search.txt").read_text(encoding="utf-8")
        olx_txt = (self.work / "scripts" / "olx_search.txt").read_text(encoding="utf-8")
        self.assertIn("tab select 111", fb_txt)
        self.assertIn("/marketplace/mumbai/search/", fb_txt)
        self.assertIn("tab select 222", olx_txt)
        self.assertIn("/mumbai_g4058997/q-mac-studio", olx_txt)

        self.run_cli("ingest", str(ROOT / "examples" / "sample_search.json"), "--city", "mumbai", "--out", str(self.work))
        r_insp = self.run_cli("inspect-cmd", str(self.work / "candidates.json"), "--fb-tab", "111", "--olx-tab", "222", "--out", str(self.work / "insp"))
        self.assertEqual(r_insp.returncode, 0, r_insp.stderr)
        self.assertIn("See more", (self.work / "insp" / "fb_inspect.txt").read_text(encoding="utf-8"))
        self.assertIn("sample-studio-scam", (self.work / "insp" / "olx_inspect.txt").read_text(encoding="utf-8"))

        fake_md = self.work / "report.md"
        fake_md.write_text("# Deals\n", encoding="utf-8")
        r_share = self.run_cli("share-cmd", str(fake_md), "--tab-id", "333")
        self.assertEqual(r_share.returncode, 0, r_share.stderr)
        self.assertIn("tab select 333", r_share.stdout)
        self.assertIn("upload getByRole('menuitem', { name: 'Document' })", r_share.stdout)


if __name__ == "__main__":
    unittest.main()
