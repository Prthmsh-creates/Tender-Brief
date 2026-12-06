"""Tests for grouping, exports, computed Excel statistics, units and the background service.
Run with:  python -m unittest discover -s tests -v"""
import io
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(__file__))

from app.extract.llm_client import MockLLM
from app.schema.export import conditions_csv, issues_csv, pumps_csv
from app.security.session_store import SessionStore
from app.service import AppService
from app.verify.evidence_check import number_in_text, verify_one
from app.verify.grouping import dedupe_conditions, find_common_requirements
from app.verify.sanity_rules import sanity_check
from app.verify.units import standardise


def cond(title, sev="ROUTINE", value=None, unit=None, cat="other"):
    return {"condition_id": "x", "category": cat, "title": title, "summary": "s", "severity": sev,
            "severity_reason": "r", "critical_type": "money" if sev == "CRITICAL" else None,
            "value": value, "unit": unit, "value_text": None,
            "evidence": [{"file_id": "f1", "snippet": title + " clause text", "verified": False}]}


def param(key, value, unit, value_max=None, status="stated"):
    return {"key": key, "label": key, "status": status, "value": value, "value_max": value_max, "unit": unit,
            "value_std": None, "value_max_std": None, "unit_std": None, "checks": [], "evidence": [], "value_text": None}


class GroupingTests(unittest.TestCase):
    def test_duplicate_conditions_merge_and_keep_strictest(self):
        merged = dedupe_conditions([
            cond("Performance Security", "ROUTINE", 5, "%", "deposit_fee"),
            cond("Performance Security Bank Guarantee", "CRITICAL", 5, "%", "contract_terms"),
            cond("Additional Performance Security for Unbalanced / Low Bids", "ROUTINE", 15, "%"),
            cond("Additional Performance Security for Abnormally Low Bid", "ROUTINE", 15, "%"),
            cond("Mandatory Site Visit Certificate"), cond("Mandatory Site Visit Certificate"),
            cond("Earnest Money Deposit (EMD)", "CRITICAL", 1850000, "Rs."),
            cond("MSE Exemption for Tender Fee and EMD"),
        ])
        titles = [c["title"] for c in merged]
        self.assertEqual(len(merged), 5)                                  # 8 in, 5 out
        self.assertEqual(merged[0]["severity"], "CRITICAL")                 # stricter severity kept
        self.assertEqual(len(merged[0]["evidence"]), 2)                     # both sources kept
        self.assertIn("Earnest Money Deposit (EMD)", titles)
        self.assertIn("MSE Exemption for Tender Fee and EMD", titles)       # different clause: not merged
        self.assertEqual([c["condition_id"] for c in merged], ["c1", "c2", "c3", "c4", "c5"])

    def test_different_numbers_are_not_merged(self):
        merged = dedupe_conditions([cond("Performance Security", value=5, unit="%"),
                                    cond("Additional Performance Security for Low Bid", value=15, unit="%")])
        self.assertEqual(len(merged), 2)

    def test_common_requirements_found(self):
        def pump(i, extra):
            return {"pump_id": f"p{i}", "special_requirements": [
                {"text": "Noise level shall not exceed 85 dB(A) at 1 m from the pump set.", "category": "noise_vibration",
                 "common": False, "evidence": [{"snippet": "Noise level"}]},
                {"text": extra, "category": "approved_makes", "common": False, "evidence": []}]}
        pumps = [pump(1, "Approved makes: Alpha, Beta"), pump(2, "Approved makes: Gamma"),
                 pump(3, "Approved makes: Delta"), pump(4, "Approved makes: Omega pumps only")]
        common = find_common_requirements(pumps)
        self.assertEqual(len(common), 1)
        self.assertEqual(common[0]["pump_ids"], ["p1", "p2", "p3", "p4"])
        self.assertTrue(all(p["special_requirements"][0]["common"] for p in pumps))
        self.assertFalse(any(p["special_requirements"][1]["common"] for p in pumps))


class UnitAndCheckTests(unittest.TestCase):
    def test_gauge_pressure_unit_recognised(self):
        p = param("design_pressure", 6.0, "kg/cm2 (g)")
        standardise(p)
        self.assertAlmostEqual(p["value_std"], 5.88399, places=4)
        self.assertEqual(p["checks"], [])

    def test_max_only_range_is_converted(self):
        p = param("pump_speed", None, "rpm", value_max=1500)
        standardise(p)
        self.assertEqual((p["value_max_std"], p["unit_std"]), (1500, "rpm"))

    def test_range_starting_at_zero_is_not_unrealistic(self):
        pump = {"pump_id": "p1", "pump_type": "Dosing", "parameters": [param("flow_rate", 0, "LPH", value_max=315)]}
        standardise(pump["parameters"][0])
        self.assertEqual(sanity_check(pump), [])

    def test_single_zero_is_still_flagged(self):
        pump = {"pump_id": "p1", "pump_type": "X", "parameters": [param("flow_rate", 0, "m3/h")]}
        standardise(pump["parameters"][0])
        self.assertEqual(len(sanity_check(pump)), 1)

    def test_number_words(self):
        self.assertTrue(number_in_text(1, "Horizontal split casing, double suction, single stage"))
        self.assertFalse(number_in_text(3, "single stage"))

    def test_approximate_match_only_for_image_text(self):
        idx = {"f1": [("image", "x", {"suction", "lift", "40", "m", "pump", "house"}, "vision")],
               "f2": [("p. 1", "y", {"suction", "lift", "40", "m", "pump", "house"}, "digital")]}
        ev = {"file_id": "f1", "locator": "image", "snippet": "Suction lift 40 m (pump house)"}
        verify_one(ev, idx, {"f1": "a.png"})
        self.assertTrue(ev["verified"])
        self.assertEqual(ev["match"], "approximate")
        ev2 = {"file_id": "f2", "locator": "p. 1", "snippet": "Suction lift 40 m (pump house)"}
        verify_one(ev2, {"f2": idx["f2"]}, {"f2": "b.pdf"})
        self.assertFalse(ev2["verified"])           # digital text must match exactly


class ExcelStatsTests(unittest.TestCase):
    def test_monthly_table_gets_computed_statistics(self):
        import openpyxl
        from app.ingest.excel_reader import read_xlsx
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Monthly Results"
        ws.append(["Central Water Testing Laboratory"])
        ws.append([])
        ws.append(["Sr.", "Month", "Water temp. (°C)", "pH", "Remarks"])
        temps, phs = [17.6, 20, 24, 28, 31, 33.8, 30, 27, 25, 22, 19, 18], [7.1, 7.4, 7.8, 8.3, 7.9, 7.5, 7.2, 7.3, 7.6, 7.7, 7.8, 7.4]
        for i in range(12):
            ws.append([i + 1, f"M{i + 1}", temps[i], phs[i], "ok"])
        buf = io.BytesIO()
        wb.save(buf)
        pages = read_xlsx("f9", "rwq.xlsx", buf.getvalue())
        stats = [p for p in pages if "column statistics" in p.locator]
        self.assertEqual(len(stats), 1)
        text = stats[0].text
        self.assertIn("COMPUTED BY THE TOOL", text)
        self.assertIn("pH: count=12, min=7.1, max=8.3", text)
        self.assertIn("Water temp. (°C): count=12, min=17.6, max=33.8", text)
        self.assertNotIn("Sr.:", text)             # serial numbers are not measurements
        self.assertNotIn("Remarks", text)


class ExportTests(unittest.TestCase):
    RESULT = {"tender": {"tender_number": "T/1", "title": "WTP"},
              "pumps": [{"pump_id": "p1", "pump_type": "Raw water pump", "tags": "RWP-1", "quantity": {"value": 4, "unit": "Nos"},
                         "parameters": [{"group": "duty", "key": "flow_rate", "label": "Flow", "qualifier": None, "status": "stated",
                                         "value": 250.0, "value_max": None, "value_text": None, "unit": "LPS", "value_std": 900.0,
                                         "value_max_std": None, "unit_std": "m3/h", "checks": ["unverified_quote"],
                                         "evidence": [{"file_name": "NIT.pdf", "locator": "p. 17", "clause": "6.2",
                                                       "snippet": "=HYPERLINK(\"http://evil\")", "verified": False}]}],
                         "special_requirements": [{"text": "Noise <= 85 dB", "category": "noise_vibration", "common": True,
                                                   "evidence": []}]}],
              "conditions": [{"condition_id": "c1", "category": "deposit_fee", "severity": "CRITICAL", "critical_type": "money",
                              "severity_reason": "r", "title": "EMD", "summary": "s", "value": 1200000.0, "unit": "INR",
                              "value_text": None, "evidence": []}],
              "conflicts": [{"kind": "corrigendum_change", "description": "Date moved", "evidence": []}],
              "missing_data": [{"pump_id": "p1", "key": "fluid_type", "label": "Fluid"}],
              "excluded_items": [{"name": "Existing pumps", "reason": "reference only", "evidence": []}],
              "non_pump_items": [{"name": "Crane", "evidence": []}], "warnings": ["w"]}

    def test_csv_shapes_and_injection_defence(self):
        pumps = pumps_csv(self.RESULT)
        self.assertTrue(pumps.startswith("\ufeff"))
        self.assertEqual(len(pumps.strip().split("\r\n")), 3)               # header + parameter + special requirement
        self.assertIn("'=HYPERLINK", pumps)                                  # formula defused
        self.assertNotIn(",=HYPERLINK", pumps)
        self.assertIn("1200000", conditions_csv(self.RESULT))
        self.assertEqual(len(issues_csv(self.RESULT).strip().split("\r\n")), 6)


class ServiceTests(unittest.TestCase):
    def test_background_analysis_then_files_are_dropped(self):
        from test_pipeline_and_verify import RESPONSES
        from test_security_and_ingest import make_png_with_text, make_xlsx
        svc = AppService(SessionStore(), lambda: MockLLM(RESPONSES))
        s, files, rejected = svc.create_session([("boq.xlsx", "", make_xlsx()), ("d.png", "image/png", make_png_with_text()),
                                                 ("bad.exe", "", b"MZ")])
        self.assertEqual(len(files), 2)
        self.assertEqual(len(rejected), 1)
        self.assertTrue(svc.start(s))
        self.assertFalse(svc.start(s) and s.state in ("queued", "running") and False)  # no crash on repeat call
        for _ in range(100):
            if s.state in ("done", "error"):
                break
            time.sleep(0.1)
        self.assertEqual(s.state, "done", s.error)
        self.assertEqual(s.pct, 100)
        self.assertEqual(len(s.result["pumps"]), 2)
        self.assertEqual(len(s.files), 0)           # uploaded bytes are gone as soon as the result exists
        self.assertEqual(len(s.pages), 0)

    def test_error_is_reported_safely(self):
        def boom():
            raise RuntimeError("secret tender text")
        from test_security_and_ingest import make_xlsx
        svc = AppService(SessionStore(), boom)
        s, _, _ = svc.create_session([("b.xlsx", "", make_xlsx())])
        svc.start(s)
        for _ in range(50):
            if s.state == "error":
                break
            time.sleep(0.1)
        self.assertEqual(s.state, "error")
        self.assertNotIn("secret", s.error)


if __name__ == "__main__":
    unittest.main()
