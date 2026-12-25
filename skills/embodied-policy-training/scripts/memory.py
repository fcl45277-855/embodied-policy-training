"""Multi-camera imitation with self-fed command history and truncated backpropagation."""

from __future__ import annotations

import random

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from episodes import normalizers, require

WIDTH = 64


class ChunkPolicy(nn.Module):
    def __init__(self, spec, horizon):
        super().__init__()
        self.horizon = horizon
        self.n_action = len(spec["action"])
        self.register_buffer("switch", torch.tensor([x in spec["binary"] for x in spec["action"]]))
        # The same image encoder sees each view. Concatenation preserves camera identity.
        self.eye = nn.Sequential(nn.Conv2d(3, 8, 3, 2, 1), nn.SiLU(),
                                 nn.Conv2d(8, 12, 3, 2, 1), nn.SiLU(),
                                 nn.AdaptiveAvgPool2d((2, 2)), nn.Flatten())
        visual = len(spec["cameras"]) * (12 * 4 + 3)
        self.cell = nn.GRUCell(visual + len(spec["state"]) + self.n_action, WIDTH)
        self.decoder = nn.Sequential(nn.Linear(WIDTH, WIDTH), nn.SiLU(),
                                     nn.Linear(WIDTH, horizon * self.n_action))

    def encode(self, rgb):
        # B,T,V,H,W,C. The direct channel means retain short-lived color cues.
        b, t = rgb.shape[:2]
        x = rgb.flatten(0, 2).permute(0, 3, 1, 2).float() / 255.
        return torch.cat((self.eye(x), x.mean((2, 3))), dim=1).reshape(b, t, -1)

    def step(self, vision, q, h, prev):
        h = self.cell(torch.cat((vision, q, prev), dim=-1), h)
        return self.decoder(h).reshape(-1, self.horizon, self.n_action), h

    def execute(self, first):
        return torch.where(self.switch, (first >= 0).to(first.dtype), first)


def initial(model, batch, device):
    return torch.zeros(batch, WIDTH, device=device), torch.zeros(batch, model.n_action, device=device)


def pack(episodes, norm, device):
    lengths = torch.tensor([len(e) for e in episodes], device=device)
    pad = nn.utils.rnn.pad_sequence

    def sequence(key):
        return pad([torch.from_numpy(getattr(e, key)) for e in episodes], batch_first=True).to(device)

    q, u = sequence("state"), sequence("action")
    q = (q - norm["state"][0]) / norm["state"][1]
    u = (u - norm["action"][0]) / norm["action"][1]
    return sequence("rgb"), q, u, lengths


def targets(u, lengths, start, end, horizon, switch, boost):
    """Supervise u[t:t+K] at t. Never label padding or wrap to the next episode."""
    t = torch.arange(start, end, device=u.device)[:, None] + torch.arange(horizon, device=u.device)
    valid = t[None] < lengths[:, None, None]
    t = t.clamp(max=u.size(1) - 1)
    event = (u[:, 1:, switch] != u[:, :-1, switch]).any(-1)
    # Mask end padding *before* dilation to avoid inventing a final switch.
    event &= torch.arange(1, u.size(1), device=u.device)[None] < lengths[:, None]
    event = F.pad(event.float(), (1, 0))
    near = F.max_pool1d(event.unsqueeze(1), 5, 1, 2).squeeze(1)
    return u[:, t], valid.float() * (1. + (boost - 1.) * near[:, t])


def run_batch(batch, base, norm, device, window, boost, optimizer=None):
    rgb, q, u, lengths = pack(batch, norm, device)
    h, prev = initial(base, len(batch), device)
    weighted, count = 0., 0.
    switch = base.switch
    for start in range(0, u.size(1), window):
        end = min(start + window, u.size(1))
        with torch.set_grad_enabled(optimizer is not None):
            eye = base.encode(rgb[:, start:end])
            outs = []
            for t in range(start, end):
                chunk, h = base.step(eye[:, t - start], q[:, t], h, prev)
                outs.append(chunk)
                prev = base.execute(chunk[:, 0]).detach()
            prediction = torch.stack(outs, dim=1)
            y, weights = targets(u, lengths, start, end, prediction.size(2), switch, boost)
            loss = F.smooth_l1_loss(prediction[..., ~switch], y[..., ~switch],
                                    reduction="none", beta=.25).mean(-1)
            if base.switch.any():
                loss = loss + F.binary_cross_entropy_with_logits(
                    prediction[..., switch], y[..., switch], reduction="none").mean(-1)
            numerator = (loss * weights).sum()
            denominator = weights.sum()
            value = numerator / denominator.clamp_min(1)
            require(torch.isfinite(value).item(), "non-finite objective")
            if optimizer is not None:
                optimizer.zero_grad(set_to_none=True)
                value.backward()
                nn.utils.clip_grad_norm_(base.parameters(),
                                         1., error_if_nonfinite=True)
                optimizer.step()
            h = h.detach()
            weighted += float(numerator.detach())
            count += float(denominator)
    return weighted, count


def tensor_norm(stats, device):
    return {k: tuple(torch.as_tensor(a, dtype=torch.float32, device=device) for a in v)
            for k, v in stats.items()}


def restore(data, device="cpu"):
    base = ChunkPolicy(data["spec"], data["horizon"])
    base.load_state_dict(data["base"])
    return base.to(device).eval(), tensor_norm(data["normalizers"], device)


def state_copy(module):
    return {k: v.detach().cpu().clone() for k, v in module.state_dict().items()}


def fit(spec, train, val, args, parent=None):
    device = args.device
    rng = random.Random(args.seed)
    torch.manual_seed(args.seed)
    if parent is None:
        base = ChunkPolicy(spec, args.horizon).to(device)
        norm = tensor_norm(normalizers(train, spec), device)
    else:
        # Changing normalization here silently changes the parent policy.
        base, norm = restore(parent, device)
        if args.freeze_encoder:
            base.eye.requires_grad_(False)
    opt = torch.optim.AdamW([p for p in base.parameters() if p.requires_grad], lr=args.lr)
    history, best = [], None

    def epoch(items, training):
        base.train(training)
        batches = list(items)
        if training:
            rng.shuffle(batches)
        total, n = 0., 0.
        for i in range(0, len(batches), args.batch):
            num, den = run_batch(batches[i:i + args.batch], base, norm, device,
                                 args.window, args.event_weight, opt if training else None)
            total, n = total + num, n + den
        return total / n

    if parent is not None:
        best = dict(epoch=0, train=None, val=epoch(val, False))
        history.append(best)
        weights = state_copy(base)
    for step in range(1, args.epochs + 1):
        entry = dict(epoch=step, train=epoch(train, True), val=epoch(val, False))
        history.append(entry)
        if best is None or entry["val"] < best["val"]:
            best, weights = entry, state_copy(base)
        if step == 1 or step % 10 == 0 or step == args.epochs:
            print(f"epoch {step}  train {entry['train']:.5f}  val {entry['val']:.5f}", flush=True)
    base.load_state_dict(weights)
    model = dict(recipe=args.recipe, spec=spec, horizon=base.horizon, base=state_copy(base),
                 normalizers={k: [v.cpu() for v in pair] for k, pair in norm.items()})
    return model, {"history": history, "selected_epoch": best["epoch"]}


class MemoryRuntime:
    def __init__(self, data):
        self.base, self.norm = restore(data)
        self.h, self.prev = initial(self.base, 1, "cpu")

    @torch.inference_mode()
    def propose(self, rgb, state):
        visual = self.base.encode(torch.as_tensor(rgb)[None, None])[:, 0]
        q = (torch.as_tensor(state)[None] - self.norm["state"][0]) / self.norm["state"][1]
        chunk, h = self.base.step(visual, q, self.h, self.prev)
        first = chunk[:, 0]
        first = self.base.execute(first)
        command = first[0] * self.norm["action"][1] + self.norm["action"][0]
        return command.numpy(), h

    def commit(self, pending, command):
        self.h = pending
        self.prev = ((torch.as_tensor(command)[None] - self.norm["action"][0])
                     / self.norm["action"][1])
