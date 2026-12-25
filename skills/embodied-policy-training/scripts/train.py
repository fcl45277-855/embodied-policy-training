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
from policy import Policy, replay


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
    p.add_argument("--horizon", type=int, default=4)
    p.add_argument("--lr", type=float, default=.003)
    p.add_argument("--event-weight", type=float, default=2.)
    p.add_argument("--ridge", type=float, default=2.)
    p.add_argument("--lead", type=int, default=4)
    p.add_argument("--lag", type=int, default=2)
    p.add_argument("--max-shift", type=float, default=2.)
    args = p.parse_args(argv)
    if not args.audit:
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


def main(argv=None):
    args = arguments(argv)
    spec, train, val, record = read_data(args.data)
    print(json.dumps(record["stats"], ensure_ascii=False))
    if args.audit:
        return
    torch.set_num_threads(args.threads)
    if args.device == "cuda":
        require(torch.cuda.is_available(), "CUDA unavailable")
    args.out.mkdir(parents=True, exist_ok=False)
    common = ("recipe", "threads", "device")
    relevant = {"memory": ("seed", "epochs", "batch", "window", "horizon", "lr", "event_weight"),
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
    model, report = fit(spec, train, val, args)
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
