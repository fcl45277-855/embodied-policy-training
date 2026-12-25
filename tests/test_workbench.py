"""Loopback-only app tests and an independently extracted standalone distribution."""

from http.client import HTTPConnection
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
