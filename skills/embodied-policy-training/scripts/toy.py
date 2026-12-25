"""Three teaching simulators. Their scores are unrelated to official task scores."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from episodes import require, save_json
from policy import Policy


def schema(kind):
    if kind == "intercept":
        return dict(simulator=kind, cameras=["head"], height=32, width=32,
                    state=["measured_x"], action=["target_x", "push"],
                    binary=["push"], max_age_s=.06)
    return dict(simulator=kind, cameras=["head", "wrist"], height=16, width=16,
                state=["position", "jaw", "drive", "ready"],
                action=["delta" if kind == "cue" else "target", "close"], binary=["close"],
                max_age_s=.06)


class Belt:
    """Three caps disappear four steps before the pusher can touch them."""

    def __init__(self, seed):
        rng = np.random.default_rng(seed)
        self.t, self.x, self.length = 0, 0., 56
        self.arrivals = np.array([12, 30, 48]) + rng.integers(-1, 2, 3)
        self.cols = rng.integers(4, 28, 3)
        self.sites = (self.cols - 15.5) / 15.5
        self.colors = rng.choice([16, 239], 3)
        self.light = int(rng.integers(84, 173))
        self.hits = np.zeros(3, dtype=int)

    def observe(self):
        frame = np.full((1, 32, 32, 3), self.light, dtype=np.uint8)
        self.label = np.zeros(3)
        for j, steps in enumerate(self.arrivals - self.t):
            if 4 <= steps <= 10:
                r, c = 4 + (10 - steps) * 4, self.cols[j]
                frame[0, r-1:r+2, c-1:c+2, :] = self.colors[j]
                # Offline label is relative to exposure, not the later decision.
                self.label[:] = [j + 1, self.sites[j], steps / 10. + .016]
        return frame, np.array([self.x], np.float32)

    def teacher(self):
        gap = self.t - self.arrivals
        x = self.sites @ np.clip((5 - np.abs(gap)) / 3., 0., 1.)
        return np.array([x, float(np.isin(gap, [0, 1]).any())], np.float32)

    def step(self, proposed):
        command = proposed.copy()
        command[0] = np.clip(command[0], -1., 1.)
        self.x += .72 * (float(command[0]) - self.x)
        if command[1] == 1:
            self.hits += (np.isin(self.t - self.arrivals, [0, 1])
                          & (np.abs(self.x - self.sites) < .09))
        self.t += 1
        return command

    def outcome(self):
        return {"contact": 20 * int(sum(self.hits > 0)), "sustain": 10 * int(sum(self.hits == 2)),
                "complete": 10 * int((self.hits == 2).all())}

    def factors(self):
        return {"light": "dim" if self.light < 128 else "bright",
                "color": "".join("D" if c < 128 else "L" for c in self.colors),
                "position": "".join("L" if x < 0 else "R" for x in self.sites)}


class Rail:
    """A delayed visual cue or a fixed sequence with changing actuator lag."""

    def __init__(self, kind, seed):
        rng = np.random.default_rng(seed)
        self.kind, self.t = kind, 0
        self.x = float(rng.uniform(-.06, .06))
        self.goal = float(rng.choice([-1, 1]) * rng.uniform(.56, .66))
        self.light = int(rng.integers(13, 45))
        self.push = float(rng.choice([-1, 1]) * rng.uniform(.05, .12))
        self.push_tick = 14
        self.delay = int(rng.choice([-1, 0, 1]))
        self.jaw, self.drive = 0, 0.
        self.reached, self.latched = False, False
        self.events = np.array([10, 21, 32]) + self.delay
        self.sites = np.array([self.goal, -self.goal * .7, self.goal * .6])
        self.changed = []
        self.length = 24 if kind == "cue" else 40

    def observe(self):
        rgb = np.full((2, 16, 16, 3), self.light, np.uint8)
        if self.kind == "timing" or self.t < 4:
            rgb[0, 1:15, 1:15] = [224, 60, 40] if self.goal < 0 else [40, 75, 224]
        col = int(np.clip(round((self.x + 1) * 7), 0, 14))
        rgb[1, :, col:col + 2] = 205
        return rgb, np.array([self.x, self.jaw, self.drive, float(self.t >= 4)], np.float32)

    def teacher(self):
        if self.kind == "cue":
            delta = np.clip(self.goal - self.x, -.13, .13) if self.t >= 4 else 0.
            return np.array([delta, float(abs(self.goal - self.x) < .075)], np.float32)
        target = self.sites[int(self.t >= 14) + int(self.t >= 25)]
        return np.array([target, int((self.t >= self.events).sum()) % 2], np.float32)

    def step(self, proposed):
        command = proposed.copy()
        ready = self.t >= 4
        if self.kind == "cue":
            command[0] = np.clip(command[0], -.13, .13)
            self.drive = command[0] if ready else 0.
            self.x = float(np.clip(self.x + self.drive, -1, 1))
            if self.t == self.push_tick:
                self.x += self.push
        else:
            command[0] = np.clip(command[0], -1, 1)
            # A measurable load affects tracking and the time when each grip is effective.
            self.drive = float(.45 - .12 * self.delay)
            self.x += self.drive * (float(command[0]) - self.x)
        if self.jaw != command[1]:
            self.changed.append((self.t, self.x))
        self.jaw = int(command[1])
        self.reached |= abs(self.goal - self.x) < .10
        self.latched |= self.jaw == 1 and abs(self.goal - self.x) < .085
        self.t += 1
        return command

    def outcome(self):
        if self.kind == "cue":
            return {"reach": int(self.reached) * 35, "close": int(self.latched) * 35,
                    "hold": int(self.jaw and abs(self.goal - self.x) < .1) * 30}
        if len(self.changed) != 3:
            return {"aligned": 0, "on_time": 0, "complete": 0}
        aligned = sum(int(abs(x - s) < .13) for (_, x), s in zip(self.changed, self.sites))
        on_time = sum(int(t == e) for (t, _), e in zip(self.changed, self.events))
        return {"aligned": aligned * 15, "on_time": on_time * 15,
                "complete": int(aligned == on_time == 3) * 10}

    def factors(self):
        return {"light": "dim" if self.light < 29 else "bright",
                "side": "left" if self.goal < 0 else "right"}


def environment(kind, seed):
    return Belt(seed) if kind == "intercept" else Rail(kind, seed)


def expert_episode(kind, seed, recovery=False):
    env = environment(kind, seed)
    if recovery:
        require(kind == "cue", "disturbed demonstrations are available for cue only")
        noise = np.random.default_rng(seed + 90001)
        env.push_tick = int(noise.integers(8, 20))
        env.push = float(noise.choice([-1, 1]) * noise.uniform(.125, .21))
    images, states, actions, labels = [], [], [], []
    for _ in range(env.length):
        rgb, state = env.observe()
        images.append(rgb)
        states.append(state)
        if kind == "intercept":
            labels.append(env.label.copy())
        actions.append(env.step(env.teacher()))
    require(sum(env.outcome().values()) == 100, "toy teacher failed")
    sent = np.arange(env.length, dtype=np.float64) / 10. + .05
    capture = sent[:, None] - ([.02, .006] if labels else [.02, .025, .006])
    rows = dict(rgb=np.stack(images), state=np.stack(states), action=np.stack(actions),
                observed_s=capture, ready_s=capture + .001, decision_s=sent - .004, sent_s=sent)
    if labels:
        rows["targets"] = np.stack(labels)
    return rows


def make(root, kind, n_train, n_val, recovery=False):
    require(3 <= n_train and 1 <= n_val and n_train + n_val <= 10000, "bad demonstration count")
    require(not recovery or kind == "cue", "recovery pairs apply only to cue")
    root.mkdir(parents=True, exist_ok=False)
    save_json(root / "spec.json", schema(kind))
    with (root / "episodes.jsonl").open("x", encoding="utf-8") as index:
        for seed in range(n_train + n_val):
            name = f"episode_{seed:05}.npz"
            np.savez_compressed(root / name, **expert_episode(kind, seed))
            row = dict(file=name, group=f"{kind}-{seed}", split="train" if seed < n_train else "val")
            index.write(json.dumps(row) + "\n")
            if recovery and seed < n_train:
                # Pair the same scene with a second teacher recovery, never cross the split.
                row["file"] = f"recovery_{seed:05}.npz"
                np.savez_compressed(root / row["file"], **expert_episode(kind, seed, recovery=True))
                index.write(json.dumps(row) + "\n")
    print(f"Wrote {n_train * (1 + recovery)} train and {n_val} validation demonstrations to {root}")


def run(checkpoint, out, count, start):
    require(count > 0 and start >= 10000, "use held-out toy seeds >=10000")
    policy = Policy.load(checkpoint)
    kind = policy.spec.get("simulator")
    require(kind in ("cue", "timing", "intercept") and schema(kind) == policy.spec, "toy checkpoints only")
    totals = []
    with out.open("x", encoding="utf-8") as stream:
        for seed in range(start, start + count):
            env = environment(kind, seed)
            policy.reset()
            for _ in range(env.length):
                rgb, state = env.observe()
                u = policy.propose(rgb, state, now_s=env.t / 10., capture_s=env.t / 10. - .016)
                policy.accept(env.step(u))
            scores = env.outcome()
            total = sum(scores.values())
            totals.append(total)
            row = dict(case=f"{kind}-{seed}", condition=f"synthetic-v1-{kind}", valid=True,
                       action=total, total=total, components=scores,
                       factors=env.factors())
            stream.write(json.dumps(row) + "\n")
    print(f"Synthetic {kind} only | mean {np.mean(totals):.2f} | full {totals.count(100)}/{count}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    create = sub.add_parser("make")
    create.add_argument("root", type=Path)
    create.add_argument("--kind", choices=["cue", "timing", "intercept"], default="cue")
    create.add_argument("--train", type=int, default=48)
    create.add_argument("--val", type=int, default=8)
    create.add_argument("--recovery", action="store_true", help="extra disturbed training pairs for cue")
    ev = sub.add_parser("run")
    ev.add_argument("policy", type=Path)
    ev.add_argument("out", type=Path)
    ev.add_argument("--count", type=int, default=24)
    ev.add_argument("--start", type=int, default=10000)
    args = cli.parse_args()
    if args.command == "make":
        make(args.root, args.kind, args.train, args.val, args.recovery)
    else:
        torch.set_num_threads(1)
        run(args.policy, args.out, args.count, args.start)
