# Embodied Policy Training

[中文使用指南](README.md) · [Agent Skill](skills/embodied-policy-training/SKILL.md) · [Data contract](skills/embodied-policy-training/references/data.md) · [Case studies](docs/case-studies/README.md)

Use this skill to audit demonstrations, train a robot policy, adapt a checkpoint, compare closed-loop trials or diagnose a regression. It can work with an existing training project or run small CPU baselines. The detailed guides are written in Chinese. CLI options and test names are in English.

## Install and ask

Clone this repository and copy the entire `skills/embodied-policy-training` directory into your project's `.agents/skills/` directory or the corresponding folder in your home directory. The portable folder contains its own dependencies list, license, references and scripts. Start a new session in a compatible agent and describe the available data, goal, resource limits and intended stopping point.

> Use $embodied-policy-training to inspect ./data and ./configs. Check timestamps, action units and leakage across scene groups. Report problems before training.

> Use $embodied-policy-training to train a baseline from ./demonstrations. Keep one set of unseen scenes for final evaluation. Save the configuration, weights and validation results in ./runs/base.

> Use $embodied-policy-training to adapt my current policy with ./updated-data. Compare both versions on the same simulated scenes. List new failures as well as improvements.

## Try it locally

Use Python 3.10+ in a virtual environment. Run the following from the repository root. You can use the scripts without installing the skill.

```bash
git clone https://github.com/fcl45277-855/embodied-policy-training.git
cd embodied-policy-training
python -m pip install -r requirements.txt
python skills/embodied-policy-training/scripts/demo.py --recipe memory --out runs/first
```

Inspect `runs/first/synthetic-only.json` for 24 held-out simulated trials. Under `runs/first/memory`, see `data` for sample inputs, `fit/run.json` for provenance, `fit/metrics.json` for validation and `closed-loop.jsonl` for individual outcomes. Omit `--recipe memory` to run all three examples.

## Adapt and compare

```bash
python skills/embodied-policy-training/scripts/toy.py make runs/updated --kind cue --recovery
python skills/embodied-policy-training/scripts/train.py --data runs/updated --audit
python skills/embodied-policy-training/scripts/train.py --data runs/updated --init-from runs/first/memory/fit/policy.pt --freeze-encoder --epochs 5 --out runs/adapt
python skills/embodied-policy-training/scripts/toy.py run runs/adapt/policy.pt runs/after.jsonl --count 24
python skills/embodied-policy-training/scripts/compare.py runs/first/memory/closed-loop.jsonl runs/after.jsonl
```

Use fresh output directories. Fine-tuning keeps the parent's normalization, starts a new optimizer and compares validation losses against epoch zero. Preserve the original `run.json` and `metrics.json` with the checkpoint so the trainer can check split history. A lower replay error can coexist with new failures. Inspect the [paired experiment](docs/experiment.md) for an example.

## Use your own data

- Use your project's native trainer and processor for existing architectures, especially language-conditioned policies. The bundled trainer supports [recurrent action chunks](skills/embodied-policy-training/scripts/memory.py), [visual event prediction](skills/embodied-policy-training/scripts/intercept.py) and [timing correction](skills/embodied-policy-training/scripts/timing.py). Its `--init-from` flag accepts matching `memory` checkpoints only.
- Prepare `spec.json`, `episodes.jsonl` and numerical NPZ files following the [schema](skills/embodied-policy-training/references/data.md). Run `python skills/embodied-policy-training/scripts/train.py --data my-data --audit`. Replace `--audit` with `--recipe memory --out runs/student` to train.
- Connect [Policy](skills/embodied-policy-training/scripts/policy.py) to a simulator. Call `reset()` between episodes. Follow each `propose(...)` with `accept(actual_command)` or `discard()`. Keep privileged labels out of runtime observations.
- Compare matched conditions and preserve invalid and missing cases. Add `--full-score 1` for binary success and `--plan plan.jsonl` to count cases absent from both logs. Use the [diagnostic guide](skills/embodied-policy-training/references/diagnosis.md) to isolate the first divergence.

Run `python -m unittest discover -s tests -v` to test the repository. The examples support simulation and offline learning. They include no hardware controller. Only load trusted models. Original code and documentation use the [MIT license](LICENSE).
