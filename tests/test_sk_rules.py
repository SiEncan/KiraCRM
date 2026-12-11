"""Periksa pasangan SK yang disetujui tanpa memuat atau melatih model."""

import json
from copy import deepcopy
import unittest
from unittest.mock import patch

from presentation import PREFERRED_SK_2025, RULES, Presentation, load_sk_rules
from sk_reference import SKRuleBook, normalize_sk_text


class SKRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.presentation = Presentation.__new__(Presentation)
        cls.presentation.rules, cls.presentation.preferred_sk_2025 = load_sk_rules()
        cls.approved = json.loads(PREFERRED_SK_2025.read_text(encoding="utf-8"))

    def test_all_41_approved_pairs_use_2025(self):
        self.assertEqual(len(self.approved), 41)
        self.assertEqual(len(self.presentation.preferred_sk_2025), 41)
        for item in self.approved:
            with self.subTest(code=item["kode_pemeriksaan"]):
                self.assertTrue(
                    item["kode_pemeriksaan"][0] in "ACD"
                    or item["kode_pemeriksaan"] == "B1"
                )
                result = self.presentation.sk(item)
                self.assertTrue(result["available"], result)
                self.assertEqual(result["version"], "175/2025")
                self.assertTrue(result["source_url"].startswith("/documents/sk-175-2025.pdf#page="))

    def test_b1_uses_approved_dtsen_reference(self):
        result = self.presentation.sk({
            "kategori_laporan": "Bantuan Sosial",
            "rincian_masalah": "Informasi pendaftaran DTKS/FMOTM",
        })
        self.assertEqual(result["version"], "175/2025")
        self.assertEqual(result["description"], "Informasi pendaftaran DTKS/DTSEN")
        self.assertEqual(result["page"], 32)
        self.assertEqual([(b["lower"], b["upper"]) for b in result["bands"]], [
            (0.0, 72.0), (73.0, 78.0), (79.0, 84.0), (85.0, None),
        ])

    def test_pju_nighttime_uses_new_wording_and_new_time_bands(self):
        result = self.presentation.sk({
            "kategori_laporan": "Jaringan Listrik",
            "rincian_masalah": "Lampu PJU tidak menyala pada malam hari",
        })
        self.assertEqual(result["description"], "Lampu PJU padam malam hari")
        self.assertEqual(result["page"], 46)
        self.assertEqual(result["bands"], [
            {"score": 100, "lower": 0.0, "upper": 72.0},
            {"score": 80, "lower": 73.0, "upper": 78.0},
            {"score": 60, "lower": 79.0, "upper": 84.0},
            {"score": 40, "lower": 85.0, "upper": None},
        ])

    def test_added_d_rules_have_verified_pages_and_time_bands(self):
        expected = {
            "D1": (32, [(0, 72), (73, 84), (85, 96), (97, None)]),
            "D2": (46, [(0, 72), (73, 78), (79, 84), (85, None)]),
            "D3": (55, [(0, 120), (121, 126), (127, 132), (133, None)]),
            "D4": (84, [(0, 48), (49, 54), (55, 60), (61, None)]),
        }
        for item in self.approved:
            if item["kode_pemeriksaan"] not in expected:
                continue
            with self.subTest(code=item["kode_pemeriksaan"]):
                result = self.presentation.sk(item)
                page, bands = expected[item["kode_pemeriksaan"]]
                self.assertEqual(result["page"], page)
                self.assertEqual([(band["lower"], band["upper"]) for band in result["bands"]], bands)

    def test_c6_text_is_readable_without_changing_the_source_overlap(self):
        result = self.presentation.sk({
            "kategori_laporan": "Jaringan Listrik",
            "rincian_masalah": "Lampu PJU menyala diliuar jam operasional (18:00 s.d 06:00)",
        })
        self.assertEqual(result["description"], "Lampu PJU menyala diliuar jam operasional (18:00 sd 06:00)")
        self.assertEqual(result["bands"][2]["upper"], 36.0)
        self.assertEqual(result["bands"][3]["lower"], 35.0)
        self.assertIn("bertumpang tindih", result["source_note"])

    def test_pending_b_pair_keeps_previous_selection(self):
        result = self.presentation.sk({
            "kategori_laporan": "Jaringan Listrik",
            "rincian_masalah": "Kabel/jaringan utilitas semerawut antar tiang utilitas",
        })
        self.assertEqual(result["version"], "99/2022")
        self.assertEqual(result["description"], "Kabel/jaringan utilitas semerawut antar tiang utilitas")

    def test_existing_nonexact_mapping_does_not_change_during_catalog_migration(self):
        result = self.presentation.sk({
            "kategori_laporan": "Jembatan/JPO/Halte",
            "rincian_masalah": "Permohonan/permintaan Jembatan Penyebrangan Orang (JPO) dan/atau Halte",
        })
        self.assertEqual(result["version"], "175/2025")
        self.assertEqual(result["description"], "Permintaan warga yang membutuhkan JPO dan/atau halte")

    def test_jaringan_utilitas_uses_exact_2025_rules_without_period_rows(self):
        expected = {
            "Lampu PJU padam malam hari": [(0, 72), (73, 78), (79, 84), (85, None)],
            "Tiang PJU miring atau roboh perlu diganti": [(0, 168), (169, 174), (175, 180), (181, None)],
        }
        for detail, bands in expected.items():
            with self.subTest(detail=detail):
                result = self.presentation.sk({"kategori_laporan": "Jaringan Utilitas", "rincian_masalah": detail})
                self.assertTrue(result["available"], result)
                self.assertEqual(result["version"], "175/2025")
                self.assertEqual(result["page"], 46)
                self.assertEqual(result["description"], detail)
                self.assertEqual([(b["lower"], b["upper"]) for b in result["bands"]], bands)

    def test_last_pdf_page_u_ditch_does_not_use_different_manhole_rule(self):
        detail = "Tutup saluran U-Ditch/Crossing saluran (Gril manhole) pecah/rusak atau hilang"
        result = self.presentation.sk({"kategori_laporan": "Tutup Saluran", "rincian_masalah": detail})
        self.assertEqual(result["version"], "175/2025")
        self.assertEqual(result["page"], 101)
        self.assertEqual(result["description"], detail)
        self.assertEqual([(b["lower"], b["upper"]) for b in result["bands"]], [
            (0, 120), (121, 144), (145, 168), (169, None),
        ])

    def test_inequality_signs_select_different_reklame_rules(self):
        prefix = "Reklame/billboard kotor, banyak coretan/tempelan dengan ketinggian "
        low = self.presentation.sk({"kategori_laporan": "Reklame/Spanduk", "rincian_masalah": prefix + "≤ 0-2 meter"})
        high = self.presentation.sk({"kategori_laporan": "Reklame/Spanduk", "rincian_masalah": prefix + "≥ 0-2 meter"})
        self.assertTrue(low["available"], low)
        self.assertTrue(high["available"], high)
        self.assertEqual(low["version"], "175/2025")
        self.assertEqual(high["version"], "175/2025")
        self.assertEqual(low["bands"][0]["upper"], 36)
        self.assertEqual(high["bands"][0]["upper"], 96)
        self.assertNotEqual(normalize_sk_text(prefix + "≤ 0-2 meter"), normalize_sk_text(prefix + "≥ 0-2 meter"))

    def test_lain_lain_uses_2025_even_without_reports_from_that_period(self):
        for category in ["Arus Lalu Lintas", "Jak Wifi", "Tutup Saluran"]:
            with self.subTest(category=category):
                result = self.presentation.sk({"kategori_laporan": category, "rincian_masalah": "Lain-lain"})
                self.assertTrue(result["available"], result)
                self.assertEqual(result["version"], "175/2025")
                self.assertEqual(result["page"], 13)
                self.assertEqual(result["special"], "Maksimal 72 jam")
                self.assertEqual(result["bands"], [])

    def test_category_is_required_to_match_a_specific_rule(self):
        result = self.presentation.sk({"kategori_laporan": "Arus Lalu Lintas", "rincian_masalah": "Lampu PJU padam malam hari"})
        self.assertFalse(result["available"])

    def test_report_date_does_not_select_rule_version(self):
        report = {"kategori_laporan": "Jaringan Utilitas", "rincian_masalah": "Lampu PJU padam malam hari"}
        old = self.presentation.sk({**report, "waktu_masuk": "2025-01-01T00:00"})
        new = self.presentation.sk({**report, "waktu_masuk": "2026-12-11T12:00"})
        self.assertEqual(old, new)
        self.assertEqual(old["version"], "175/2025")

    def test_loader_does_not_read_historical_csv(self):
        self.assertEqual(RULES.name, "acuan_SK_aplikasi.json")
        with patch("presentation.pd.read_csv", side_effect=AssertionError("Historical CSV must not be read")):
            rules, preferred = load_sk_rules()
        result = rules.reference({"kategori_laporan": "Jaringan Utilitas", "rincian_masalah": "Lampu PJU padam malam hari"}, preferred)
        self.assertEqual(result["version"], "175/2025")

    def test_conflicting_exact_2025_rules_are_not_resolved_by_older_version(self):
        catalog = deepcopy(self.presentation.rules.catalog)
        source = next(r for r in catalog["rules"] if r["id"] == "175/2025:659")
        conflict = deepcopy(source)
        conflict["id"] = "conflicting-rule"
        conflict["bands"][0]["upper"] = 120
        catalog["rules"].append(conflict)
        result = SKRuleBook(catalog).reference({"kategori_laporan": "Jaringan Utilitas", "rincian_masalah": "Lampu PJU padam malam hari"}, set())
        self.assertFalse(result["available"])
        self.assertEqual(result["version"], "175/2025")

    def test_empty_detail_has_no_reference(self):
        result = self.presentation.sk({"kategori_laporan": "Jaringan Listrik", "rincian_masalah": ""})
        self.assertFalse(result["available"])

    def test_missing_approved_2025_rule_does_not_silently_use_2022(self):
        item = next(row for row in self.approved if row["kode_pemeriksaan"] == "A7")
        presentation = Presentation.__new__(Presentation)
        presentation.preferred_sk_2025 = self.presentation.preferred_sk_2025
        catalog = deepcopy(self.presentation.rules.catalog)
        catalog["mapped_rules"] = [r for r in catalog["mapped_rules"] if not (
            normalize_sk_text(r["input_category"]) == normalize_sk_text(item["kategori_laporan"])
            and normalize_sk_text(r["input_detail"]) == normalize_sk_text(item["rincian_masalah"])
            and r["version"] == "175/2025"
        )]
        presentation.rules = SKRuleBook(catalog)
        result = presentation.sk(item)
        self.assertFalse(result["available"])
        self.assertEqual(result["version"], "175/2025")


if __name__ == "__main__":
    unittest.main()
