"""Learn position, time-to-contact and motor commands for a moving object.

The teaching camera sees at most one high-contrast cap at a time. Replace the
centroid extractor with a trained landmark detector for clutter or overlap.
"""

from __future__ import annotations

import numpy as np
import torch

from episodes import binary_ids, require
from timing import regress, apply_fit, tensor_list


def detect(frame):
    """Contrast against the border, invariant to switching a light cap to a dark cap."""
    frame = frame.astype(np.float64) / 255.
    edge = np.concatenate([frame[0], frame[-1], frame[:, 0], frame[:, -1]])
    contrast = np.linalg.norm(frame - np.median(edge, 0), axis=2)
    weights = (np.maximum(contrast - np.percentile(contrast, 75), 0)) ** 2
    mass = max(weights.sum(), 1.e-12)
    u = weights.sum(0) @ np.linspace(-1, 1, frame.shape[1]) / mass
    v = weights.sum(1) @ np.linspace(-1, 1, frame.shape[0]) / mass
    return float(weights.mean()), np.array([u, v, u*v, u*u, v*v])


def visibility_cut(energy, visible):
    """Optimize balanced classification error on training images only."""
    ordered = np.argsort(energy)
    x, y = energy[ordered], visible[ordered]
    require(y.any() and (~y).any(), "need both visible and empty training frames")
    errors = np.cumsum(y) / y.sum() + 1 - np.cumsum(~y) / (~y).sum()
    choices = np.flatnonzero(np.diff(x) > 0)
    require(len(choices), "constant visual input")
    j = choices[np.argmin(errors[choices])]
    require(errors[j] < 1., "contrast does not identify targets in this crop")
    return float((x[j] + x[j + 1]) / 2)


def motor_features(stats, elapsed, dt):
    # Each slot contributes only after evidence arrives. Repeated images add no mass.
    mass, wx, we = stats.T
    x = wx / np.maximum(mass, 1.)
    event = we / np.maximum(mass, 1.)
    phase = (elapsed - event) / dt
    rbf = np.exp(-.5 * ((phase[:, None] - np.arange(-7, 8)) / .83) ** 2)
    spatial = np.stack((np.ones_like(x), x, x*x), 1)
    return (rbf[:, :, None] * spatial[:, None, :] * (mass > 0)[:, None, None]).ravel()


class Evidence:
    def __init__(self, data):
        self.map = [t.numpy() for t in data["camera"]]
        self.centers = data["centers"].numpy()
        self.threshold = data["threshold"]
        self.dt = data["dt"]
        self.origin = None
        self.last_seen = self.last_decision = -np.inf
        self.stats = np.zeros((len(self.centers), 3))

    def propose(self, frame, now, capture):
        require(now > self.last_decision and capture >= self.last_seen, "non-monotone rollout clocks")
        stats = self.stats.copy()
        origin = now if self.origin is None else self.origin
        if capture > self.last_seen:
            energy, features = detect(frame)
            if energy > self.threshold:
                position, eta = apply_fit(self.map, features)
                event = capture - origin + eta
                slot = int(np.abs(self.centers - event).argmin())
                stats[slot] += [1., position, event]
        return motor_features(stats, now - origin, self.dt), (origin, now, capture, stats)

    def commit(self, next_state):
        self.origin, self.last_decision, self.last_seen, self.stats = next_state


def fit(spec, train, val, args):
    require(all(ep.targets is not None for ep in train), "intercept needs offline targets")
    slots = np.unique(train[0].targets[:, 0])
    require(2 <= len(slots) and np.array_equal(slots, np.arange(len(slots))),
            "include empty views (0) and consecutive target slots starting at 1")
    appearances, descriptors, labels, centers, dt = [], [], [], [], []
    for ep in train:
        k = ep.targets[:, 0]
        require(np.array_equal(np.unique(k), slots), "missing training slots")
        exposure = ep.capture_s - ep.decision_s[0]
        times = [np.median(exposure[k == s] + ep.targets[k == s, 2]) for s in slots[1:]]
        require((np.diff(times) > 0).all(), "slot order changes across training episodes")
        centers.append(times)
        dt.append(np.median(np.diff(ep.decision_s)))
        # Only unique captures contribute to the camera regression.
        for i in np.flatnonzero(np.r_[True, np.diff(exposure) > 0]):
            energy, feature = detect(ep.rgb[i, 0])
            appearances.append((energy, k[i] > 0))
            if k[i] > 0:
                descriptors.append(feature)
                labels.append(ep.targets[i, 1:])
    energy, visible = map(np.asarray, zip(*appearances))
    threshold = visibility_cut(energy, visible)
    camera = regress(descriptors, labels, args.ridge)
    data = dict(recipe="intercept", spec=spec, camera=tensor_list(camera), threshold=threshold,
                centers=torch.as_tensor(np.median(centers, 0)), dt=float(np.median(dt)))
    # Roll out predicted events in time order. The motor never receives target labels.
    x, y = [], []
    for ep in train:
        eye = Evidence(data)
        for i in range(len(ep)):
            features, pending = eye.propose(ep.rgb[i, 0], ep.decision_s[i], ep.capture_s[i])
            eye.commit(pending)
            x.append(features)
            y.append(ep.action[i])
    data["motor"] = tensor_list(regress(x, y, args.ridge))
    metrics = {"training_visible_frames": int(visible.sum()), "slots": len(slots) - 1,
               "nominal_step_s": data["dt"]}
    errors = []
    for ep in val:
        if ep.targets is None:
            continue
        for i in np.flatnonzero(ep.targets[:, 0] > 0):
            mass, feature = detect(ep.rgb[i, 0])
            if mass > threshold:
                errors.append(np.abs(apply_fit(camera, feature) - ep.targets[i, 1:]))
    if errors:
        metrics["detected_val_mae_position_and_eta_s"] = np.mean(errors, axis=0).tolist()
    metrics["val_detected_labeled"] = len(errors)
    metrics["val_visible_labeled"] = sum(int(np.sum(ep.targets[:, 0] > 0))
                                         for ep in val if ep.targets is not None)
    return data, metrics


class InterceptRuntime:
    def __init__(self, data):
        self.eye = Evidence(data)
        self.map = [t.numpy() for t in data["motor"]]
        self.ids = binary_ids(data["spec"])

    def propose(self, rgb, state, now, capture):
        features, pending = self.eye.propose(rgb[0], now, capture)
        cmd = apply_fit(self.map, features)
        cmd[self.ids] = cmd[self.ids] >= .5
        return cmd.astype(np.float32), pending

    def commit(self, pending, command):
        self.eye.commit(pending)
