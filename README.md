# Embodied Policy Training

**具身模型训练 Skill**，用于检查示范数据、训练策略、微调已有模型、对比闭环结果和定位失败原因。把项目路径、数据目录或已有权重交给智能体，就能从当前进度开始。也可以直接运行 Python 工具。

[如何安装](#如何安装) · [怎样提问](#怎样提问) · [运行示例](#运行示例) · [接入自己的数据](#接入自己的数据) · [完整经验复盘](docs/case-studies/README.md) · [English](README.en.md)

## 如何安装

先克隆项目。在支持 Agent Skills 的环境中，将 [skills/embodied-policy-training](skills/embodied-policy-training) 整个目录复制到目标项目的 `.agents/skills/`。需要在多个项目中使用时，下面的命令可以直接安装到用户目录。已有同名目录时命令会停止，避免覆盖自行修改的内容。

```bash
git clone https://github.com/fcl45277-855/embodied-policy-training.git
cd embodied-policy-training
python -c "from pathlib import Path; import shutil; src=Path('skills/embodied-policy-training'); print(shutil.copytree(src, Path.home()/'.agents'/'skills'/src.name))"
```

新开会话，输入 `$embodied-policy-training` 并说明希望做到哪一步。只想试跑训练器可以跳过复制命令。安装 Skill 只复制文件，运行随附模型需要另外准备 Python 依赖。

## 怎样提问

最有用的四条信息是**输入位置、目标指标、可用资源、希望得到的结果**。已有工程时，Skill 会先读原项目的训练和评估配置。下面的路径可以替换为本地目录。

**先审查数据**

> 用 $embodied-policy-training 检查 ./data 和 ./configs。核对每路观测的时间、动作单位、回合边界以及训练和验证集是否重叠。先给出问题清单和一条可复现的样本，暂时不训练。

**从示范训练基线**

> 用 $embodied-policy-training 阅读当前项目，在 ./data 上训练视觉动作策略。先拟合少量示范，再按场景划分验证集。只用一张 GPU，把配置、权重、重载校验和评估结果放到 ./runs/base。

**微调并决定是否替换**

> 用 $embodied-policy-training 从 ./runs/base 开始微调。保留原版，用 ./data-v2 中的新示范做一次局部更新。先检查验证集隔离，再用同一批场景比较成功率。列出修复和新增退步，保留两个版本。

**分析失效**

> 用 $embodied-policy-training 对照 ./logs/baseline 和 ./logs/candidate。找到第一次偏离，区分观测、策略、通信与执行问题。给出最小对照实验，先不要改权重。

## 运行示例

以下命令从仓库根目录运行。在激活的 Python 3.10+ 虚拟环境中安装 NumPy 和 PyTorch。演示可在 CPU 离线运行，无需额外数据或机器人。

```bash
python -m pip install -r requirements.txt
python skills/embodied-policy-training/scripts/demo.py --recipe memory --out runs/first
```

这条命令生成 48 个训练回合和 8 个验证回合，训练模型并从磁盘重载，再让模型控制模拟环境，评估 24 个未参与训练的合成场景。省略 `--recipe memory` 可以运行全部三条示例路线。每次使用新的输出目录。

| 从哪里看结果 | 里面有什么 |
|---|---|
| `runs/first/synthetic-only.json` | 有效场景、成功次数与平均分 |
| `runs/first/memory/data/` | 可参考的示范文件、数据规格和分组清单 |
| `runs/first/memory/fit/run.json` | 训练配置、输入指纹与软件版本 |
| `runs/first/memory/fit/metrics.json` | 最佳轮次、回放误差、图像错配对照与重载校验 |
| `runs/first/memory/fit/policy.pt` | 可继续微调或加载的策略 |
| `runs/first/memory/closed-loop.jsonl` | 每个场景的动作结果 |

### 接着试一次微调

保留同一组验证场景，补充扰动后的恢复示范。冻结视觉编码器，更新循环层和动作头，再用相同的 24 个场景比较。

```bash
python skills/embodied-policy-training/scripts/toy.py make runs/updated --kind cue --recovery
python skills/embodied-policy-training/scripts/train.py --data runs/updated --init-from runs/first/memory/fit/policy.pt --freeze-encoder --epochs 5 --out runs/adapt
python skills/embodied-policy-training/scripts/toy.py run runs/adapt/policy.pt runs/after.jsonl --count 24
python skills/embodied-policy-training/scripts/compare.py runs/first/memory/closed-loop.jsonl runs/after.jsonl
```

一次 CPU 实测中，验证损失从 0.2980 降至 0.2956，两版闭环仍然都是 18/24 成功。这个结果不足以支持替换原版。另一组[逐场实验](docs/experiment.md)中，候选救回了 3 场，却新增 4 场失败。数值会随环境和版本变化，以上都只代表合成数据。

## 接入自己的数据

有现成的训练器时，先让 Skill 使用其原生数据格式、处理器和评估入口。需要小型基线时，按[数据指南](skills/embodied-policy-training/references/data.md)准备 `spec.json`、`episodes.jsonl` 以及每回合一个数值 NPZ。训练前先检查数据。

```bash
python skills/embodied-policy-training/scripts/train.py --data my-data --audit
python skills/embodied-policy-training/scripts/train.py --data my-data --recipe memory --out runs/my-policy
```

| 你需要做什么 | 从这里继续 |
|---|---|
| 确定策略、监督方式和该冻结的层 | [模型选择与微调](skills/embodied-policy-training/references/methods.md) |
| 对齐不同频率的相机、状态和控制命令 | [数据格式](skills/embodied-policy-training/references/data.md) · [转换器](skills/embodied-policy-training/scripts/align.py) |
| 使用已有仿真环境评估策略 | [推理接口](skills/embodied-policy-training/scripts/policy.py) · [回合比较](skills/embodied-policy-training/references/training-loop.md) |
| 排查离线和部署表现不一致 | [失败诊断清单](skills/embodied-policy-training/references/diagnosis.md) |
| 追溯每种做法的来源、失败实验和证据范围 | [完整项目复盘](docs/case-studies/README.md) |

随附训练器支持循环神经网络策略和两种基于事件的回归基线。`--init-from` 只接受本训练器同规格的 `memory` 权重。已有语言条件策略或其他预训练模型需要使用原项目的加载与微调接口。示例用于仿真与离线学习，不提供实体硬件控制。只加载自己训练或来源可信的模型。

## 验证与许可

```bash
python -m unittest discover -s tests -v
```

[Skill 入口](skills/embodied-policy-training/SKILL.md)和随附工具可独立复制。历史案例、专用分析工具与测试保留在本仓库。[MIT 许可](LICENSE)适用于本项目原创代码和文档。第三方软件和外部数据沿用各自许可。
