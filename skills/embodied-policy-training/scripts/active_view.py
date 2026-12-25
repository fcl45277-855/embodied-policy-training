"""Learn when to look again in a synthetic fork-in-the-road task. No hardware or ML packages."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from compare import validate
from probes import analyze, plan, save_plan


def demonstrations():
    """A training world supplies both views and the demonstrator's turn."""
    for symbol, turn in [("circle", "left"), ("stripe", "right")]:
        yield symbol, symbol, turn
        yield "occluded", symbol, turn


def majority(counts):
    return min(counts, key=lambda turn: (-counts[turn], turn))


class ViewPolicy:
    """Fit empirical turn frequencies and the observed value of a second view."""

    def __init__(self, examples, cost):
        validate(0 <= cost <= 1, "cost must be in [0, 1] success units")
        self.cost = cost
        self.front = defaultdict(Counter)
        self.both = defaultdict(lambda: defaultdict(Counter))
        for front, side, turn in examples:
            self.front[front][turn] += 1
            self.both[front][side][turn] += 1
        self.gain = {}
        for front, counts in self.front.items():
            with_view = sum(max(c.values()) for c in self.both[front].values())
            self.gain[front] = (with_view - max(counts.values())) / counts.total()

    def decide(self, front, allowed, observe_side):
        if front not in self.front:
            raise ValueError("unseen front symbol")
        counts = self.front[front]
        peek = allowed and self.gain[front] > self.cost
        if peek:
            # The control removes the symbol only after the decision to look.
            counts = self.both[front].get(observe_side(), counts)
        return majority(counts), peek


def write_json(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(value, out, indent=2, allow_nan=False)
        out.write("\n")


def run_condition(root, policy, masked):
    # Different trial IDs, same two latent states. No real scene diversity is implied.
    world = dict(zip([f"fork-{i}" for i in range(8)],
                     ["stripe", "circle", "circle", "stripe", "circle", "stripe", "stripe", "circle"]))
    name = "masked" if masked else "informative"
    folder = root / name
    folder.mkdir()
    design = dict(condition=f"synthetic-fork-{name}", blocks=list(world),
                  factors={"sign": ["clear", "hidden"], "view": ["front", "optional"]},
                  fixed={"cost": policy.cost, "side_masked": masked, "decision_steps": 2})
    write_json(folder / "design.json", design)
    trials = plan(design)
    save_plan(folder / "plan.jsonl", trials)
    observations = []
    with (folder / "results.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
        for trial in trials.values():
            symbol = world[trial["block"]]
            front = symbol if trial["factors"]["sign"] == "clear" else "occluded"
            allowed = trial["factors"]["view"] == "optional"
            # Looking and waiting each consume a step. Only looking can reveal the symbol.
            side = None if masked else symbol
            turn, peek = policy.decide(front, allowed, lambda: side)
            target = "left" if symbol == "circle" else "right"
            success = int(turn == target)
            row = dict(trial, valid=True, action=success, total=success, front=front,
                       observed_side=side if peek else None, peek=peek, turn=turn)
            stream.write(json.dumps(row) + "\n")
            observations.append(row)
    report = analyze(design, folder / "results.jsonl")
    for cell, stats in report["cells"].items():
        rows = [r for r in observations if r["cell"] == cell]
        stats.update(successes=sum(r["action"] for r in rows), looks=sum(r["peek"] for r in rows))
    return report


def run(root, cost=0.1):
    policy = ViewPolicy(demonstrations(), cost)
    root.mkdir(parents=True, exist_ok=False)
    report = dict(synthetic=True, cost=cost, estimated_gain=policy.gain,
                  informative=run_condition(root, policy, False),
                  masked=run_condition(root, policy, True))
    write_json(root / "summary.json", report)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True, help="new directory")
    cli.add_argument("--cost", type=float, default=0.1, help="cost of one look in success units")
    args = cli.parse_args()
    try:
        result = run(args.out, args.cost)
        print("Synthetic only. Same policy and time budget. Correct turns / trials, side looks:")
        for name in ("informative", "masked"):
            for stats in result[name]["cells"].values():
                f = stats["factors"]
                print(f"{name:11} {f['sign']:6} {f['view']:8} "
                      f"{stats['successes']}/{stats['valid']}, looks={stats['looks']}")
    except (OSError, ValueError) as error:
        cli.error(str(error))
