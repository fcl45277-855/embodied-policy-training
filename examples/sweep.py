"""Controlled one-object changes in the synthetic belt, with paired color tests."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "embodied-policy-training" / "scripts"))

from episodes import require, save_json
from policy import Policy
from toy import Belt, schema


def trial(policy, seed, slot, column, light, tone):
    # Only the simulator receives the intervention. No labels enter propose().
    belt = Belt(seed)
    belt.cols[slot] = column
    belt.sites = (belt.cols - 15.5) / 15.5
    belt.light = light
    belt.colors[slot] = tone
    policy.reset()
    commands = []
    for tick in range(belt.length):
        command = policy.propose(*belt.observe(), now_s=tick / 10., capture_s=tick / 10. - .016)
        sent = belt.step(command)
        commands.append(sent)
        policy.accept(sent)
    return int(belt.hits[slot]), sum(belt.outcome().values()), np.stack(commands)


def sweep(model, out, seeds):
    require(seeds and len(set(seeds)) == len(seeds) and min(seeds) >= 10000,
            "use distinct synthetic seeds >= 10000")
    policy = Policy.load(model)
    require(policy.spec == schema("intercept") and policy.artifact["recipe"] == "intercept",
            "use a synthetic intercept checkpoint")
    out.mkdir(parents=True, exist_ok=False)
    summary = {"synthetic_only": True, "backgrounds": len(seeds), "pairs": 0, "full_trials": 0,
               "different_target_hits": 0, "max_command_change": 0.0}
    with (out / "pairs.jsonl").open("x", encoding="utf-8") as output:
        for seed in seeds:
            for slot in range(3):
                for col in (4, 10, 16, 22, 27):
                    for light in (84, 96, 109, 121, 134, 147, 159, 172):
                        a = trial(policy, seed, slot, col, light, 16)
                        b = trial(policy, seed, slot, col, light, 239)
                        diff = float(np.abs(a[2][:, 0] - b[2][:, 0]).max())
                        rec = {"background": seed, "slot": slot + 1, "column": col, "light": light,
                               "dark_hits": a[0], "light_hits": b[0],
                               "dark_points": a[1], "light_points": b[1],
                               "max_abs_x_change": diff, "switch_flips": int(np.sum(a[2][:, 1] != b[2][:, 1]))}
                        output.write(json.dumps(rec, allow_nan=False) + "\n")
                        summary["pairs"] += 1
                        summary["different_target_hits"] += int(a[0] != b[0])
                        summary["full_trials"] += int(a[1] == 100) + int(b[1] == 100)
                        summary["max_command_change"] = max(summary["max_command_change"], diff)
    summary["trials"] = summary["pairs"] * 2
    save_json(out / "summary.json", summary)
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--seeds", nargs="+", type=int, default=[17000])
    args = cli.parse_args()
    print(json.dumps(sweep(args.model, args.out, args.seeds), indent=2))
