# Embodied Policy Training

[中文使用指南](README.md) · [Skill](skills/embodied-policy-training/SKILL.md) · [Upload ZIP](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/embodied-policy-training.zip) · [Plain instructions](portable/INSTRUCTIONS.en.md) · [Case studies](docs/case-studies/README.md)

Start with a goal, even if you have no demonstrations yet. The skill helps you decide what to try first and which observations to record. If you already have a project, it can audit demonstrations, train a baseline, fine-tune a policy or compare two versions in the same scenes.

[Download the standalone workbench](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/openlet-workbench.zip) to inspect results without an agent. Extract the ZIP and run `python openlet.py web --open` with Python 3.10+, or double-click `start.cmd` on Windows. No third-party packages are required.

## Start with a new task

> Use embodied-policy-training. My inspection cart needs to choose the right aisle in an unfamiliar warehouse. Cargo often blocks the sign. I have no data yet. What should I try on day one?

In a simulator, start at the same fork with the same time budget. Compare waiting for a front view with the option to look sideways. If only the second works, keep the motion and mask the side sign. If the improvement disappears, collect examples of when another view helps. If the cart cannot look sideways, check the approach to the fork. Recording only the final turn could lose the last clear view.

See the [first experiment guide](skills/embodied-policy-training/references/new-task.md) for other scenarios, or run this synthetic experiment from the repository root with Python 3.10+ and no third-party packages.

```bash
python skills/embodied-policy-training/scripts/active_view.py --out runs/view
```

With a blocked front view, a policy fitted to four demonstrations makes 4/8 correct turns from the front, 8/8 with optional side information and 4/8 when the same side looks reveal nothing. These trials repeat two symbols. They illustrate the value of information and say nothing about performance in an actual warehouse. Try `--cost 0.6` with a fresh output directory to make another look more expensive. The report is in `runs/view/summary.json`.

## Choose how to import it

If you already use Node.js and `npx`, open your training project and run the [Skills CLI](https://github.com/vercel-labs/skills). Choose your client and installation scope when prompted. You only need one installation method.

```bash
npx skills add fcl45277-855/embodied-policy-training --skill embodied-policy-training --no-telemetry
```

| Client | Project location or import method | Check that it worked |
|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/` | Start a new session and type `$embodied-policy-training`. |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | Start your request with `/embodied-policy-training`. |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `.agents/skills/` | Run `/skills reload` and then `/skills list` in a trusted project. |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | Check Customizations in the IDE or type `/embodied-policy-training` in the app. |
| [Claude on the web](https://support.claude.com/en/articles/12512180-use-skills-in-claude) | Upload the [single-skill ZIP](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/embodied-policy-training.zip) under Customize → Skills if available. | Enable the skill and ask for it in a new chat. |
| [Gemini Gems](https://support.google.com/gemini/answer/15146780?hl=en) and other text-based clients | Paste the [standalone instructions](portable/INSTRUCTIONS.en.md) into a Gem, a project instruction field or a new chat. | Give it your variables and ask which values are missing. |

If Gemini CLI skips the project, check the [folder trust settings](https://geminicli.com/docs/cli/trusted-folders/). Only enable project skills for folders you have reviewed and trust.

A chat client can review excerpts and suggest commands. To run training, the agent needs access to your files, a Python environment and the compute you authorize. A path on your laptop is usually inaccessible from a web chat. Start with a small redacted sample.

### Install into an existing project

With Git and Python 3.10+ installed, replace `../my-robot` with your existing project directory. Leave the quotes around paths with spaces.

```bash
git clone https://github.com/fcl45277-855/embodied-policy-training.git
cd embodied-policy-training
python install.py --agent all --project "../my-robot"
```

This installs two copies. Codex, Gemini CLI and Antigravity share one, and Claude Code reads the other. For one client, replace `all` with `codex`, `claude`, `gemini` or `antigravity`. Append `--dry-run` to preview the destination. The installer skips identical copies and stops if it finds a different version. Move the old copy outside the skills directory before upgrading.

- For a personal installation, run `python install.py --agent codex --user` with the desired client name.
- For another [Agent Skills](https://agentskills.io/specification) client, run `python install.py --skills-dir "/path/to/skills"`. You can also copy the `skills/embodied-policy-training` directory yourself. Open it and check that `SKILL.md` is directly inside.
- To package your local version, run `python install.py --zip out/embodied-policy-training.zip`. Use a new output filename. Upload the skill ZIP. GitHub’s source archive includes the whole repository.

## What to tell the agent

**Before training, supply the training variables and their allowed values, or point to the configuration that defines them.** Say that the target can appear on either side in bright or dim light, for instance. That gives you four conditions to check. In one of our examples the policy passed 18 of 24 trials overall, but only 2 of 5 with the target on the right in dim light.

Copy this request and fill in the brackets. A configuration path and field name can replace a long list of variables.

```text
Use embodied-policy-training.
The goal is [what the robot should do]. A trial succeeds when [criterion].
My project and demonstrations are in [paths]. Start from [checkpoint or scratch].
Training variables are [name, values or range, unit, reference frame, when it changes].
These conditions can occur together [combinations]. Exclude [impossible combinations].
Keep [conditions] fixed. Use [training config] and only tune [parameters and ranges].
The compute budget is [device and time]. Run only in [allowed environment].
Check coverage first, then [audit, train, fine-tune or compare]. Save results to [new directory].
```

For example, a position offset of ±5 cm spans 10 cm. Specify the origin and positive direction. State whether lighting can change during an episode or only at reset. If everything is fixed, give the fixed values. If you don't know, say which details still need checking. The agent can examine your files first and should ask for missing ranges before training.

Scene variables describe what the robot may encounter. Hyperparameters such as learning rate and batch size control how the model learns. You can ask for hyperparameter suggestions. A few recordings cannot establish the full range of real conditions.

> Use embodied-policy-training to inspect ./data. The scene variables are in the randomization section of ./configs/env.yaml. Lighting and position can change together. Keep the camera fixed. Count independent scenes for each combination before training. Use the existing settings and a single GPU for up to two hours. Compare the original and updated policies on matched scenes and list new failures.

## Try the CPU example

The Python scripts work without an agent. In the cloned repository, activate a Python 3.10+ virtual environment and run the following.

```bash
python -m pip install -r requirements.txt
python skills/embodied-policy-training/scripts/demo.py --recipe memory --out runs/first
```

The simulated cart sees a direction cue for four frames. By the time it can move, the cue has disappeared. A push later knocks the cart off course. The policy must remember the direction, recover and finish near the target.

The script creates 48 training demonstrations and 8 validation episodes, reloads the selected model and runs it on 24 new scenes. Each action affects the next observation. This is the closed-loop test. Omit `--recipe memory` to run all three examples. Choose a new output directory for every run.

Start with `runs/first/synthetic-only.json`. The ratio of `action_full` to `valid` gives the success rate for this example. The mean score is a separate quantity. Under `runs/first/memory/` you will find the following files.

| Location | What to look for |
|---|---|
| `closed-loop.jsonl` | Each scene's ID, conditions and score components |
| `data/` | A sample dataset, channel names and split assignments |
| `fit/run.json` | Training parameters, versions and recording fingerprints |
| `fit/metrics.json` | Selected epoch, replay errors and a check with mismatched images |
| `fit/policy.pt` | The checkpoint. Keep both JSON files beside it for fine-tuning. |

## Fine-tune and compare

Add a second recovery demonstration for each training scene. Keep the visual encoder fixed, update the memory and action layers for five epochs, then replay the same 24 scenarios under the new policy.

```bash
python skills/embodied-policy-training/scripts/toy.py make runs/updated --kind cue --recovery
python skills/embodied-policy-training/scripts/train.py --data runs/updated --audit
python skills/embodied-policy-training/scripts/train.py --data runs/updated --init-from runs/first/memory/fit/policy.pt --freeze-encoder --epochs 5 --out runs/adapt
python skills/embodied-policy-training/scripts/toy.py run runs/adapt/policy.pt runs/after.jsonl --count 24
python skills/embodied-policy-training/scripts/compare.py runs/first/memory/closed-loop.jsonl runs/after.jsonl
python skills/embodied-policy-training/scripts/compare.py runs/first/memory/closed-loop.jsonl runs/after.jsonl --by light side
```

In one CPU run, validation loss fell from 0.2980 to 0.2956. Both policies passed the same 18 trials. The last command groups results by light and direction.

| Conditions | Original | Updated |
|---|---:|---:|
| Bright, left | 6/6 | 6/6 |
| Bright, right | 3/5 | 3/5 |
| Dim, left | 7/8 | 7/8 |
| Dim, right | 2/5 | 2/5 |

Five of the six failures occurred on the right. To investigate, hold the starting position and disturbance fixed and change one factor at a time. With five to eight trials in each group, this run cannot establish whether lighting caused the failures. Results can vary across systems. A [separate experiment](docs/experiment.md) found three new successes and four regressions.

## Submit a simulation package or inspect the results

The [OpenLET workbench](apps/openlet/README.md) opens a local web interface. Select a low score on the chart, inspect its individual components and events, or group repeated runs by seed. A round number is never treated as a seed. If the report omits seeds, import the corresponding log or a CSV with `round,seed` columns. Conflicting IDs stay out of seed aggregates. You can export all filtered rows as CSV.

Select several round reports together to export a summary CSV with one row per report. The workbench keeps reports from different submissions separate, even when every score matches. For a single submission, you can also attach logs, events or a seed map. Import long seeds as text in your spreadsheet to keep all digits.

![Local workbench with the bundled synthetic example](docs/workbench.png)

```bash
python openlet.py web --open
python openlet.py analyze --report rounds.json --log run.log --save result.json --markdown summary.md --csv per-round.csv
python openlet.py web --review result.json --open
```

The server listens on loopback only. To query an existing evaluation, set one session variable in the server environment and start it with `--online`. The browser interface only reads official data. To submit a package, use an authorized agent or the command line.

The optional [competition adapter](skills/embodied-policy-training/scripts/openlet/README.md) can check an artifact, register it once with your approval, follow its evaluation ID and analyze scores and stage timing. An ID or a downloaded report is enough for a read-only request. The adapter needs Python 3.10+ with no extra packages. Keep login details out of chat and source control.

From the repository root, list public tasks or analyze a local round report with a log. The second command needs your own files.

```bash
python skills/embodied-policy-training/scripts/openlet/cli.py tasks
python skills/embodied-policy-training/scripts/openlet/cli.py analyze --report rounds.json --log run.log --save analysis.json
```

In the installed skill, start at `scripts/openlet/cli.py`. The adapter separates official results, partial reports and timestamped observations. A stage without timestamps has no timing median. See the [workflow and command reference](skills/embodied-policy-training/scripts/openlet/README.md) for local session setup, dry runs, receipt recovery, polling and event pairs.

## Use your own recordings

For existing architectures, keep the project's native trainer and processor. The bundled examples cover [recurrent action chunks](skills/embodied-policy-training/scripts/memory.py), [visual event prediction](skills/embodied-policy-training/scripts/intercept.py) and [timing correction](skills/embodied-policy-training/scripts/timing.py). Only matching `memory` checkpoints work with `--init-from`.

Prepare `spec.json` for channel definitions, `episodes.jsonl` for recording groups and splits, and one numerical NPZ per episode following the [schema](skills/embodied-policy-training/references/data.md). Inspect the first episode for timestamp and unit errors.

```bash
python skills/embodied-policy-training/scripts/train.py --data my-data --audit
python skills/embodied-policy-training/scripts/train.py --data my-data --recipe memory --out runs/student
```

The audit checks the data format, timing and splits. For condition-level comparisons, record the actual values in each evaluation row's `factors` object, such as `{"light":"dim","side":"right"}`. Use the same keys with `--by`. Add `--full-score 1` for binary success and `--plan plan.jsonl` to count trials absent from both logs. Mark unrecorded labels as unknown. Keep them separate from allowed combinations that had no samples.

Connect [Policy](skills/embodied-policy-training/scripts/policy.py) to a simulator. Call `reset()` between episodes. Follow each `propose(...)` with `accept(actual_command)` or `discard()`. Keep privileged labels out of runtime observations. See the [diagnostic guide](skills/embodied-policy-training/references/diagnosis.md) to trace the first divergence.

Run `python -m unittest discover -s tests -v` to test the repository. The examples are for offline learning and simulation. They include no hardware controller. Only load trusted models. Original code and documentation use the [MIT license](LICENSE).
