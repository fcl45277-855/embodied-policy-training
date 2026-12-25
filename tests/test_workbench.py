"""Loopback-only app tests and an independently extracted standalone distribution."""

import csv
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/openlet"))
sys.path.insert(0, str(ROOT / "skills/embodied-policy-training/scripts/openlet"))

import install
from workbench import Archive, example, imported, make_server


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name)
        self.srv = make_server(Archive(self.folder), 0)
        self.addCleanup(self.srv.server_close)
        thread = threading.Thread(target=self.srv.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.srv.shutdown)

    def http(self, target, data=None, extra=None):
        conn = HTTPConnection("127.0.0.1", self.srv.server_port, timeout=4)
        headers = {"X-Workbench": "1", "Content-Type": "application/json"}
        headers.update(extra or {})
        try:
            conn.request("GET" if data is None else "POST", target,
                         body=None if data is None else json.dumps(data), headers=headers)
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_static_and_offline_permissions(self):
        for path in ("/", "/theme.css", "/workbench.js", "/api/example", "/api/records"):
            self.assertEqual(self.http(path)[0], 200, path)
        self.assertEqual(self.http("/../../LICENSE")[0], 404)
        self.assertEqual(self.http("/api/records", extra={"X-Workbench": ""})[0], 403)
        for extra in ({"Host": "public.example"}, {"Origin": "https://other.example"}):
            self.assertEqual(self.http("/api/records", extra=extra)[0], 403)
        for path in ("/api/account", "/api/lookup", "/api/submit"):
            self.assertNotEqual(self.http(path, {})[0], 200)
        self.assertEqual(self.http("/api/run?id=EVAL-..%2Fother")[0], 400)
        self.assertFalse(list(self.folder.iterdir()))

    def test_upload_local_analysis_uses_same_seed_rules(self):
        report = {"rounds": [
            {"round": 1, "valid": True, "values": {"total": 0, "components": {"pick": 0}}},
            {"round": 2, "valid": True, "values": {"total": 20, "components": {"pick": 20}}}]}
        status, payload = self.http("/api/import", {"report": json.dumps(report),
            "seeds": "round,seed\n1,17\n2,17", "units": "pick=10:2"})
        self.assertEqual(status, 200)
        data = json.loads(payload)["analysis"]
        self.assertEqual(data["seeds"]["groups"][0]["total"]["median"], 10)
        self.assertEqual(data["credits"]["pick"]["total"], 2)
        self.assertFalse(list(self.folder.iterdir()))
        with self.assertRaises(ValueError):
            imported({"log": "empty input"})
        self.assertEqual(self.http("/api/import", {"report": "not JSON"})[0], 400)

    def test_mock_lookup_is_read_only(self):
        class Account:
            def overview(self):
                return {"evaluationSubmissions": [
                    {"id": "EVAL-demo", "status": "queued_auto", "contactName": "not for display"}]}

            def status(self, sid):
                return {"id": sid, "status": "evaluating", "email": "not for display"}

        self.srv.archive = Archive(self.folder, online=True, client=Account())
        for target in ("/api/account", "/api/lookup"):
            status, payload = self.http(target, {"id": "EVAL-demo"})
            self.assertEqual(status, 200)
            self.assertNotIn("not for display", payload.decode())
        self.assertTrue((self.folder / "EVAL-demo/summary.md").exists())
        self.assertEqual(self.http("/api/run?id=EVAL-demo")[0], 200)
        self.assertNotEqual(self.http("/api/submit", {})[0], 200)

    def test_batch_separates_reports_and_only_collapses_same_id_exact_copies(self):
        raw = json.dumps({"rounds": [
            {"round": 1, "valid": True, "seed": 0, "values": {"total": 100, "components": {"lift": 15}}},
            {"round": 2, "valid": True, "seed": 0, "values": {"total": 50}},
            {"round": 3, "valid": False}]})
        different = json.dumps({"partial": True, "rounds": [{"round": 1, "valid": False}]})
        files = [{"name": name, "report": doc} for name, doc in [
            ("EVAL-test-a-round-report.json", raw),
            ("EVAL-test-a-round-report (1).json", raw),
            ("EVAL-test-a-round-report (2).json", different),
            ("EVAL-test-b-round-report.json", raw),
            ("+example.json", raw), ("bad.json", "{")]]
        status, payload = self.http("/api/batch", {"reports": files})
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result["copies"], [files[1]["name"]])
        self.assertEqual(result["variants"], ["EVAL-test-a"])
        self.assertEqual(result["failed"], ["bad.json"])
        self.assertEqual(len(result["items"]), 4)
        self.assertTrue(all(i["platform"]["status"] == "local" for i in result["items"]))
        rows = list(csv.DictReader(io.StringIO(result["csv"])))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["满分率"], "50.00%")
        self.assertEqual(float(rows[0]["中位数"]), 75)
        self.assertEqual(rows[0]["不同种子数"], "1")
        self.assertEqual(rows[0]["分项.lift.样本数"], "1")
        self.assertEqual(rows[1]["满分率"], "")
        self.assertEqual(rows[1]["标为部分报告"], "是")
        self.assertEqual(rows[1]["分项.lift.中位数"], "")
        self.assertEqual(rows[3]["文件"], "'+example.json")
        self.assertFalse(list(self.folder.iterdir()))

    def test_batch_cannot_apply_sidecars_to_unrelated_submissions(self):
        files = [{"name": "a.json", "report": '{"rounds":[]}'}] * 2
        for key in ("seeds", "log", "events", "truncated"):
            self.assertEqual(self.http("/api/batch", {"reports": files, key: "extra"})[0], 400)
        self.assertEqual(self.http("/api/batch", {"reports": []})[0], 400)
        self.assertEqual(self.http("/api/batch", {"reports": [{"name": "x", "report": "oops"}]})[0], 400)

    def test_browser_keeps_adjacent_64_bit_seeds_distinct(self):
        seeds = [0, 2**53 - 1, 2**53, 2**53 + 1, -(2**63), 2**64 - 1]
        report = {"rounds": [{"round": i, "valid": True, "seed": n, "values": {"total": 100}}
                             for i, n in enumerate(seeds, 1)]}
        status, payload = self.http("/api/import", {"report": json.dumps(report)})
        self.assertEqual(status, 200)
        data = json.loads(payload)["analysis"]
        expected = seeds[:2] + list(map(str, seeds[2:]))
        self.assertEqual([r["seed"] for r in data["scores"]["rounds"]], expected)
        self.assertEqual({g["seed"] for g in data["seeds"]["groups"]}, set(expected))
        # Integer results on disk and in Python are unchanged by transport encoding.
        raw = imported({"report": report})["analysis"]
        self.assertEqual([r["seed"] for r in raw["scores"]["rounds"]], seeds)

    def test_example_explicit_and_distinct(self):
        data = example()
        self.assertTrue(data["demo"])
        scores = data["analysis"]["scores"]
        self.assertEqual(scores["valid_rounds"], 46)
        self.assertEqual(len(scores["invalid_rounds"]), 2)
        self.assertLess(data["analysis"]["seeds"]["distinct"], scores["valid_rounds"])

    def test_standalone_zip_matches_and_runs_outside_checkout(self):
        bundle = ROOT / "downloads/openlet-workbench.zip"
        expected = install.workbench_payload()
        with zipfile.ZipFile(bundle) as arc:
            self.assertIsNone(arc.testzip())
            self.assertEqual(set(arc.namelist()), {"openlet-workbench/" + k for k in expected})
            for k, value in expected.items():
                self.assertEqual(arc.read("openlet-workbench/" + k), value)
            arc.extractall(self.folder)
        folder = self.folder / "openlet-workbench"
        for args in (["web", "--help"], ["submit", "--help"], ["history"]):
            subprocess.run([sys.executable, "-BS", "openlet.py", *args], cwd=folder,
                           capture_output=True, check=True, timeout=15)


if __name__ == "__main__":
    unittest.main()
