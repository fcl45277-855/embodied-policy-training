"""Fictitious score reports and measured stage events. No private competition data."""

from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/embodied-policy-training/scripts/openlet"
sys.path.insert(0, str(SCRIPTS))

from events import event_summary, parse_events, parse_log
from metrics import score_summary
from tracking import analyze, lifecycle


def sample():
    return {
        "summary": {"run_rounds": 3, "valid_rounds": 2, "average": 75},
        "rounds": [
            {"round": 1, "valid": True, "values": {"total": 100, "components": {
                "reach": 60, "release": 30, "bonus": 10, "time_penalty": 0, "over_sec": 0}}},
            {"round": 2, "valid": False, "values": {"total": 0}},
            {"round": 3, "valid": True, "values": {"total": 50, "components": {
                "reach": 60, "release": 0, "time_penalty": -10, "over_sec": 11.6}}}
        ]
    }


LOG = """[2026-01-01T00:00:00Z] [sim] 准备评测第 1 轮，seed=32，尝试 1/2
[2026-01-01T00:00:09Z] [sim] [eval][第1轮 seed=32] 得分：触碰 +20 | 本轮累计：20
[2026-01-01T00:01:00Z] [sim] 准备评测第 1 轮，seed=32，尝试 2/2
[2026-01-01T00:01:01Z] [infer] episode 0, step 1, action infer time: 0.012s
[2026-01-01T00:01:03Z] [sim] [eval][第1轮 seed=32] 得分：触碰 +20 | 本轮累计：20
[2026-01-01T00:01:05Z] [sim] [eval][第1轮 seed=32] 得分：放开 +30 | 本轮累计：50
[2026-01-01T00:01:10Z] [sim] [eval][第1轮 seed=32] 得分：触碰 +20 | 本轮累计：70
[2026-01-01T00:01:14Z] [sim] [eval][第1轮 seed=32] 得分：放开 +20、奖励 +10 | 本轮累计：100
[2026-01-01T00:01:15Z] [sim] task1 结束：100 分，8.60 秒，成功
[2026-01-01T00:01:16Z] [sim] [eval][第1轮 seed=32] 本轮结束：100分 | 已结算平均分：100
[2026-01-01T00:02:00Z] [sim] 准备评测第 2 轮，seed=33，尝试 1/2
[2026-01-01T00:02:08Z] [sim] [eval][第2轮 seed=33] 得分：触碰 +20
[2026-01-01T00:02:20Z] [sim] [eval][第2轮 seed=33] 本轮结束：20分
[2026-01-01T00:03:00Z] [sim] 准备评测第 3 轮，seed=34，尝试 1/2
[2026-01-01T00:03:01Z] [infer] episode 2, step 1, action infer time: 18 ms
[2026-01-01T00:03:05Z] [sim] [eval][第3轮 seed=34] 得分：触碰 +60
[2026-01-01T00:03:06Z] [sim] [eval][第3轮 seed=34] 得分变化：超时扣分 -10
[2026-01-01T00:03:07Z] [sim] [eval][第3轮 seed=34] 本轮结束：50分
"""


class RoundTests(unittest.TestCase):
    def test_valid_totals_only_and_missing_bonus_not_zero(self):
        s = score_summary(sample())
        self.assertEqual(s["invalid_rounds"], [2])
        self.assertEqual(s["total"]["median"], 75)
        self.assertEqual(s["action_points"]["median"], 80)
        self.assertEqual(s["complete_action_points"]["n"], 1)
        self.assertEqual(s["components"]["bonus"]["median"], 10)
        self.assertEqual(s["components"]["bonus"]["missing"], 1)
        self.assertEqual(s["components"]["release"]["zero_rounds"], 1)
        self.assertEqual(s["components"]["time_penalty"]["median"], -5)
        self.assertNotIn("over_sec", s["point_keys"])
        only = score_summary(sample(), points=["reach", "bonus"])
        self.assertEqual(only["action_points"]["n"], 1)

    def test_partial_empty_and_corrupt(self):
        doc = sample()
        doc["rounds"] = []
        s = score_summary(doc)
        self.assertTrue(s["partial"])
        self.assertIsNone(s["total"]["median"])
        for value in (float("nan"), True, None, "50"):
            bad = sample()
            bad["rounds"][0]["values"]["total"] = value
            with self.assertRaises(ValueError):
                score_summary(bad)
        bad = sample()
        bad["rounds"].append(bad["rounds"][0])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            score_summary(bad)

    def test_retries_multiple_gains_medians_and_time_sources(self):
        result = analyze(sample(), LOG, intervals=[("触碰", "放开")])
        log = result["log"]
        self.assertEqual((log["sample_rounds"], log["attempts_seen"], log["extra_attempts"]), (2, 4, 1))
        hit = log["stages"]["触碰"]
        self.assertEqual(hit["events"], 3)
        self.assertEqual(hit["count_per_round"]["median"], 1.5)
        self.assertEqual(hit["at_s"]["median"], 5)
        self.assertEqual(hit["occurrences"][0]["at_s"]["median"], 4)
        self.assertEqual(hit["occurrences"][1]["at_s"]["median"], 10)
        self.assertEqual(log["stages"]["奖励"]["events"], 1)
        self.assertEqual(log["intervals"][0]["duration_s"]["median"], 3)
        self.assertEqual(log["intervals"][0]["duration_s"]["n"], 2)
        self.assertEqual(log["prepare_to_settle_wall_s"]["median"], 11.5)
        self.assertEqual(log["sim_duration_s"]["median"], 8.6)
        self.assertEqual(log["inference_ms"]["median"], 15)

    def test_missing_clock_does_not_become_zero(self):
        log = analyze(text="[eval][第1轮 seed=4] 得分：抓取 +5\n[eval][第1轮 seed=4] 本轮结束：5分")
        self.assertIsNone(log["log"]["stages"]["抓取"]["at_s"]["median"])
        self.assertIsNone(log["log"]["sim_duration_s"]["median"])

    def test_score_mismatch_unknown_round_and_truncated(self):
        result = analyze(sample(), LOG.replace("结束：50分", "结束：49分"),
                         truncated=True, intervals=[("触碰", "放开")])
        log = result["log"]
        self.assertEqual(log["score_mismatch_rounds"], [3])
        self.assertEqual(log["unmatched_valid_rounds"], [3])
        self.assertEqual(log["adjacent_positive_stages"], [])
        self.assertIsNone(log["intervals"][0]["duration_s"]["median"])

    def test_earlier_runs_discarded_and_unfinished_round_excluded(self):
        log = analyze(sample(), LOG + LOG + "准备评测第 4 轮，seed=35，尝试 1/2\nEvaluationDeferred\n")["log"]
        self.assertEqual(log["runs_seen"], 2)
        self.assertEqual(log["sample_rounds"], 2)
        self.assertEqual(log["notices"]["EvaluationDeferred"], 1)
        self.assertEqual(log["stages"]["触碰"]["events"], 3)

    def test_custom_jsonl_timings_no_cross_round_pairing(self):
        data = [dict(round=i, at_s=t, stage=s) for i, s, t in [
            (1, "A", 1), (2, "B", 8), (3, "A", 0), (3, "B", 3),
            (4, "A", 2), (4, "B", 3)]]
        r = event_summary(parse_events(data), intervals=[("A", "B")], structured=True)
        duration = r["intervals"][0]["duration_s"]
        self.assertEqual((duration["n"], duration["median"]), (2, 2))
        self.assertEqual(r["clock"], "provided_elapsed_s")
        with self.assertRaises(ValueError):
            parse_events(data + [dict(round=4, at_s=1, stage="B")])
        with self.assertRaises(ValueError):
            parse_events(data + [dict(round=4, at_s=4, stage="B", valid=False)])

    def test_history_does_not_merge_server_and_poll_clocks(self):
        def t(i):
            return f"2026-01-01T00:00:{i:02d}+00:00"

        def record(delay):
            return dict(platform=dict(status="scored", submittedAt=t(0), scoredAt=t(30+delay)),
                        timeline=[dict(first_seen=t(3), status="queued_auto"),
                                  dict(first_seen=t(delay+3), status="evaluating")])
        h = lifecycle([record(4), record(8)])
        self.assertEqual(h["server_intervals_s"]["submittedAt -> scoredAt"]["median"], 36)
        self.assertEqual(h["observed_transition_s"]["queued_auto"]["median"], 6)
        self.assertNotIn("evaluating", h["observed_transition_s"])


if __name__ == "__main__":
    unittest.main()
