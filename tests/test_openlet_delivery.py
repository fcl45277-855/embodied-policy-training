"""Exercise package, resumable upload, receipt and status paths without a real account."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/embodied-policy-training/scripts/openlet"
sys.path.insert(0, str(SCRIPTS))

import portal
from cli import parser, run
from delivery import deliver, inventory, lock, package_info, task_open, upload
from portal import Client, RemoteError
from tracking import archive_history, follow, read


SID = "EVAL-synthetic"
TASK = "TASK-synthetic"
TEAM = "demo-registration"
FORM = dict(task_id=TASK, team_id=TEAM, title="sample", description="synthetic test")


def fixture(file, name="run_with_gpu.sh", mode=0o755):
    with zipfile.ZipFile(file, "w") as z:
        launcher = zipfile.ZipInfo(name)
        launcher.external_attr = mode << 16
        z.writestr(launcher, "#!/bin/sh\nCONTAINER_NAME=demo\n# test image.tar\n")
        z.writestr("image.tar", b"fake bytes for a mock upload")


class MockPortal:
    def __init__(self, info):
        self.info = info
        self.ready = dict(id=SID, title="sample", taskId=TASK, teamName="demo",
                          registrationId=TEAM, status="queued_auto",
                          artifactSha256=info["sha256"], artifactSize=info["bytes"])
        self.rows, self.parts, self.posts, self.calls = [], {}, [], 0
        self.tasks_open = True
        self.uncertain = False
        self.listed = True
        self.transport = "local"
        self.completed = False
        self.during_upload = None

    def teams(self):
        return [dict(id=TEAM, teamName="demo", school="example")]

    def tasks(self):
        return [dict(id=TASK, eventSlug="openlet", mode="线上仿真",
                     status="open" if self.tasks_open else "paused")]

    def overview(self):
        return dict(evaluationSubmissions=self.rows, user=dict(name="test"))

    def status(self, sid):
        return self.ready

    def post(self, path, data):
        self.posts.append((path, data))
        if path == "/evaluation/uploads/init":
            return dict(uploadId="test-upload", transport=self.transport, chunkSize=128,
                        totalChunks=(self.info["bytes"] + 127)//128,
                        uploadedParts=list(self.parts), completed=self.completed)
        if path == "/evaluation/uploads/test-upload/complete":
            if self.during_upload:
                self.during_upload()
            self.completed = True
            return dict(state="queued")
        raise AssertionError(path)

    def request(self, path):
        assert path == "/evaluation/uploads/test-upload/status"
        return {"completed": True, "sha256": self.info["sha256"]}

    def part(self, uid, index, chunk, transport):
        assert index not in self.parts
        self.parts[index] = chunk

    def register(self, fields):
        self.calls += 1
        assert fields["board"] == "openlet" and fields["agreeRules"] == "true"
        assert fields["artifactUploadId"] == "test-upload" and fields["registrationId"] == TEAM
        if self.listed:
            self.rows.append(self.ready)
        if self.uncertain:
            raise RemoteError("lost acknowledgement", 0)
        return self.ready


class TempCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "sim.zip"
        fixture(self.path)
        self.info = package_info(self.path)
        self.client = MockPortal(self.info)
        self.output = self.root / "run"

    def send(self, **options):
        return deliver(self.client, self.output, self.path, self.info, **FORM,
                       agree=True, sleep=lambda t: None, **options)


class DeliveryTests(TempCase):
    def test_local_check_detects_wrong_hash_permission_and_path(self):
        self.assertEqual(self.info["notices"], [])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            package_info(self.path, expected="0" * 64)
        for name, mode in [("../run_with_gpu.sh", 0o755), ("sub/run_with_gpu.sh", 0o755),
                           ("run_with_gpu.sh", 0o644)]:
            fixture(self.path, name, mode)
            with self.assertRaises(ValueError):
                package_info(self.path)

    def test_preview_and_cli_do_not_submit_without_user_consent(self):
        argv = ["submit", str(self.path), "--task-id", TASK, "--team-id", TEAM, "--title", "test",
                "--description", "offline", "--sha256", self.info["sha256"], "--out", str(self.output)]
        preview = run(parser().parse_args(argv + ["--dry-run"]), self.client)
        self.assertTrue(preview["ready"])
        self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(ValueError, "agreement"):
            deliver(self.client, self.output, self.path, self.info, **FORM)
        self.assertFalse(self.client.posts)
        self.assertEqual(self.client.calls, 0)

    def test_busy_closed_and_wrong_team(self):
        self.client.tasks_open = False
        with self.assertRaisesRegex(ValueError, "not open"):
            self.send()
        self.client.tasks_open = True
        self.client.rows.append(dict(self.client.ready, id="EVAL-other", title="unrelated"))
        with self.assertRaisesRegex(ValueError, "already active"):
            self.send()
        with self.assertRaisesRegex(ValueError, "matching task"):
            inventory(self.client, **dict(FORM, team_id="other"), info=self.info)
        self.assertFalse(self.client.posts)
        for patch_ in (dict(mode="真机"), dict(offlineOnly=True), dict(closeAt="2000-01-01"),
                       dict(openAt="2999-01-01"), dict(eventSlug="different")):
            with self.assertRaises(ValueError):
                task_open(dict(self.client.tasks()[0], **patch_), "2026-01-01")

    def test_one_registration_even_after_repeat_call(self):
        first, again = self.send(), self.send()
        self.assertFalse(first["recovered"])
        self.assertTrue(again["recovered"])
        self.assertEqual(again["platform"]["id"], SID)
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(b"".join(self.client.parts.values()), self.path.read_bytes())
        self.assertEqual(archive_history(self.output)["observed_entries"], {"queued_auto": 1})
        self.assertFalse(list(self.output.rglob("pending.json")))

    def test_existing_receipt_or_title_collision(self):
        self.client.rows.append(dict(self.client.ready, artifactSha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "different package"):
            self.send()
        self.client.rows[:] = [self.client.ready]
        self.assertTrue(self.send()["recovered"])
        self.assertFalse(self.client.posts)
        self.assertEqual(self.client.calls, 0)

    def test_post_timeout_with_visible_receipt(self):
        self.client.uncertain = True
        recovered = self.send()
        self.assertTrue(recovered["recovered"])
        self.assertEqual(self.client.calls, 1)

    def test_post_timeout_blocks_blind_retries_until_confirmed(self):
        self.client.uncertain, self.client.listed = True, False
        with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
            self.send()
        with self.assertRaisesRegex(ValueError, "Unconfirmed"):
            self.send()
        self.client.rows.append(self.client.ready)
        self.assertTrue(self.send()["recovered"])
        self.assertEqual(self.client.calls, 1)
        self.assertFalse(list(self.output.rglob("pending.json")))

    def test_resume_and_pre_registration_recheck(self):
        self.client.parts[0] = self.path.read_bytes()[:128]
        self.client.during_upload = lambda: self.client.rows.append(
            dict(self.client.ready, title="another", id="EVAL-other"))
        with self.assertRaisesRegex(ValueError, "slot"):
            self.send()
        self.assertEqual(self.client.calls, 0)
        self.client.rows.clear()
        self.send()
        self.assertEqual(self.client.posts[-1][1]["uploadId"], "test-upload")
        self.assertEqual(self.client.calls, 1)

    def test_changed_package_must_not_be_registered(self):
        self.client.during_upload = lambda: self.path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.send()
        self.assertEqual(self.client.calls, 0)

    def test_upload_resume_after_connection_interruption(self):
        original = self.client.part

        def drop(uid, i, chunk, transport):
            if i == 1:
                raise RemoteError("interrupted", 0)
            original(uid, i, chunk, transport)

        self.client.part = drop
        with self.assertRaises(RemoteError):
            self.send()
        self.assertEqual(self.client.calls, 0)
        self.client.part = original
        self.send()
        self.assertEqual(self.client.posts[1][1]["uploadId"], "test-upload")
        self.assertEqual(b"".join(self.client.parts.values()), self.path.read_bytes())

    def test_wait_slot_then_send_and_exclusive_lock(self):
        self.client.rows.append(dict(self.client.ready, id="EVAL-prev", title="previous"))
        now = [0]

        def tick(t):
            now[0] += t
            self.client.rows[0]["status"] = "scored"

        with lock(self.output):
            with self.assertRaises(RuntimeError):
                with lock(self.output):
                    self.fail("lock reentrance")
        deliver(self.client, self.output, self.path, self.info, **FORM, agree=True,
                wait_slot=60, poll=5, sleep=tick, clock=lambda: now[0])
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(now[0], 10)


class TransportTests(TempCase):
    def test_authorized_cli_through_http_boundary_to_scored_stage_report(self):
        calls = []

        def fake(host, target, method, headers, body):
            self.assertEqual(host, portal.HOST)
            calls.append((method, target))
            if target.endswith("/evaluation/tasks?event=openlet"):
                response = self.client.tasks()
            elif target.endswith("/evaluation-registrations?event=openlet"):
                response = self.client.teams()
            elif target.endswith("/account/overview"):
                response = self.client.overview()
            elif target.endswith("/evaluation/uploads/init"):
                response = dict(uploadId="upload-demo", transport="local",
                                chunkSize=4096, totalChunks=1)
            elif target.endswith("/upload-demo/parts/0"):
                self.assertEqual(body, self.path.read_bytes())
                return b""
            elif target.endswith("/upload-demo/complete"):
                response = {"completed": True, "sha256": self.info["sha256"]}
            elif target.endswith("/evaluation/submissions"):
                self.assertIn(b'upload-demo', body)
                self.assertIn(b'form-data; name="agreeRules"', body)
                response = self.client.ready
            elif target.endswith("/status?id=" + SID):
                response = dict(self.client.ready, status="scored", score=100,
                    roundReport={"rounds": [dict(round=1, valid=True,
                        values={"total": 100, "components": {"reach": 100}})]},
                    logDetail={"id": "log1"})
            elif target.endswith("/logs?logId=log1"):
                response = {"text": "[eval][第1轮 seed=123] 本轮结束：100分"}
            else:
                self.fail("Unexpected call " + target)
            return json.dumps(response).encode()

        args = parser().parse_args(["submit", str(self.path), "--task-id", TASK, "--team-id", TEAM,
            "--title", "sample", "--description", "example", "--sha256", self.info["sha256"],
            "--out", str(self.output), "--agree-rules", "--watch"])
        with patch.object(portal, "exchange", fake), patch("cli.notify"):
            result = run(args, Client({"OPENLET_TOKEN": "fake"}))
        self.assertEqual(calls.count(("POST", "/api/v1/evaluation/submissions")), 1)
        self.assertEqual(result["tracking"]["platform"]["status"], "scored")
        self.assertEqual(result["tracking"]["analysis"]["seeds"]["groups"][0]["seed"], 123)
        self.assertEqual(archive_history(self.output)["observed_entries"], {"queued_auto": 1, "scored": 1})
        self.assertIn("123", (self.output / SID / "summary.md").read_text(encoding="utf-8"))

    def test_fixed_origin_and_session_not_forwarded_to_storage(self):
        records = []

        def exchange(host, target, method, headers, body):
            records.append((host, target, method, headers, body))
            if target.endswith("/sign/3"):
                return json.dumps(dict(url="https://bucket.oss.example.aliyuncs.com/x?signature=sample",
                                       headers={"x-oss-test": "fake", "Content-Length": "3"})).encode()
            if method == "PUT":
                return b""
            if "/status?" in target:
                return b'{"id":"EVAL-synthetic","status":"evaluating"}'
            return b"[]"

        c = Client({"OPENLET_TOKEN": "sample"})
        with patch.object(portal, "exchange", exchange):
            c.tasks()
            self.assertNotIn("Authorization", records[-1][3])
            c.status(SID)
            self.assertEqual(records[-1][1], "/api/v1/evaluation/submissions/status?id=" + SID)
            self.assertEqual(records[-1][3]["Authorization"], "Bearer sample")
            c.part("upload-id", 3, b"abc", "oss")
            self.assertEqual(records[-1][0], "bucket.oss.example.aliyuncs.com")
            self.assertEqual(records[-1][3], {"x-oss-test": "fake"})
            c.part("upload-id", 3, b"abc", "local")
            self.assertEqual(records[-1][0], portal.HOST)
            self.assertTrue(records[-1][1].endswith("/parts/3"))
            self.assertEqual(records[-1][2], "PUT")
            c.register({"title": "示例", "agreeRules": "true"})
            self.assertEqual(records[-1][1], "/api/v1/evaluation/submissions")
            self.assertIn('name="title"\r\n\r\n示例'.encode(), records[-1][-1])
            self.assertIn("multipart/form-data", records[-1][3]["Content-Type"])
            d = Client({"OPENLET_COOKIE": "test=fixture"})
            d.report(SID, "a+1")
            self.assertIn("runId=a%2B1&download=1", records[-1][1])
            self.assertEqual(records[-1][3]["Cookie"], "test=fixture")

    def test_unrecognized_destination_or_missing_session_stops_before_transfer(self):
        for url in ("https://unrelated.example/a", "http://demo.aliyuncs.com/a",
                    "https://example.com:443/a", "https://demo.aliyuncs.com.example/a"):
            with patch.object(portal, "exchange", return_value=json.dumps({"url": url}).encode()) as sent:
                with self.assertRaises(ValueError):
                    Client({"OPENLET_TOKEN": "fake"}).part("u", 0, b"a", "oss")
                self.assertEqual(sent.call_count, 1)
        for env in ({}, {"OPENLET_TOKEN": "a", "OPENLET_COOKIE": "b"}, {"OPENLET_COOKIE": "a\nb"}):
            with patch.object(portal, "exchange") as exchange:
                with self.assertRaises(ValueError):
                    Client(env).overview()
                exchange.assert_not_called()

    def test_status_identity_and_report_integrity(self):
        with patch.object(portal, "exchange", return_value=b'{"id":"EVAL-wrong"}'):
            with self.assertRaisesRegex(ValueError, "does not match"):
                Client({"OPENLET_TOKEN": "fake"}).status(SID)
        self.client.ready.update(status="scored", roundReport=dict(runId="r1", sha256="0"*64))
        self.client.report = lambda sid, rid: b'{"rounds":[]}'
        entry = follow(self.client, self.root, SID)
        self.assertIn("report", entry["analysis"]["issues"])
        self.assertFalse((self.root / SID / "round-report.json").exists())
        self.assertTrue((self.root / SID / "status.json").exists())

    def test_mock_watch_report_log_and_polling_status_changes(self):
        doc = {"summary": {"valid_rounds": 1, "run_rounds": 1, "average": 20},
               "rounds": [{"round": 1, "valid": True, "values": {"total": 20, "components": {"a": 20}}}]}
        raw = json.dumps(doc).encode()
        src = dict(self.client.ready, status="invalid", score=0,
                   roundReport=dict(runId="run", sha256=hashlib.sha256(raw).hexdigest(),
                                    rows=1, partial=True, bytes=len(raw)),
                   logDetail=dict(id="log", truncated=True), evaluationMessage="EvaluationDeferred")
        statuses = iter([self.client.ready, self.client.ready,
                         dict(self.client.ready, status="evaluating"), src])
        self.client.status = lambda sid: next(statuses)
        self.client.report = lambda sid, run: raw
        self.client.log = lambda sid, log: {"text": "private text\n[eval][第1轮 seed=3] 本轮结束：20分"}
        entry = follow(self.client, self.root, SID, watch=True, sleep=lambda t: None)
        self.assertEqual(len(entry["timeline"]), 3)
        self.assertTrue(entry["analysis"]["verification"]["digest_verified"])
        self.assertTrue(entry["analysis"]["scores"]["partial"])
        self.assertTrue(entry["analysis"]["log"]["truncated"])
        self.assertEqual(entry["analysis"]["alerts"], ["EvaluationDeferred"])
        self.assertEqual(entry["platform"]["score"], 0)
        self.assertEqual(entry["analysis"]["scores"]["total"]["median"], 20)
        self.assertTrue(read(self.root / SID / "round-report.json")["partial"])
        for f in (self.root / SID).glob("*.json"):
            text = f.read_text(encoding="utf-8")
            self.assertNotIn("private text", text)
            self.assertNotIn('"teamName"', text)

    def test_mock_timeout_and_read_only_retry(self):
        clock = [0]
        attempts = [0]

        def poll(sid):
            attempts[0] += 1
            if attempts[0] == 1:
                raise RemoteError("test transient", 503)
            return self.client.ready

        self.client.status = poll
        item = follow(self.client, self.root, SID, watch=True, timeout=10, poll=5,
                      sleep=lambda t: clock.__setitem__(0, clock[0]+t), clock=lambda: clock[0])
        self.assertTrue(item["timed_out"])
        self.assertEqual(len(item["timeline"]), 1)
        self.assertEqual(self.client.calls, 0)

    def test_packaged_cli_can_analyze_without_login_or_python_packages(self):
        source = ROOT / "downloads/embodied-policy-training.zip"
        with zipfile.ZipFile(source) as arc:
            arc.extractall(self.root)
        script = self.root / "embodied-policy-training/scripts/openlet/cli.py"
        events = self.root / "event.jsonl"
        events.write_text('{"round":1,"stage":"start","at_s":0}\n'
                          '{"round":1,"stage":"done","at_s":1.5}\n', encoding="utf-8")
        result = subprocess.run([sys.executable, "-BS", script, "analyze", "--events", events,
                                 "--interval", "start:done", "--save", "result.json"],
                                cwd=self.root, timeout=20, capture_output=True, check=True)
        data = json.loads(result.stdout)["events"]
        self.assertEqual(data["intervals"][0]["duration_s"]["median"], 1.5)
        self.assertTrue((self.root / "result.json").exists())


if __name__ == "__main__":
    unittest.main()
