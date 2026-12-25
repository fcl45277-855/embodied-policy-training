"""CPU runtime for simulation. State advances only after an accepted publication."""

from __future__ import annotations

from hashlib import sha256

import numpy as np
import torch

from episodes import binary_ids, observation_shape, require, validate_spec


def load_checkpoint(file):
    artifact = torch.load(file, map_location="cpu", weights_only=True)
    require(artifact.get("format") == "embodied-policy-v1", "unknown checkpoint format")
    validate_spec(artifact["spec"])
    return artifact


class Policy:
    def __init__(self, artifact):
        require(artifact["recipe"] in ("memory", "intercept", "timing"), "unknown policy")
        self.spec = validate_spec(artifact["spec"])
        self.artifact = artifact
        self.reset()

    @classmethod
    def load(cls, path):
        return cls(load_checkpoint(path))

    def reset(self):
        if self.artifact["recipe"] == "timing":
            from timing import TimingRuntime
            self.backend = TimingRuntime(self.artifact)
        elif self.artifact["recipe"] == "intercept":
            from intercept import InterceptRuntime
            self.backend = InterceptRuntime(self.artifact)
        else:
            from memory import MemoryRuntime
            self.backend = MemoryRuntime(self.artifact)
        self.pending = None
        self.steps = 0

    def propose(self, rgb, state, *, now_s=None, capture_s=None):
        require(self.pending is None, "call accept() or discard() first")
        rgb = np.ascontiguousarray(rgb)
        state = np.ascontiguousarray(state, dtype=np.float32)
        require(rgb.dtype == np.uint8 and rgb.shape == observation_shape(self.spec), "wrong camera input")
        require(state.shape == (len(self.spec["state"]),) and np.isfinite(state).all(),
                "wrong state input")
        if self.artifact["recipe"] == "intercept":
            require(now_s is not None and capture_s is not None
                    and np.isfinite(now_s) and np.isfinite(capture_s)
                    and 0 <= now_s - capture_s <= self.spec["max_age_s"],
                    "need current and causal head camera timestamps")
            action, next_state = self.backend.propose(rgb, state, now_s, capture_s)
        else:
            action, next_state = self.backend.propose(rgb, state)
        self._check_action(action)
        self.pending = next_state, action.copy()
        return action.copy()

    def _check_action(self, action):
        require(action.shape == (len(self.spec["action"]),) and np.isfinite(action).all(),
                "invalid command")
        require(np.isin(action[binary_ids(self.spec)], [0., 1.]).all(), "invalid gripper command")

    def accept(self, sent=None):
        require(self.pending is not None, "no outstanding proposal")
        next_state, proposal = self.pending
        sent = proposal if sent is None else np.asarray(sent, dtype=np.float32)
        self._check_action(sent)
        self.backend.commit(next_state, sent.copy())
        self.steps += 1
        self.pending = None

    def discard(self):
        require(self.pending is not None, "no outstanding proposal")
        self.pending = None


def replay(policy, episodes, rotate=False):
    """Logged-state replay, including the policy's own previous commands."""
    errors, switches = [], []
    signature = sha256()
    ids = binary_ids(policy.spec)
    continuous = [i for i in range(len(policy.spec["action"])) if i not in ids]
    for i, ep in enumerate(episodes):
        policy.reset()
        donor = episodes[(i + 1) % len(episodes)] if rotate else ep
        outputs = []
        for k, q in enumerate(ep.state):
            u = policy.propose(donor.rgb[min(k, len(donor) - 1)], q,
                               now_s=ep.decision_s[k], capture_s=ep.capture_s[k])
            policy.accept()
            outputs.append(u)
        outputs = np.stack(outputs)
        signature.update(len(outputs).to_bytes(8, "little"))
        signature.update(outputs.astype("<f4").tobytes())
        errors.append(np.square(outputs[:, continuous].astype(float) - ep.action[:, continuous]))
        if ids:
            switches.append(outputs[:, ids] != ep.action[:, ids])
    rmse = np.sqrt(np.concatenate(errors).mean(0))
    scores = {policy.spec["action"][j]: float(m) for j, m in zip(continuous, rmse)}
    return {"rmse_by_channel": scores, "action_sha256": signature.hexdigest(),
            "switch_mismatch": float(np.concatenate(switches).mean()) if switches else None}
