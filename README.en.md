# Embodied Policy Training

[中文主页](README.md) · [Agent Skill](skills/embodied-policy-training/SKILL.md) · [Data contract](skills/embodied-policy-training/references/data.md)

A practical guide to training vision-action policies from demonstrations, with three small CPU simulators and a portable Agent Skill. The detailed case studies are in Chinese. The Python interfaces, command help and test names are in English.

| OpenLET case | Training decision | Runnable example |
|---|---|---|
| [2 · Bimanual box transport](skills/embodied-policy-training/references/task-2.md) | Learn from the student's command history. Reobserve after each action. Check the initial camera pose. | `memory` uses a shared CNN, GRU and masked action chunks. |
| [4 · Conveyor alignment](skills/embodied-policy-training/references/task-4.md) | Estimate position and arrival before the hand occludes the object. Audit command delivery and contact separately. | `intercept` uses a contrast centroid, a learned camera readout and continuous-time motor features. |
| [5 · Container nesting](skills/embodied-policy-training/references/task-5.md) | Align demonstrations by gripper events. Predict timing errors from measurements available before the event. | `timing` fits trajectories and group-held-out corrections with ridge regression. |

The team's highest public score for each of these three tasks was 100 when checked on 25 December 2026. Those numbers describe historical entries on the [OpenLET leaderboard](https://openlet.openatom.tech/events/openlet/leaderboard). The teaching environments use independent scoring and original synthetic data. This repository does not distribute competition weights, original recordings or a hardware controller.

## Run locally

Use Python 3.10 or newer in a virtual environment.

```bash
git clone https://github.com/fcl45277-855/embodied-policy-training.git
cd embodied-policy-training
python -m pip install -r requirements.txt
python skills/embodied-policy-training/scripts/demo.py --out runs/first
python -m unittest discover -s tests -v
```

Choose a fresh output path for each run. Add `--recipe memory`, `--recipe intercept` or `--recipe timing` for one example. Each task generates 48 training demonstrations and 8 validation episodes, reloads a trained model and evaluates 24 other scenarios. Inspect `synthetic-only.json` for the outcomes and `fit/metrics.json` for logged-state replay. The [paired experiment](docs/experiment.md) shows how a better offline error can coexist with more closed-loop failures.

## Use your own demonstrations

1. Map camera, state, decision and publication timestamps to a common time base. Use `scripts/align.py` for asynchronous numerical NPZ recordings. Separate layout families before slicing trajectories.
2. Validate with `python skills/embodied-policy-training/scripts/train.py --data my-data --audit`. Train with `--recipe memory --out runs/student` in place of `--audit`. Inspect the recipe-specific requirements in the [schema](skills/embodied-policy-training/references/data.md).
3. Load `policy.pt` with [Policy](skills/embodied-policy-training/scripts/policy.py). Call `reset()` between episodes. Follow every `propose(...)` with `accept(actual_command)` or `discard()`. Keep simulator labels out of policy inputs.
4. Match scenes, physics settings and control cadence before comparing results. Report both new successes and regressions. Keep uncompleted trials visible.

## Install the Skill

Copy the entire `skills/embodied-policy-training` folder into `.agents/skills/` in your project or your home directory. In an agent that supports Agent Skills, try this prompt.

> Use $embodied-policy-training to audit my robot demonstrations, train a small recurrent policy and compare it with the baseline under the same simulated layouts. Report timing loss separately from action failures.

[MIT](LICENSE). The examples are intended for simulation and offline learning. Real hardware requires a separate, validated control and safety integration.
