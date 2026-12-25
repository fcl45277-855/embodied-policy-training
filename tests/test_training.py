"""Tests use generated data and write only to temporary directories."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "embodied-policy-training" / "scripts"))

from align import asof, write_episode
from compare import compare, load
from episodes import load_episode, read_data
from memory import targets
from policy import Policy, replay
from sweep import trial
from toy import make, schema, expert_episode, environment, run
from train import main as train


class DatasetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_delayed_packets_never_reverse_time(self):
        indices = asof(np.array([.01, .02, .03]), np.array([.04, .025, .05]),
                       np.array([.03, .04, .049, .05]))
        self.assertEqual(indices.tolist(), [1, 1, 1, 2])
        with self.assertRaisesRegex(ValueError, "before first"):
            asof(np.array([.01]), np.array([.025]), np.array([.02]))

    def test_converter_keeps_only_accepted_rows_and_matches_labels(self):
        episode = expert_episode("intercept", 11)
        spec = schema("intercept")
        raw = {k: episode[k] for k in ("state", "targets", "action", "sent_s", "decision_s")}
        raw["cam0"] = episode["rgb"][:, 0]
        for j, name in enumerate(("cam0", "state")):
            raw[name + "_capture_s"] = episode["observed_s"][:, j]
            raw[name + "_ready_s"] = episode["ready_s"][:, j]
        raw["accepted"] = np.ones(len(episode["state"]), bool)
        raw["accepted"][2:8] = False
        np.savez(self.root / "raw.npz", **raw)
        (self.root / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        out = self.root / "ok.npz"
        write_episode(self.root / "raw.npz", self.root / "spec.json", out)
        ep = load_episode(out, "test", spec)
        self.assertEqual(len(ep), len(raw["action"]) - 6)
        np.testing.assert_array_equal(ep.targets, raw["targets"][raw["accepted"]])
        np.testing.assert_array_equal(ep.rgb[:, 0], raw["cam0"][raw["accepted"]])
        with self.assertRaises(ValueError):
            write_episode(self.root / "raw.npz", self.root / "spec.json", out)

    def test_causality_and_schema_errors(self):
        for key, value in [("observed_s", .047), ("ready_s", .049), ("observed_s", -.8),
                           ("sent_s", .15), ("action", np.nan), ("state", np.inf)]:
            with self.subTest(key=key, value=value):
                data = expert_episode("cue", 0)
                data[key].flat[0] = value
                path = self.root / "bad.npz"
                np.savez(path, **data)
                with self.assertRaises(ValueError):
                    load_episode(path, "one", schema("cue"))
        data = expert_episode("cue", 0)
        data["action"][1, 1] = .2
        np.savez(path, **data)
        with self.assertRaisesRegex(ValueError, "nonbinary"):
            load_episode(path, "one", schema("cue"))

    def test_split_leakage_and_sealed_files(self):
        root = self.root / "sample"
        make(root, "cue", 4, 2, recovery=True)
        index = root / "episodes.jsonl"
        lines = index.read_text(encoding="utf-8")
        (root / "hidden.npz").write_bytes(b"unreadable sealed payload")
        row = {"file": "hidden.npz", "group": "sealed", "split": "test"}
        index.write_text(lines + json.dumps(row) + "\n", encoding="utf-8")
        _, tr, va, audit = read_data(root)
        self.assertEqual((len(tr), len(va)), (8, 2))
        self.assertEqual(audit["stats"]["sealed_groups"], 1)
        row["group"] = "cue-0"
        index.write_text(lines + json.dumps(row) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "crosses splits"):
            read_data(root)

    def test_repacked_copy_is_not_an_independent_trial(self):
        root = self.root / "data"
        make(root, "cue", 3, 1)
        np.savez(root / "episode_00003.npz", **expert_episode("cue", 0))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            read_data(root)

    def test_masks_do_not_wrap_episodes(self):
        u = torch.tensor([[[0., 0.], [1., 1.], [0., 0.]], [[0., 0.], [1., 0.], [2., 0.]]])
        y, w = targets(u, torch.tensor([2, 3]), 0, 3, 3, torch.tensor([False, True]), 2.)
        self.assertEqual(y.shape, (2, 3, 3, 2))
        self.assertEqual(w[0].tolist(), [[2., 2., 0.], [2., 0., 0.], [0., 0., 0.]])
        self.assertEqual(w[1].tolist(), [[1., 1., 1.], [1., 1., 0.], [1., 0., 0.]])


class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.data = {}
        torch.set_num_threads(1)
        for recipe, kind in (("memory", "cue"), ("intercept", "intercept"), ("timing", "timing")):
            root, out = cls.root / kind, cls.root / ("fit-" + recipe)
            with redirect_stdout(StringIO()):
                make(root, kind, 48 if recipe == "memory" else 16, 4)
                train(["--data", str(root), "--out", str(out), "--recipe", recipe,
                       "--threads", "1", "--epochs", "14", "--window", "13", "--horizon", "4"])
            cls.data[recipe] = root, out, kind

    def test_reload_and_sequence_agreement(self):
        for recipe, (root, out, _) in self.data.items():
            with self.subTest(recipe=recipe):
                policy = Policy.load(out / "policy.pt")
                _, _, val, _ = read_data(root)
                expected = json.loads((out / "metrics.json").read_bytes())
                if recipe == "memory":
                    history = expected["history"]
                    self.assertLess(min(r["val"] for r in history), history[0]["val"])
                self.assertEqual(replay(policy, val), expected["logged_state_replay"])
                self.assertNotIn("targets", policy.artifact)
                self.assertNotIn("groups", policy.artifact)

    def test_commit_reset_and_discard(self):
        for recipe, (_, out, kind) in self.data.items():
            with self.subTest(recipe=recipe):
                policy = Policy.load(out / "policy.pt")
                env = environment(kind, 13579)
                rgb, state = env.observe()
                clock = {"now_s": 0., "capture_s": -.016}
                before = policy.propose(rgb, state, **clock)
                with self.assertRaises(ValueError):
                    policy.propose(rgb, state, **clock)
                policy.discard()
                self.assertEqual(policy.steps, 0)
                same = policy.propose(rgb, state, **clock)
                np.testing.assert_array_equal(before, same)
                policy.accept(env.step(same))
                self.assertEqual(policy.steps, 1)
                with self.assertRaises(ValueError):
                    policy.accept()
                for _ in range(11):
                    cmd = policy.propose(*env.observe(), now_s=env.t * .1, capture_s=env.t * .1 - .016)
                    policy.accept(env.step(cmd))
                policy.reset()
                self.assertEqual(policy.steps, 0)
                np.testing.assert_array_equal(before, policy.propose(rgb, state, **clock))

    def test_synthetic_closed_loop(self):
        for recipe, (_, out, _) in self.data.items():
            path = self.root / (recipe + ".jsonl")
            run(out / "policy.pt", path, 4, 16000)
            rows = load(path)
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(r["valid"] for r in rows.values()))
            if recipe == "intercept":
                self.assertGreaterEqual(sum(r["action"] for r in rows.values()), 320)

    def test_memory_feedback_is_actual_accepted_action(self):
        _, out, kind = self.data["memory"]
        policy = Policy.load(out / "policy.pt")
        policy.propose(*environment(kind, 6).observe())
        policy.accept(np.array([.01, 1.], dtype=np.float32))
        mean, spread = policy.backend.norm["action"]
        sent = policy.backend.prev[0] * spread + mean
        torch.testing.assert_close(sent, torch.tensor([.01, 1.]))

    def test_controlled_color_trials(self):
        policy = Policy.load(self.data["intercept"][1] / "policy.pt")
        dark = trial(policy, 18100, 1, 10, 121, 16)
        light = trial(policy, 18100, 1, 10, 121, 239)
        hidden = trial(policy, 18100, 1, 10, 121, 121)
        self.assertEqual(dark[2].shape, (56, 2))
        np.testing.assert_allclose(dark[2], light[2], atol=1e-5)
        self.assertGreater(dark[0], hidden[0])

    def test_camera_age_duplicate_and_occlusion(self):
        _, out, _ = self.data["intercept"]
        policy = Policy.load(out / "policy.pt")
        env = environment("intercept", 2)
        env.t = int(env.arrivals[0]) - 7
        x = env.observe()
        with self.assertRaises(ValueError):
            policy.propose(*x, now_s=0., capture_s=.01)
        with self.assertRaises(ValueError):
            policy.propose(*x, now_s=.21, capture_s=.1)
        policy.propose(*x, now_s=.01, capture_s=0.)
        policy.accept()
        previous = policy.backend.eye.stats.copy()
        self.assertEqual(previous[:, 0].sum(), 1)
        policy.propose(*x, now_s=.02, capture_s=0.)
        policy.accept()
        np.testing.assert_array_equal(previous, policy.backend.eye.stats)
        policy.propose(np.zeros_like(x[0]), x[1], now_s=.1, capture_s=.08)
        policy.accept()
        np.testing.assert_array_equal(previous, policy.backend.eye.stats)
        with self.assertRaises(ValueError):
            policy.propose(*x, now_s=.09, capture_s=.08)

    def test_timing_tracks_publications_not_sensor_numbers(self):
        _, out, kind = self.data["timing"]
        env = environment(kind, 42000)
        a, b = [Policy.load(out / "policy.pt") for _ in range(2)]
        for t in range(env.length):
            inputs = env.observe()
            cmd = a.propose(*inputs)
            if t in [5, 14, 26]:
                for _ in range(4):
                    b.propose(*inputs)
                    b.discard()
            np.testing.assert_array_equal(cmd, b.propose(*inputs))
            sent = env.step(cmd)
            a.accept(sent)
            b.accept(sent)
            self.assertEqual(b.backend.tick, t + 1)

    def test_validation_labels_cannot_change_camera_policy(self):
        from intercept import fit
        from argparse import Namespace
        root, out, _ = self.data["intercept"]
        spec, tr, va, _ = read_data(root)
        original = Policy.load(out / "policy.pt")
        expected = replay(original, va)
        for e in va:
            e.targets = None
        model, _ = fit(spec, tr, va, Namespace(ridge=2.))
        self.assertEqual(replay(Policy(model), va), expected)


class ComparisonTests(unittest.TestCase):
    def test_missing_invalid_and_regression(self):
        def row(score, condition="fixed"):
            return dict(action=score, total=score - 5, valid=True, condition=condition)
        a = {"x": row(50), "y": row(100), "z": row(100)}
        b = {"x": row(100), "y": row(70), "z": dict(valid=False, condition="fixed")}
        result = compare(a, b, {**a, "u": row(1)})
        self.assertEqual(result["paired_valid"], 2)
        self.assertEqual(result["gained_full"], ["x"])
        self.assertEqual(result["lost_full"], ["y"])
        self.assertEqual(result["paired_action_delta"], 10.)
        self.assertEqual(result["candidate"]["planned"], 4)
        self.assertEqual(result["candidate"]["invalid"], 1)
        self.assertEqual(result["candidate"]["missing"], 1)
        self.assertEqual(result["candidate"]["action_full"], 1)
        self.assertEqual(result["candidate"]["total_full"], 0)
        with self.assertRaisesRegex(ValueError, "unmatched"):
            compare(a, {"x": row(50, "different")})


if __name__ == "__main__":
    unittest.main()
