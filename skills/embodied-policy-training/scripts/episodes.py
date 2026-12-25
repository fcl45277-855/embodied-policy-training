"""Small, explicit boundary between a robot's recording format and the learners."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def save_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                          encoding="utf-8")


@dataclass
class Episode:
    group: str
    rgb: np.ndarray
    state: np.ndarray
    action: np.ndarray
    age: np.ndarray
    decision_s: np.ndarray
    capture_s: np.ndarray
    targets: np.ndarray | None = None

    def __len__(self):
        return len(self.state)


def validate_spec(spec):
    for field in ("cameras", "state", "action", "binary"):
        names = spec[field]
        require(isinstance(names, list) and all(isinstance(x, str) and x.strip() for x in names),
                f"expected names in {field}")
        require((names or field == "binary") and len(names) == len(set(names)),
                f"empty or duplicate channels in {field}")
    require(set(spec["binary"]).issubset(spec["action"]), "binary channels must be actions")
    require(len(spec["binary"]) < len(spec["action"]), "need a continuous action channel")
    for k in ("height", "width"):
        require(type(spec[k]) is int and spec[k] >= 8, f"invalid {k}")
    limit = spec["max_age_s"]
    require(type(limit) in (float, int) and 0 < limit < float("inf"), "invalid max_age_s")
    return spec


def binary_ids(spec):
    return [spec["action"].index(name) for name in spec["binary"]]


def observation_shape(spec):
    return (len(spec["cameras"]), spec["height"], spec["width"], 3)


def load_episode(path, group, spec):
    """One row per accepted command. All clocks must share a time base."""
    fields = {"rgb", "state", "action", "observed_s", "ready_s", "decision_s", "sent_s"}
    with np.load(path, allow_pickle=False) as data:
        require(set(data.files) in (fields, fields | {"targets"}) and len(data.files) == len(set(data.files)),
                "unexpected fields or missing arrays")
        rgb, q, u = data["rgb"], data["state"], data["action"]
        observed, ready = data["observed_s"], data["ready_s"]
        decision, sent = data["decision_s"], data["sent_s"]
        targets = data["targets"] if "targets" in data.files else None
    n = len(sent)
    require(n >= 2 and sent.shape == (n,), "invalid episode length or command clock")
    require(rgb.dtype == np.uint8 and rgb.shape == (n, *observation_shape(spec)), "bad RGB schema")
    for x, key in ((q, "state"), (u, "action")):
        require(x.shape == (n, len(spec[key])) and x.dtype.kind == "f" and np.isfinite(x).all(),
                f"bad {key} schema or non-finite values")
    require(observed.shape == (n, 1 + len(spec["cameras"])), "need one clock per camera plus state")
    require(ready.shape == observed.shape and decision.shape == sent.shape, "wrong time dimensions")
    require(all(t.dtype == np.float64 and np.isfinite(t).all() for t in (sent, observed, ready, decision)),
            "use finite float64 seconds")
    require((np.diff(sent) > 0).all() and (np.diff(observed, axis=0) >= 0).all()
            and (np.diff(decision) > 0).all() and (np.diff(ready, axis=0) >= 0).all(),
            "clock moved backwards or command duplicated")
    require((observed <= ready).all() and (ready <= decision[:, None]).all(), "future observation")
    require((decision <= sent).all() and (sent[:-1] <= decision[1:]).all(), "overlapping control steps")
    age = sent[:, None] - observed
    require((age <= spec["max_age_s"]).all(), "stale observation")
    require(np.isin(u[:, binary_ids(spec)], [0., 1.]).all(), "nonbinary switch")
    q, u = q.astype(np.float32), u.astype(np.float32)
    require(np.isfinite(q).all() and np.isfinite(u).all(), "values outside float32 range")
    if targets is not None:
        require(targets.shape == (n, 3) and targets.dtype.kind == "f" and np.isfinite(targets).all(),
                "targets must be float [T,3]")
        slot = targets[:, 0]
        require((slot == np.floor(slot)).all() and (slot >= 0).all(), "invalid slot")
        require((targets[slot > 0, 2] > 0).all(), "arrival must follow visible capture")
    return Episode(group, rgb, q, u, age, decision, observed[:, 0], targets)


def read_data(root):
    root = Path(root).resolve()
    spec = validate_spec(json.loads((root / "spec.json").read_text(encoding="utf-8")))
    index = root / "episodes.jsonl"
    split_of, seen, paths = {}, {}, set()
    recordings = set()
    samples = {"train": [], "val": []}
    fingerprints = []
    split_keys = {}
    for line in index.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        group, split = row["group"], row["split"]
        require(isinstance(group, str) and group.strip() and split in (*samples, "test"),
                "invalid group or split")
        require(split_of.setdefault(group, split) == split, "group crosses splits")
        split_keys["group:" + hashlib.sha256(group.encode("utf-8")).hexdigest()] = split
        rel = Path(row["file"])
        path = (root / rel).resolve()
        require(not rel.is_absolute() and path.is_relative_to(root) and path.suffix == ".npz"
                and path.is_file() and path not in paths, "unsafe, missing or duplicated path")
        paths.add(path)
        # A sealed test entry reserves a group. Fitting never opens the file.
        if split == "test":
            continue
        sha = digest(path)
        require(sha not in seen, "duplicate recording")
        seen[sha] = split
        try:
            ep = load_episode(path, group, spec)
        except (ValueError, OSError, KeyError) as exc:
            raise ValueError(f"{rel}: {exc}") from exc
        content = hashlib.sha256()
        for values in (ep.rgb, ep.state, ep.action):
            content.update(np.ascontiguousarray(values))
        fingerprint = content.hexdigest()
        require(fingerprint not in recordings, "duplicate data even after repacking")
        recordings.add(fingerprint)
        split_keys["episode:" + fingerprint] = split
        samples[split].append(ep)
        fingerprints.append({"file": rel.as_posix(), "group": group, "split": split, "sha256": sha})
    require(all(samples.values()), "both train and val demonstrations are required")
    stats = {}
    for name, items in samples.items():
        ages = np.concatenate([e.age for e in items])
        stats[name] = {"groups": len({e.group for e in items}), "episodes": len(items),
                       "commands": len(ages), "max_age_s": float(ages.max()),
                       "age_p95_s": np.percentile(ages, 95, axis=0).tolist()}
    stats["sealed_groups"] = sum(x == "test" for x in split_of.values())
    record = {"schema": spec, "manifest_sha256": digest(index), "inputs": fingerprints,
              "stats": stats, "split_keys": split_keys}
    return spec, samples["train"], samples["val"], record


def normalizers(episodes, spec):
    """Compute statistics only on the fit partition. Keep switches in physical units."""
    out = {}
    for key in ("state", "action"):
        a = np.concatenate([getattr(e, key) for e in episodes]).astype(np.float64)
        center, spread = a.mean(0), a.std(0)
        spread[spread < 1e-6] = 1.
        if key == "action":
            center[binary_ids(spec)] = 0.
            spread[binary_ids(spec)] = 1.
        out[key] = (center.astype(np.float32), spread.astype(np.float32))
    return out
