"""Audit, train and reload a simulation policy. See references/data.md for the format."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import platform
import sys

import numpy as np
import torch

from episodes import digest, read_data, require, save_json
from policy import Policy, load_checkpoint, replay


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--audit", action="store_true", help="validate inputs without training")
    p.add_argument("--out", type=Path, help="fresh run directory")
    p.add_argument("--recipe", choices=["memory", "intercept", "timing"], default="memory")
    p.add_argument("--seed", type=int, default=23)
    p.add_argument("--threads", type=int, default=2)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--epochs", type=int, default=24)
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--window", type=int, default=48)
    p.add_argument("--horizon", type=int, help="memory chunk length, 4 or inherited from parent")
    p.add_argument("--lr", type=float, help="memory learning rate, 0.003 from scratch or 0.0003 to adapt")
    p.add_argument("--init-from", type=Path, help="fine-tune a trusted memory policy.pt with matching channels")
    p.add_argument("--freeze-encoder", action="store_true", help="keep the parent's CNN fixed while adapting")
    p.add_argument("--event-weight", type=float, default=2.)
    p.add_argument("--ridge", type=float, default=2.)
    p.add_argument("--lead", type=int, default=4)
    p.add_argument("--lag", type=int, default=2)
    p.add_argument("--max-shift", type=float, default=2.)
    args = p.parse_args(argv)
    if not args.audit:
        if args.freeze_encoder and not args.init_from:
            p.error("--freeze-encoder requires --init-from")
        if args.init_from and args.recipe != "memory":
            p.error("only memory supports --init-from")
        if args.lr is None:
            args.lr = .0003 if args.init_from else .003
        if args.horizon is None and not args.init_from:
            args.horizon = 4
        if not args.out or args.out.exists():
            p.error("--out must point to a new directory")
        if args.recipe != "memory" and args.device != "cpu":
            p.error("intercept and timing use CPU ridge regression")
        if args.recipe == "timing" and args.lead <= args.max_shift:
            p.error("keep --lead greater than --max-shift")
        for key, value in vars(args).items():
            if type(value) in (int, float) and key != "seed" and (value <= 0 or not math.isfinite(value)):
                p.error(f"{key} must be finite and positive")
        if args.seed < 0 or args.seed >= 2**63:
            p.error("choose a nonnegative 63-bit random seed")
    return args


def starting_point(args, spec, record):
    if args.init_from is None:
        return None
    path = args.init_from
    parent = load_checkpoint(path)
    require(parent["recipe"] == "memory", "fine-tuning requires a memory checkpoint")
    require(parent["spec"] == spec, "parent schema differs: check channel order, units and preprocessing")
    if args.horizon is None:
        args.horizon = parent["horizon"]
    require(parent["horizon"] == args.horizon, "parent and child horizons differ")
    metadata = {"sha256": digest(path), "split_history": "unavailable"}
    # Keep split provenance out of the deployable policy. An isolated checkpoint
    # cannot establish that previous training respected the current validation set.
    run, metrics = path.parent / "run.json", path.parent / "metrics.json"
    if run.is_file() and metrics.is_file():
        summary = json.loads(metrics.read_text(encoding="utf-8"))
        if summary.get("sha256") == metadata["sha256"]:
            previous = json.loads(run.read_text(encoding="utf-8"))
            keys = previous.get("split_keys", {})
            if keys:
                for key, split in keys.items():
                    require(record["split_keys"].setdefault(key, split) == split,
                            "a parent group or recording crosses splits")
                incomplete = previous.get("parent", {}).get("split_history", "checked") != "checked"
                metadata["split_history"] = "partial" if incomplete else "checked"
    if metadata["split_history"] != "checked":
        print("Parent split history incomplete. Verify disjoint groups before interpreting validation.",
              file=sys.stderr)
    record["parent"] = metadata
    return parent


def main(argv=None):
    args = arguments(argv)
    spec, train, val, record = read_data(args.data)
    print(json.dumps(record["stats"], ensure_ascii=False))
    if args.audit:
        return
    torch.set_num_threads(args.threads)
    if args.device == "cuda":
        require(torch.cuda.is_available(), "CUDA unavailable")
    parent = starting_point(args, spec, record)
    args.out.mkdir(parents=True, exist_ok=False)
    common = ("recipe", "threads", "device")
    relevant = {"memory": ("seed", "epochs", "batch", "window", "horizon", "lr", "event_weight",
                           "freeze_encoder"),
                "intercept": ("ridge",), "timing": ("ridge", "lead", "lag", "max_shift")}
    record["settings"] = {k: getattr(args, k) for k in common + relevant[args.recipe]}
    record["versions"] = {"python": platform.python_version(), "numpy": np.__version__,
                          "torch": str(torch.__version__)}
    record["source_sha256"] = {f.name: digest(f) for f in sorted(Path(__file__).parent.glob("*.py"))}
    save_json(args.out / "run.json", record)
    if args.recipe == "timing":
        from timing import fit
    elif args.recipe == "intercept":
        from intercept import fit
    else:
        from memory import fit
    model, report = (fit(spec, train, val, args, parent=parent) if args.recipe == "memory"
                     else fit(spec, train, val, args))
    model["format"] = "embodied-policy-v1"
    # Check that the saved model reproduces the same sequence before promoting it.
    candidate = args.out / "candidate.pt"
    torch.save(model, candidate)
    policy = Policy.load(candidate)
    a = replay(Policy(model), val)
    b = replay(policy, val)
    require(a == b, "serialized policy replay changed")
    report["logged_state_replay"] = b
    if len(val) > 1:
        try:
            report["rotated_images"] = replay(policy, val, rotate=True)
        except ValueError as error:
            report["rotated_images"] = {"failed": str(error)}
    report["sha256"] = digest(candidate)
    report["interpretation"] = "Offline replay on validation states only. Closed-loop behavior is untested."
    save_json(args.out / "metrics.json", report)
    candidate.rename(args.out / "policy.pt")
    print(json.dumps(b, ensure_ascii=False))
    print("Saved", args.out / "policy.pt", report["sha256"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as e:
        sys.exit(f"Training stopped: {e}")
