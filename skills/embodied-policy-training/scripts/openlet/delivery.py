"""Local package checks, resumable upload and guarded one-time registration."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
import zipfile

from portal import EVENT, RemoteError, identifier, require
from tracking import FINISHED, dump, observe, read, utc, visible


CHINA = timezone(timedelta(hours=8))
MAX_FILE = 40 * 1024**3
FORMATS = (".zip", ".tar", ".gz", ".tgz", ".json", ".yaml", ".yml", ".onnx", ".pt", ".pth", ".ckpt")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def stamp(path):
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]


def package_info(path, *, layout="sim", expected=None):
    require(path.is_file() and not path.is_symlink(), "Select a regular local package")
    before = stamp(path)
    require(0 < before[2] <= MAX_FILE and path.name.lower().endswith(FORMATS),
            "Unsupported package type or size")
    notices = []
    if layout == "sim":
        require(path.suffix.lower() == ".zip", "The launcher check requires a ZIP")
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            members = z.infolist()
            names = z.namelist()
            require(names and len(names) == len(set(names)), "Empty ZIP or duplicate member")
            for item in members:
                n = item.filename
                require(n and not n.startswith("/") and "\\" not in n and ".." not in n.split("/")
                        and ":" not in n and not stat.S_ISLNK(item.external_attr >> 16)
                        and not item.flag_bits & 1, "Unsafe path, link or encrypted ZIP member")
            if layout == "sim":
                require("run_with_gpu.sh" in names, "Missing run_with_gpu.sh at ZIP root")
                entry = z.getinfo("run_with_gpu.sh")
                require(entry.file_size <= 1024**2 and entry.external_attr >> 16 & 0o111,
                        "Check launcher size and executable permissions")
                script = z.read(entry).decode("utf-8")
                require(script.startswith("#!") and "\r" not in script,
                        "Use a shebang and LF line endings in the launcher")
                archives = [n for n in names if "/" not in n and n.endswith((".tar", ".tar.gz", ".tgz"))]
                require(len(archives) == 1 and z.getinfo(archives[0]).file_size,
                        "Expected a single nonempty image archive at ZIP root")
                if not re.search(r"(?m)^\s*(?:export\s+)?CONTAINER_NAME\s*=\s*['\"]?[\w.-]+", script):
                    notices.append("Check that the evaluator can read a literal CONTAINER_NAME")
                if archives[0] not in script:
                    notices.append("Check how the launcher resolves the image archive name")
            require(z.testzip() is None, "ZIP CRC failure")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024**2), b""):
            h.update(block)
    require(stamp(path) == before, "Package changed during verification")
    digest = h.hexdigest()
    if expected is not None:
        require(expected.lower().removeprefix("sha256:") == digest, "Package SHA-256 mismatch")
    return dict(name=path.name, bytes=before[2], sha256=digest, stamp=before,
                layout=layout, notices=notices)


@contextmanager
def lock(folder):
    """An OS lock releases on process exit. A pending registration survives it."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "submit.lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                if not f.tell():
                    f.write(b"0")
                    f.flush()
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Another registration is in progress") from None
        yield


def upload(client, path, info, state, *, timeout=3600, sleep=time.sleep, clock=time.monotonic,
           notify=None):
    require(stamp(path) == info["stamp"], "Package changed before upload")
    old = read(state, {})
    fp = f"{path.name}:{info['bytes']}:{info['stamp'][3] // 1000000}"
    if old:
        require(old.get("sha256") == info["sha256"] and old.get("fingerprint") == fp,
                "Resume state does not match this exact file")
    endpoint = "/evaluation/uploads"
    request = dict(uploadId=old.get("uploadId", ""), fileName=path.name, fileSize=info["bytes"],
                   fingerprint=fp, direct=True)
    data = client.post(endpoint + "/init", request)
    uid = identifier(data.get("uploadId") or request["uploadId"])
    require(not old or uid == old["uploadId"], "Unexpected resume ID change")
    dump(state, dict(fingerprint=fp, sha256=info["sha256"], uploadId=uid))
    base = f"{endpoint}/{uid}"
    require(data.get("state") != "failed", "Upload failed. Check server status before restarting.")
    if not data.get("completed") and data.get("state") not in ("queued", "processing"):
        size, count = int(data["chunkSize"]), int(data["totalChunks"])
        require(0 < size <= 256 * 1024**2 and count == (info["bytes"] + size - 1) // size,
                "Unsupported or inconsistent chunk dimensions")
        done = {int(v) for v in data.get("uploadedParts", [])}
        require(all(0 <= i < count for i in done), "Invalid uploaded part list")
        with path.open("rb") as f:
            for index in range(count):
                if index in done:
                    continue
                require(stamp(path) == info["stamp"], "Package changed during upload")
                f.seek(index * size)
                chunk = f.read(size)
                require(len(chunk) == min(size, info["bytes"] - index * size), "Short read")
                for attempt in range(4):
                    try:
                        client.part(uid, index, chunk, data["transport"])
                        break
                    except RemoteError as error:
                        if attempt == 3 or not error.temporary:
                            raise
                        sleep(2**attempt)
                done.add(index)
                if notify:
                    notify(dict(phase="upload", completed_parts=len(done), parts=count))
        try:
            data = client.post(base + "/complete", {"async": True})
        except RemoteError as error:
            if not error.temporary:
                raise
            data = client.request(base + "/status")
    deadline = clock() + timeout
    while data.get("completed") is not True:
        require(data.get("state") != "failed", "Server could not process package")
        require(clock() < deadline, "Upload processing timed out. Resume with the same command.")
        sleep(min(5, max(0, deadline - clock())))
        data = client.request(base + "/status")
    require(stamp(path) == info["stamp"], "Package changed before registration")
    if data.get("sha256"):
        require(data["sha256"].lower().removeprefix("sha256:") == info["sha256"],
                "Server upload checksum mismatch")
    return uid


def task_open(task, today):
    require(task.get("eventSlug") == EVENT and task.get("mode") in ("线上仿真", "仿真")
            and task.get("status") == "open" and not task.get("offlineOnly"),
            "Task is not open for online simulation")
    require((not task.get("openAt") or today >= task["openAt"][:10])
            and (not task.get("closeAt") or today <= task["closeAt"][:10]),
            "Outside the submission window")


def one(items, key):
    found = [item for item in items if item.get("id") == key]
    require(len(found) == 1, "Expected one matching task or confirmed registration")
    return found[0]


def matches_team(row, team):
    if row.get("registrationId"):
        return row["registrationId"] == team["id"]
    return not row.get("teamName") or row["teamName"].strip() == team["teamName"].strip()


def confirm_identity(row, fields, info, *, strict=False):
    identifier(row.get("id"), "EVAL-")
    for key in ("taskId", "registrationId", "teamName", "title"):
        if row.get(key):
            require(row[key] == fields[key], f"Receipt mismatch: {key}")
    if row.get("artifactSize") is not None:
        require(int(row["artifactSize"]) == info["bytes"], "Receipt size mismatch")
    digest = row.get("artifactSha256")
    if digest:
        require(digest.lower().removeprefix("sha256:") == info["sha256"],
                "A submission with this title has a different package")
    if strict:
        require(digest and row.get("taskId") == fields["taskId"]
                and row.get("title") == fields["title"]
                and (row.get("registrationId") or row.get("teamName")),
                "Cannot safely match a previous registration. Check its status by ID.")


def inventory(client, task_id, team_id, title, description, info, *, today=None):
    task = one(client.tasks(), task_id)
    team = one(client.teams(), team_id)
    account = client.overview()
    subs = account.get("evaluationSubmissions")
    require(isinstance(subs, list), "Account did not return submission history")
    fields = dict(board=EVENT, taskId=task_id, registrationId=team_id, teamName=team["teamName"],
                  contactName=(account.get("user") or {}).get("name") or team.get("leaderName"),
                  organization=team.get("school") or team.get("organization") or "",
                  title=title, description=description, agreeRules="true")
    require(all(isinstance(v, str) and v.strip() for k, v in fields.items() if k != "organization"),
            "Missing team, account name or submission text")
    current = [r for r in subs if r.get("taskId") == task_id and matches_team(r, team)]
    same = [r for r in current if r.get("title") == title]
    require(len(same) <= 1, "An existing title is ambiguous. Inspect submissions.")
    if same:
        row = dict(same[0])
        if not row.get("artifactSha256") or not (row.get("registrationId") or row.get("teamName")):
            row.update(client.status(row["id"]))
        confirm_identity(row, fields, info, strict=True)
        return fields, row, []
    today = today or datetime.now(CHINA).date().isoformat()
    task_open(task, today)
    active = [r["id"] for r in current if r.get("status") not in FINISHED]
    # The platform decides actual quotas, including returned or shared slots.
    if task.get("remainingSubmissions") is not None:
        require(int(task["remainingSubmissions"]) > 0, "No submission quota left")
    return fields, None, active


def deliver(client, root, path, info, *, task_id, team_id, title, description, agree=False,
            dry_run=False, wait_slot=0, poll=30, notify=None, sleep=time.sleep, clock=time.monotonic):
    identifier(task_id, "TASK-")
    identifier(team_id)
    require(dry_run or agree is True, "User agreement to the competition rules is required")
    require(title.strip() and description.strip() and title.strip() == title,
            "Provide a description and a title without surrounding whitespace")
    require(poll >= 5 and wait_slot >= 0, "Invalid polling settings")
    inspection = dict(task_id=task_id, team_id=team_id, title=title, description=description, info=info)
    if dry_run:
        _, same, active = inventory(client, **inspection)
        return dict(dry_run=True, existing=visible(same) if same else None,
                    active=active, ready=not active and not same, sha256=info["sha256"],
                    notices=info["notices"])
    folder = root / "deliveries" / sha((team_id + "\n" + task_id).encode())
    key = sha(json.dumps([task_id, team_id, title, info["sha256"]]).encode())
    receipt = folder / (key + ".receipt.json")
    pending = folder / "pending.json"
    state = folder / (key + ".upload.json")

    def save(row, recovered):
        result = dict(platform=visible(row), recovered=recovered, sha256=info["sha256"],
                      recorded_at=utc())
        dump(receipt, result)
        if read(pending, {}).get("key") == key:
            pending.unlink()
        if row.get("status"):
            observe(root, row["id"], row, result["recorded_at"])
        return result

    with lock(folder):
        if receipt.exists():
            old = read(receipt)
            require(old["sha256"] == info["sha256"], "Local receipt checksum mismatch")
            row = client.status(old["platform"]["id"])
            require(row.get("taskId", task_id) == task_id and row.get("title", title) == title,
                    "Saved receipt refers to a different submission")
            if row.get("artifactSha256"):
                require(row["artifactSha256"].lower().removeprefix("sha256:") == info["sha256"],
                        "Receipt checksum mismatch")
            return save(row, True)
        deadline = clock() + wait_slot
        while True:
            fields, same, active = inventory(client, **inspection)
            if same:
                return save(same, True)
            require(not pending.exists(), "Unconfirmed registration. Check status before any new POST.")
            if not active:
                break
            remaining = deadline - clock()
            require(remaining > 0, "An evaluation is already active for this team and task")
            if notify:
                notify(dict(phase="waiting_for_slot", active=active))
            sleep(min(poll, remaining))
        uid = upload(client, path, info, state, notify=notify, sleep=sleep, clock=clock)
        latest, same, active = inventory(client, **inspection)
        if same:
            return save(same, True)
        require(not active and latest == fields, "Submission slot or registration changed during upload")
        require(stamp(path) == info["stamp"], "Package changed immediately before registration")
        # A crash or an ambiguous response must never turn into a second POST.
        with pending.open("x", encoding="utf-8") as f:
            json.dump(dict(key=key, sha256=info["sha256"], requested_at=utc()), f)
            f.flush()
            os.fsync(f.fileno())
        try:
            row = client.register(dict(fields, artifactUploadId=uid))
            require(isinstance(row, dict), "Invalid registration reply")
            confirm_identity(row, fields, info)
        except (RemoteError, KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, RemoteError) and exc.code in (400, 401, 403, 413, 415, 422):
                # Explicit refusal, never retry automatically.
                pending.replace(folder / (key + ".refused.json"))
                raise
            try:
                _, same, _ = inventory(client, **inspection)
                if same:
                    return save(same, True)
            except (RemoteError, ValueError, KeyError, TypeError):
                pass
            raise RuntimeError("Registration unconfirmed. Pending guard retained. "
                               "Reconcile using this same command and output directory.") from None
        return save(row, False)
