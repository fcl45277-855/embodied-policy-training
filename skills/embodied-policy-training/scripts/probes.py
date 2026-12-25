"""Plan paired trials with one or two binary factors and summarize complete blocks."""

from __future__ import annotations

import argparse
import itertools
import json
import math
from pathlib import Path
from statistics import fmean

from compare import load, unique_fields, validate, validate_range


def label(value):
    return isinstance(value, str) and bool(value) and value == value.strip()


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def scalar(value):
    return label(value) or number(value) or type(value) is bool


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":"))


def check_design(design):
    allowed = {"condition", "blocks", "factors", "fixed"}
    validate(isinstance(design, dict) and design.keys() <= allowed,
             "only condition, blocks, factors and fixed are supported. "
             "Use a full grid only when all combinations are allowed.")
    validate(label(design.get("condition")), "name the fixed configuration in condition")
    blocks = design.get("blocks")
    validate(isinstance(blocks, list) and blocks and all(map(label, blocks)),
             "blocks must be a nonempty list of scene IDs")
    validate(len(set(blocks)) == len(blocks), "duplicate block")
    factors, fixed = design.get("factors"), design.get("fixed", {})
    validate(isinstance(factors, dict) and 1 <= len(factors) <= 2,
             "provide one or two factors, each with two confirmed levels")
    validate(isinstance(fixed, dict) and all(label(k) and scalar(v) for k, v in fixed.items()),
             "fixed must contain named, finite scalar settings")
    for name, pair in factors.items():
        validate(label(name) and name not in fixed, f"missing name or fixed factor: {name}")
        validate(isinstance(pair, list) and len(pair) == 2 and all(map(scalar, pair)),
                 f"{name} needs two finite scalar levels")
        a, b = pair
        validate(a != b and (type(a) is type(b) or (number(a) and number(b))),
                 f"{name} needs distinct levels of the same type")


def plan(design):
    """Hold the starting state fixed within a block. Rotate order across blocks."""
    check_design(design)
    factors = design["factors"]
    cells = ["".join(bits) for bits in itertools.product("01", repeat=len(factors))]
    order = (0, 1) if len(cells) == 2 else (0, 1, 3, 2)
    rows = {}
    for i, block in enumerate(design["blocks"]):
        for offset in order:
            cell = cells[(i + offset) % len(cells)]
            case = f"{block}::{cell}"
            settings = {k: pair[int(bit)] for (k, pair), bit in zip(factors.items(), cell)}
            rows[case] = dict(case=case, block=block, cell=cell, condition=design["condition"],
                              fixed=dict(design.get("fixed", {})), factors=settings)
    return rows


def save_plan(path, rows):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows.values():
            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def analyze(design, results_path, full_score=1):
    """All means and contrasts use the same complete blocks, in action points."""
    validate_range(full_score)
    planned = plan(design)
    results = load(results_path, full_score=full_score)
    validate(results.keys() <= planned.keys(), "unplanned cases")
    for case, row in results.items():
        for key, value in planned[case].items():
            validate(key in row and canonical(row[key]) == canonical(value),
                     f"unmatched {key} in {case}")
    missing = [k for k in planned if k not in results]
    invalid = [k for k, row in results.items() if not row["valid"]]
    excluded = {planned[k]["block"] for k in missing + invalid}
    blocks = [b for b in design["blocks"] if b not in excluded]
    by_cell = {}
    for k, row in planned.items():
        by_cell.setdefault(row["cell"], []).append(k)
    complete_scores = {block: {} for block in blocks}
    cells = {}
    for cell, cases in sorted(by_cell.items()):
        scores = []
        for k in cases:
            block = planned[k]["block"]
            if block in complete_scores:
                complete_scores[block][cell] = results[k]["action"]
                scores.append(results[k]["action"])
        cells[cell] = dict(factors=planned[cases[0]]["factors"],
                           valid=sum(k in results and results[k]["valid"] for k in cases),
                           paired_action_mean=fmean(scores) if scores else None)
    contrasts = {}
    interaction = None
    if blocks:
        pairs = [("1", "0")] if len(cells) == 2 else [
            ("10", "00"), ("11", "01"), ("01", "00"), ("11", "10")]
        contrasts = {f"{a}-{b}": fmean(r[a] - r[b] for r in complete_scores.values())
                     for a, b in pairs}
        if len(cells) == 4:
            interaction = fmean((r["11"] - r["10"]) - (r["01"] - r["00"])
                                for r in complete_scores.values())
    return dict(condition=design["condition"], full_score=full_score,
                factor_order=list(design["factors"]), planned_cases=len(planned),
                planned_blocks=len(design["blocks"]), complete_blocks=len(blocks),
                excluded_blocks=sorted(excluded), missing=missing, invalid=invalid,
                cells=cells, paired_actions=complete_scores,
                action_deltas=contrasts, interaction=interaction)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("design", type=Path, help="UTF-8 JSON with condition, blocks, factors and optional fixed")
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="new JSONL plan path")
    action.add_argument("--results", type=Path, help="scored plan rows in JSONL")
    cli.add_argument("--full-score", type=float, default=1, help="maximum action and total score")
    args = cli.parse_args()
    try:
        design = json.loads(args.design.read_text(encoding="utf-8-sig"),
                            object_pairs_hook=unique_fields)
        if args.out:
            rows = plan(design)
            save_plan(args.out, rows)
            print(f"Planned {len(rows)} trials across {len(design['blocks'])} blocks.")
        else:
            summary = analyze(design, args.results, args.full_score)
            print(json.dumps(summary, ensure_ascii=True, indent=2, allow_nan=False))
    except (KeyError, ValueError, TypeError, OSError, OverflowError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
