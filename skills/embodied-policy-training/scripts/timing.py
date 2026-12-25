"""A phase-aligned alternative for demonstrations with a consistent switch order."""

from __future__ import annotations

import numpy as np
import torch

from episodes import binary_ids, require

KNOTS = 16  # interpolation resolution per interval, independent of episode length


def embedding(rgb):
    # Small spatial descriptor of the initial views. Retain color and spatial layout.
    v, h, w, _ = rgb.shape
    h8, w8 = h // 8, w // 8
    grid = rgb[:, :h8 * 8, :w8 * 8].reshape(v, 8, h8, 8, w8, 3)
    pooled = grid.mean((2, 4)) / 255.
    return pooled.reshape(-1)


def regress(x, y, penalty):
    x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
    center, bias = x.mean(0), y.mean(0)
    std = np.maximum(x.std(0), .01)
    z = (x - center) / std
    # Solve in the smaller space. Keep the intercept unpenalized.
    if len(x) < x.shape[1]:
        coef = z.T @ np.linalg.solve(z @ z.T + penalty * np.eye(len(x)), y - bias)
    else:
        coef = np.linalg.solve(z.T @ z + penalty * np.eye(z.shape[1]), z.T @ (y - bias))
    return [center, std, coef, bias]


def apply_fit(model, features):
    center, std, coef, bias = model
    return ((features - center) / std) @ coef + bias


def anchors(ep, ids):
    switches = ep.action[:, ids]
    changes = np.flatnonzero(np.any(np.diff(switches, axis=0) != 0, axis=1)) + 1
    require(len(changes) and changes[-1] < len(ep)-1, "need switches before the final command")
    return np.r_[0, changes, len(ep)-1], switches[np.r_[0, changes]]


def axis(n):
    return np.arange(n) * KNOTS


def align(ep, ts):
    ticks = np.interp(np.arange((len(ts) - 1) * KNOTS + 1), axis(len(ts)), ts)
    return np.stack([np.interp(ticks, np.arange(len(ep)), col) for col in ep.action.T], 1)


def feedback_input(q, old, nominal):
    return np.r_[q, q - old, nominal]


def tensor_list(items):
    return [torch.from_numpy(np.asarray(x, dtype=np.float64)) for x in items]


def fit(spec, train, val, args):
    ids = binary_ids(spec)
    require(ids, "timing needs binary gripper channels")
    labels = [anchors(ep, ids) for ep in train]
    pattern = labels[0][1]
    require(all(np.array_equal(p, pattern) for _, p in labels),
            "switch order varies in training. Use memory or curate a consistent task")
    x = np.stack([embedding(ep.rgb[0]) for ep in train])
    times = np.stack([ts[1:] for ts, _ in labels])
    curves = np.stack([align(ep, ts).ravel() for ep, (ts, _) in zip(train, labels)])
    groups = sorted({ep.group for ep in train})
    require(len(groups) >= 3, "timing requires at least three training groups")
    # Fit each feedback target from a nominal policy that never saw this layout.
    fold_of = {name: i % min(5, len(groups)) for i, name in enumerate(groups)}
    folds = np.array([fold_of[e.group] for e in train])
    estimates = np.zeros_like(times, dtype=float)
    for fold in np.unique(folds):
        keep = folds != fold
        estimates[~keep] = apply_fit(regress(x[keep], times[keep], args.ridge), x[~keep])
    heads, counts = [], []
    for j in range(len(pattern) - 1):
        data, offsets = [], []
        for ep, target, predicted in zip(train, times, estimates):
            tick = int(np.floor(predicted[j])) - args.lead
            if tick < args.lag or tick >= target[j] or tick >= len(ep):
                continue
            data.append(feedback_input(ep.state[tick], ep.state[tick - args.lag], predicted))
            offsets.append(target[j] - predicted[j])
        require(len(data) >= 3, f"event {j} lacks causal samples. Check lead, lag or fit quality")
        heads.append(tensor_list(regress(data, offsets, args.ridge)))
        counts.append(len(data))
    output = regress(x, np.column_stack((times, curves)), args.ridge)
    model = dict(recipe="timing", spec=spec, nominal=tensor_list(output), heads=heads,
                 pattern=torch.as_tensor(pattern), lead=args.lead, lag=args.lag,
                 max_shift=args.max_shift)
    return model, {"cross_fit_groups": len(groups), "feedback_samples": counts,
                   "cross_fit_mae_ticks": np.abs(estimates - times).mean(0).tolist()}


class TimingRuntime:
    def __init__(self, data):
        self.map = [t.numpy() for t in data["nominal"]]
        self.heads = [[t.numpy() for t in items] for items in data["heads"]]
        self.pattern = data["pattern"].numpy()
        self.switch = binary_ids(data["spec"])
        self.lead, self.lag, self.bound = data["lead"], data["lag"], data["max_shift"]
        self.plan, self.history, self.tick = None, [], 0

    def start(self, rgb):
        params = apply_fit(self.map, embedding(rgb))
        n = len(self.pattern)
        predicted = params[:n]
        require(np.isfinite(params).all() and (np.diff(np.r_[0, predicted]) >= 1).all(),
                "invalid predicted timing. Reject this rollout")
        triggers = np.floor(predicted[:-1]).astype(int) - self.lead
        require(triggers[0] >= self.lag, "first switch too early for feedback")
        return (predicted, triggers, params[n:].reshape(n * KNOTS + 1, -1),
                np.r_[0., predicted], axis(n + 1), 0)

    def propose(self, rgb, state):
        nominal, triggers, curve, time, path, j = self.plan or self.start(rgb)
        k = self.tick
        phase = np.interp(k, time, path)
        if j < len(triggers) and k == triggers[j]:
            x = feedback_input(state, self.history[-self.lag], nominal)
            shift = float(np.clip(apply_fit(self.heads[j], x), -self.bound, self.bound))
            # Re-anchor only the future part, without moving the point already reached.
            future = time[time > k].copy()
            require(len(future) >= 2, "invalid feedback horizon")
            index = len(future) - (len(nominal) - j)
            require(index >= 0, "late correction")
            lower = (k if index == 0 else future[index - 1]) + 1.
            upper = future[index + 1] - 1.
            require(lower <= upper, "colliding gripper switches")
            # Switch labels are discrete command indices. Rounding to the nearest
            # step avoids a systematic one-tick delay from thresholding a float.
            predicted = future[index]
            low = max(lower, predicted - self.bound)
            high = min(upper, predicted + self.bound)
            require(low <= high, "correction cannot preserve the switch order")
            future[index] = np.clip(np.rint(predicted + shift), low, high)
            path = np.r_[phase, path[time > k]]
            time = np.r_[k, future]
            j += 1
        i = min(int(phase), len(curve) - 2)
        out = curve[i] + (phase - i) * (curve[i + 1] - curve[i])
        out[self.switch] = self.pattern[min(int(phase // KNOTS), len(self.pattern)-1)]
        next_plan = (nominal, triggers, curve, time, path, j)
        return out.astype(np.float32), (next_plan, state.copy())

    def commit(self, pending, command):
        self.plan, q = pending
        self.history = (self.history + [q])[-self.lag:]
        self.tick += 1
