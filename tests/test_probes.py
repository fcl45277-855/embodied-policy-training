"""Exercise first-experiment plans, missing runs and the synthetic observation control."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "embodied-policy-training"
SKILL = ROOT / "skills" / NAME
sys.path.insert(0, str(SKILL / "scripts"))

from active_view import ViewPolicy, demonstrations, run
from probes import analyze, plan, save_plan, unique_fields


class ProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / "test.jsonl"
        doc = (SKILL / "references/new-task.md").read_text(encoding="utf-8")
        self.spec = json.loads(re.search(r"```json\n(.*?)\n```", doc, re.S).group(1))

    def score(self, raw, full_score=1):
        self.log.write_text("".join(json.dumps(r) + "\n" for r in raw), encoding="utf-8")
        return analyze(self.spec, self.log, full_score)

    def test_guide_example_and_balanced_order(self):
        trials = plan(self.spec)
        self.assertEqual(len(trials), 8)
        self.spec["blocks"] += ["现场三", "现场四"]
        cells = [r["cell"] for r in plan(self.spec).values()]
        for i in range(4):
            self.assertEqual(set(cells[i::4]), {"00", "01", "10", "11"})
        self.assertEqual(trials["layout-b::10"]["factors"], {"sign": "hidden", "view": "front"})

    def test_one_factor_matched_difference_in_action_points(self):
        self.spec["factors"] = {"offset": [-1, 0.2]}
        trials = list(plan(self.spec).values())
        self.assertEqual([r["cell"] for r in trials], ["0", "1", "1", "0"])
        report = self.score([dict(t, valid=True, action=v, total=0)
                             for t, v in zip(trials, [20, 40, 30, 70])], full_score=100)
        self.assertEqual(report["action_deltas"], {"1-0": -10})
        self.assertEqual(report["paired_actions"], {"layout-a": {"0": 20, "1": 40},
                                                    "layout-b": {"0": 70, "1": 30}})
        self.assertIsNone(report["interaction"])
        self.assertEqual(report["complete_blocks"], 2)

    def test_incomplete_blocks_do_not_bias_contrasts(self):
        self.spec["blocks"].append("layout-c")
        trials = plan(self.spec)
        trials.pop("layout-a::01")
        trials.pop("layout-b::00")
        rows = [dict(t, valid=True, action=int(t["block"] == "layout-c" and t["cell"] == "11"), total=0)
                for t in trials.values()]
        rows.append(dict(plan(self.spec)["layout-b::00"], valid=False))
        report = self.score(rows)
        self.assertEqual(report["complete_blocks"], 1)
        self.assertEqual(report["missing"], ["layout-a::01"])
        self.assertEqual(report["invalid"], ["layout-b::00"])
        self.assertEqual(report["cells"]["01"]["valid"], 2)
        self.assertEqual(report["cells"]["11"]["valid"], 3)
        self.assertEqual(report["cells"]["11"]["paired_action_mean"], 1)
        self.assertEqual(list(report["paired_actions"]), ["layout-c"])
        self.assertEqual(report["interaction"], 1)
        self.assertEqual(report["action_deltas"]["01-00"], 0)
        self.assertEqual(report["excluded_blocks"], ["layout-a", "layout-b"])

    def test_no_complete_blocks_never_reported_as_zero(self):
        empty = self.score([])
        self.assertEqual(len(empty["missing"]), 8)
        self.assertEqual(empty["complete_blocks"], 0)
        self.assertIsNone(empty["interaction"])
        self.assertEqual(empty["action_deltas"], {})
        self.assertIsNone(empty["cells"]["10"]["paired_action_mean"])

    def test_no_silent_expansion_or_ambiguous_levels(self):
        for edit in ({"exclude": [["hidden", "front"]]}, {"blocks": []}, {"blocks": ["x", "x"]},
                     {"condition": " "}, {"factors": {"side": ["a", "a"]}},
                     {"factors": {"z": [True, 2]}}, {"factors": {"x": [None, "y"]}},
                     {"factors": {"x": [0, float("inf")]}}, {"factors": {"x": [1, 2, 3]}},
                     {"factors": {x: [1, 2] for x in "abc"}}, {"fixed": {"sign": "same"}}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                plan(dict(self.spec, **edit))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"light":0,"light":1}', object_pairs_hook=unique_fields)

    def test_mismatches_even_on_invalid_trials(self):
        row = dict(plan(self.spec)["layout-a::00"], valid=False)
        for edit in ({"case": "extra"}, {"condition": "other"}, {"block": "other"},
                     {"cell": "10"}, {"fixed": {}}, {"factors": {}},
                     {"valid": True, "action": 1.1, "total": 1}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.score([dict(row, **edit)])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.score([row, row])

    def test_duplicate_fields_are_rejected_in_results_even_with_bom(self):
        row = dict(plan(self.spec)["layout-a::00"], valid=False)
        self.log.write_text(json.dumps(row), encoding="utf-8-sig")
        self.assertEqual(analyze(self.spec, self.log)["invalid"], ["layout-a::00"])
        self.log.write_text(json.dumps(row)[:-1] + ', "valid": true}', encoding="utf-8-sig")
        with self.assertRaisesRegex(ValueError, "duplicate field: valid"):
            analyze(self.spec, self.log)

    def test_no_overwrite(self):
        self.log.write_text("local file", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            save_plan(self.log, plan(self.spec))
        self.assertEqual(self.log.read_text(encoding="utf-8"), "local file")

    def test_uploaded_skill_runs_both_commands_without_dependencies(self):
        with zipfile.ZipFile(ROOT / "downloads" / (NAME + ".zip")) as z:
            z.extractall(self.root)
        scripts = self.root / NAME / "scripts"

        def invoke(script, *args):
            return subprocess.run([sys.executable, "-BS", scripts / script, *args],
                                  cwd=self.root, timeout=30, text=True,
                                  capture_output=True, check=True).stdout

        invoke("active_view.py", "--out", "demo")
        folder = self.root / "demo/informative"
        design = folder / "design.json"
        invoke("probes.py", design, "--out", "copied.jsonl")
        self.assertEqual((self.root / "copied.jsonl").read_bytes(), (folder / "plan.jsonl").read_bytes())
        summary = json.loads(invoke("probes.py", design, "--results",
                                    folder / "results.jsonl", "--full-score", "1"))
        self.assertEqual(summary["complete_blocks"], 8)
        self.assertEqual(summary["interaction"], 0.5)


class ViewTests(unittest.TestCase):
    def test_learned_choice_no_hidden_read_without_looking(self):
        policy = ViewPolicy(demonstrations(), 0.1)
        self.assertEqual(policy.gain, {"occluded": 0.5, "circle": 0, "stripe": 0})
        for front, allowed in [("occluded", False), ("circle", True), ("stripe", True)]:
            _, peek = policy.decide(front, allowed, lambda: self.fail("accessed a hidden view"))
            self.assertFalse(peek)
        self.assertEqual(policy.decide("occluded", True, lambda: "stripe"), ("right", True))
        # A different demonstrator reverses the turn. No built-in sign-to-turn rule.
        reverse = [(f, s, "left" if t == "right" else "right") for f, s, t in demonstrations()]
        other = ViewPolicy(reverse, 0.1)
        self.assertEqual(other.decide("occluded", True, lambda: "stripe"), ("left", True))

    def test_masked_control_and_high_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run(Path(tmp) / "base")
            high = run(Path(tmp) / "high", 0.6)
            with self.assertRaises(FileExistsError):
                run(Path(tmp) / "base")
            with self.assertRaises(ValueError):
                run(Path(tmp) / "negative", -1)
        self.assertTrue(report["synthetic"])
        for part in (report["informative"], report["masked"]):
            self.assertEqual(part["cells"]["00"]["successes"], 8)
            self.assertEqual(part["cells"]["01"]["looks"], 0)
            self.assertEqual(part["cells"]["10"]["successes"], 4)
            self.assertEqual(part["cells"]["11"]["looks"], 8)
        self.assertEqual(report["informative"]["cells"]["11"]["successes"], 8)
        self.assertEqual(report["masked"]["cells"]["11"]["successes"], 4)
        self.assertEqual(report["masked"]["interaction"], 0)
        self.assertEqual(high["informative"]["cells"]["11"]["looks"], 0)
        self.assertEqual(high["informative"]["interaction"], 0)


if __name__ == "__main__":
    unittest.main()
