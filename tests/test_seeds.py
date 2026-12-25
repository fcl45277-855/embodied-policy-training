"""Round identities, scoring credits and exports are distinct from actual events."""

import csv
from io import StringIO
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/embodied-policy-training/scripts/openlet"))

from breakdown import compare_seeds, csv_export, seed_map, unit_specs
from events import parse_events
from metrics import timestamp
from summary import render
from tracking import analyze


def document():
    return {"rounds": [
        {"round": 1, "valid": True, "values": {"total": 90, "components": {"reach": 20}}},
        {"round": 2, "seed": 101, "valid": True,
         "values": {"total": 100, "components": {"reach": 40}}},
        {"round": 3, "valid": False},
        {"round": 4, "valid": True, "values": {"total": 0, "components": {"reach": 0}}}
    ]}


class SeedTests(unittest.TestCase):
    def test_comparison_pairs_seeds_not_round_numbers(self):
        before = analyze(document(), mapping={1: 101, 4: 6})
        doc = document()
        doc["rounds"][0]["values"]["total"] = 50
        after = analyze(doc, mapping={1: 6, 4: 7})
        diff = compare_seeds(before, after)
        self.assertEqual(diff["paired_seeds"], 2)
        self.assertEqual(diff["improved"], [6, 101])
        self.assertEqual(diff["delta"]["median"], 27.5)
        self.assertEqual(diff["after_only"], [7])
        self.assertEqual(diff["pairs"][1]["before_n"], 2)
        before["platform"], after["platform"] = {"taskId": "A"}, {"taskId": "B"}
        with self.assertRaisesRegex(ValueError, "different tasks"):
            compare_seeds(before, after)

    def test_disjoint_seeds_never_mean_zero_change(self):
        a = analyze(document())
        next_doc = document()
        next_doc["rounds"][1]["seed"] = 999
        diff = compare_seeds(a, analyze(next_doc))
        self.assertEqual(diff["paired_seeds"], 0)
        self.assertIsNone(diff["delta"]["median"])

    def test_no_inferred_seed_and_csv_preserves_invalid_rounds(self):
        data = analyze(document())
        self.assertEqual(data["seeds"]["unknown_rounds"], [1, 4])
        self.assertEqual(data["seeds"]["distinct"], 1)
        records = list(csv.DictReader(StringIO(csv_export(data))))
        self.assertEqual([r["seed"] for r in records], ["", "101", "", ""])
        self.assertEqual([r["total"] for r in records], ["90", "100", "", "0"])
        self.assertEqual(records[2]["valid"], "False")

    def test_repeated_seed_across_rows_and_zero_observation(self):
        data = analyze(document(), mapping=seed_map("\ufeffround,seed\n1,101\n2,101\n4,0"))
        groups = data["seeds"]["groups"]
        self.assertEqual(groups[0]["seed"], 0)
        self.assertEqual(groups[0]["total"]["mean"], 0)
        self.assertEqual(groups[1]["rounds"], [1, 2])
        self.assertEqual(groups[1]["total"]["median"], 95)
        self.assertEqual(groups[1]["full"], 1)
        self.assertEqual(groups[1]["components"]["reach"]["median"], 30)
        self.assertIn("101", render(data))

    def test_conflicting_seeds_and_disagreeing_score_never_enter_groups(self):
        log = ("[eval][第1轮 seed=73] 本轮结束：90分\n"
               "[eval][第2轮 seed=9] 本轮结束：100分\n"
               "[eval][第4轮 seed=16] 本轮结束：50分\n")
        s = analyze(document(), log)
        self.assertEqual(s["seeds"]["conflicting_rounds"], [2])
        self.assertEqual(s["seeds"]["unknown_rounds"], [4])
        self.assertEqual(s["log"]["score_mismatch_rounds"], [4])
        self.assertEqual(s["seeds"]["matched_rounds"], 1)
        self.assertEqual(s["seeds"]["groups"][0]["seed"], 73)
        self.assertEqual(s["scores"]["total"]["n"], 3)
        self.assertIn("conflict", csv_export(s))

    def test_log_only_no_report(self):
        log = "[eval][第2轮 seed=8] 本轮结束：70分\n"
        a = analyze(text=log)
        self.assertEqual(a["seeds"]["source"], "log")
        self.assertEqual(a["seeds"]["groups"][0]["total"]["median"], 70)

    def test_inconsistent_or_missing_credit_is_not_rounded(self):
        d = document()
        d["rounds"][0]["values"]["components"] = {"reach": 33}
        d["rounds"][1]["values"]["components"] = {"reach": 60}
        data = analyze(d, units=unit_specs(["reach=20:2", "bonus=10:1"]))
        self.assertEqual(data["credits"]["reach"]["inconsistent_rounds"], [1, 2])
        self.assertEqual(data["credits"]["reach"]["distribution"]["n"], 1)
        self.assertEqual(data["credits"]["bonus"]["missing_rounds"], [1, 2, 4])
        self.assertIsNone(data["credits"]["bonus"]["distribution"]["median"])

    def test_count_from_known_units_and_timestamp_precision(self):
        a = analyze(document(), units=unit_specs(["reach=20:2"]))
        self.assertEqual(a["credits"]["reach"]["total"], 3)
        self.assertEqual(a["credits"]["reach"]["distribution"]["median"], 1)
        self.assertIn("credit.reach", csv_export(a))
        self.assertEqual(timestamp("2026-01-01T08:00:00.123456789+08:00"),
                         timestamp("2026-01-01T00:00:00.123456Z"))

    def test_seed_from_structured_events_and_jsonl(self):
        mapping = seed_map('{"round":2,"seed":101}')
        traces = parse_events([dict(round=1, seed=88, stage="turn", at_s=1.0)])
        a = analyze(document(), traces=traces, mapping=mapping)
        self.assertEqual([g["seed"] for g in a["seeds"]["groups"]], [88, 101])
        for bad in ("round,seed\n1,2\n1,4", "seed,seed\n3,5", '{"round":1,"seed":true}'):
            with self.assertRaises(ValueError):
                seed_map(bad)


if __name__ == "__main__":
    unittest.main()
