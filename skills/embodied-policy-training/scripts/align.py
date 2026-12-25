"""Convert one asynchronous, single-episode recording to accepted-command rows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np

from episodes import load_episode, require, validate_spec


def asof(captured, arrived, decisions):
    """Pick the latest capture that had arrived by each decision, even with reordering."""
    for clock in (captured, arrived, decisions):
        require(clock.ndim == 1 and len(clock) > 0 and clock.dtype == np.float64
                and np.isfinite(clock).all(), "expected a vector of finite float64 seconds")
    require(len(captured) == len(arrived) and (captured <= arrived).all(), "invalid arrival times")
    # A late packet from an older exposure must not replace a newer image.
    order = np.argsort(arrived, kind="stable")
    frontier = np.maximum.accumulate(captured[order])
    chosen = np.maximum.accumulate(np.where(
        np.r_[True, np.diff(frontier) > 0], np.arange(len(order)), 0))
    k = np.searchsorted(arrived[order], decisions, side="right") - 1
    require((k >= 0).all(), "decision before first available sample")
    return order[chosen[k]]


def convert(raw, spec):
    event = raw["decision_s"]
    accepted = raw["accepted"]
    require(accepted.shape == event.shape and accepted.dtype == np.bool_, "accepted must be boolean")
    require((np.diff(event) > 0).all() and np.isfinite(event).all(), "invalid decision clock")
    require(raw["sent_s"].shape == event.shape and len(raw["action"]) == len(event),
            "inconsistent command stream")
    result = {name: raw[name][accepted] for name in ("decision_s", "sent_s", "action")}
    if "targets" in raw:
        require(len(raw["targets"]) == len(raw["cam0_capture_s"]), "one label per head frame")
        selected = asof(raw["cam0_capture_s"], raw["cam0_ready_s"], result["decision_s"])
        result["targets"] = raw["targets"][selected]
    cameras, observed, ready = [], [], []
    for name in [f"cam{i}" for i in range(len(spec["cameras"]))] + ["state"]:
        capture, arrival = raw[name + "_capture_s"], raw[name + "_ready_s"]
        indices = asof(capture, arrival, result["decision_s"])
        values = raw[name]
        require(len(values) == len(capture), f"invalid sample count in {name}")
        observed.append(capture[indices])
        ready.append(arrival[indices])
        if name == "state":
            result[name] = values[indices]
        else:
            cameras.append(values[indices])
    result["rgb"] = np.stack(cameras, axis=1)
    result["observed_s"] = np.stack(observed, axis=1)
    result["ready_s"] = np.stack(ready, axis=1)
    return result


def write_episode(raw_path, spec_path, output):
    spec = validate_spec(json.loads(spec_path.read_text(encoding="utf-8")))
    require(output.suffix == ".npz" and not output.exists(), "use a fresh .npz path")
    with np.load(raw_path, allow_pickle=False) as raw:
        rows = convert(raw, spec)
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "aligned.npz"
        np.savez_compressed(file, **rows)
        ep = load_episode(file, "audit", spec)
        with output.open("xb") as dest, file.open("rb") as src:
            shutil.copyfileobj(src, dest)
    print(f"Accepted {len(ep)} commands | oldest sample {ep.age.max():.4f}s")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("recording", type=Path)
    cli.add_argument("spec", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    write_episode(args.recording, args.spec, args.output)
