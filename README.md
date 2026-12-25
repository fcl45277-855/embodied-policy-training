# Embodied Policy Training

**从 OpenLET 三项满分任务学具身策略训练**

把双臂搬箱、传送带推盒和食品盒收纳三个项目中的训练经验整理成一套 [Agent Skill](skills/embodied-policy-training/SKILL.md)。你可以先读训练复盘，也可以在 CPU 上生成示范、训练模型，再让模型控制一个小型模拟环境。

[快速运行](#快速运行) · [接入自己的数据](skills/embodied-policy-training/references/data.md) · [训练与复盘流程](skills/embodied-policy-training/references/training-loop.md) · [同场实验](docs/experiment.md) · [English](README.en.md)

## 三个任务，三个训练决定

| 任务与复盘 | 最难判断的事 | 训练方法 | OpenLET 任务最高分 |
|---|---|---|---:|
| [2 · 双臂协同搬箱](skills/embodied-policy-training/references/task-2.md) | 手又回到箱沿，究竟在接近还是重抓？ | 三路视觉、GRU 记忆、动作分块和几何修正 | [100](https://openlet.openatom.tech/api/v1/events/openlet/leaderboard?board=LEADERBOARD-JM40OZXGRW) |
| [4 · 开关件对齐](skills/embodied-policy-training/references/task-4.md) | 夹爪挡住盒子后，什么时候推、推到哪里？ | 遮挡前定位、到达时刻预测、连续动作和末端纠偏 | [100](https://openlet.openatom.tech/api/v1/events/openlet/leaderboard?board=LEADERBOARD-VEHTFQWHJW) |
| [5 · 食品盒收纳](skills/embodied-policy-training/references/task-5.md) | 看准了盒子，为什么还是抓空？ | 按抓放事件对齐轨迹，用实测关节角调整时机 | [100](https://openlet.openatom.tech/api/v1/events/openlet/leaderboard?board=LEADERBOARD-ZSISGLURHA) |

分数为 2026 年 12 月 25 日核对的参赛队伍在 [OpenLET 公开榜](https://openlet.openatom.tech/events/openlet/leaderboard) 上的分任务最高成绩。编号沿用项目总序，任务 4、5 分别对应 4Pro 的任务一、二。榜单最高成绩不能说明所有随机场景都能通过。下面的代码是独立编写的教学实现，未发布参赛权重、原始示范或比赛镜像。

## 先看三次失误

**搬箱时，模型一启动就失败。** 同一份学生权重从默认视角接管，三次都是 0 分。恢复训练时的头部视角后，四次都搬完了两箱。这个案例说明为什么相机姿态和复位方式也要跟权重一起记录。[看怎样选老师、训练记忆和核对首抓](skills/embodied-policy-training/references/task-2.md)

**推盒时，本地 99.25 分，线上只有 85.10 分。** 早期模型在 35 个失分回合中有 32 个丢了到边分。后来把关键的定位移到遮挡之前。另一次排查发现，程序发出数百步指令，夹爪却只移动了 0.78 毫米。[看颜色与位置的交叉对照、落箱实验和执行链路](skills/embodied-policy-training/references/task-4.md)

**收纳时，定位只差 0.41 毫米，整轮却只拿 45 分。** 两次下发动作的传感器编号从 52 跳到 65，模型跳过了抓取。从此把传感器时间、决策时间和实际命令序号分开记录。[看如何学抓放时间和重现漏拍](skills/embodied-policy-training/references/task-5.md)

## 快速运行

需要 Python 3.10+、NumPy 和 PyTorch。训练示例无需下载比赛数据，也不调用在线 API。下列命令适用于已经激活的 Python 虚拟环境。

```bash
git clone https://github.com/fcl45277-855/embodied-policy-training.git
cd embodied-policy-training
python -m pip install -r requirements.txt
python skills/embodied-policy-training/scripts/demo.py --out runs/first
```

使用新输出目录，保留上次实验。只跑一项可添加 `--recipe memory`、`--recipe intercept` 或 `--recipe timing`。

| 示例 | 观测与闭环干扰 | 观察什么 |
|---|---|---|
| [memory](skills/embodied-policy-training/scripts/memory.py) | 方向提示只出现四帧，小车途中被推偏 | 策略能否记住方向并回到目标 |
| [intercept](skills/embodied-policy-training/scripts/intercept.py) | 三个运动目标先后消失，采集与决策存在时差 | 遮挡后能否在正确时刻接触目标 |
| [timing](skills/embodied-policy-training/scripts/timing.py) | 初始布局和执行器滞后改变抓放时机 | 能否根据已经观测到的运动调整切换时间 |

每项生成 48 个训练回合、8 个验证回合，再在 24 个未参与训练的合成场景中运行。所有指标只属于教学环境。

想测颜色和位置的交互影响，可对刚训练的传送带策略运行[成对换色实验](skills/embodied-policy-training/references/task-4.md#运行教学版)。每个背景跑 120 对，记录动作变化和目标命中次数。

```bash
python skills/embodied-policy-training/scripts/sweep.py runs/first/intercept/fit/policy.pt runs/colors
```

```text
runs/first/
├── synthetic-only.json       三项闭环结果
└── memory/                   另两项使用同样的目录结构
    ├── data/                 合成示范和分组清单
    ├── fit/
    │   ├── run.json          数据、代码指纹与超参数
    │   ├── metrics.json      验证、重载与换图对照
    │   └── policy.pt         学到的参数
    └── closed-loop.jsonl     每个场景的动作分项与总分
```

**下一步可以复现一次失败的改进。** 同一组 48 个合成场景中，补充恢复示范后，离线误差更小，闭环却救回 3 场又丢掉 4 场。[用两个训练命令和逐场比较器复盘](docs/experiment.md)

## 作为 Agent Skill 使用

将 [skills/embodied-policy-training](skills/embodied-policy-training) 整个目录复制到目标项目的 `.agents/skills/`，或放入用户级技能目录。保留 `SKILL.md`、`agents`、`scripts` 和 `references` 的相对位置。只需运行训练代码时无需安装 Skill。

从仓库根目录安装到用户级目录，目标已存在时先检查旧版本。

```bash
python -c "from pathlib import Path; import shutil; src=Path('skills/embodied-policy-training'); print(shutil.copytree(src, Path.home()/'.agents'/'skills'/src.name))"
```

例如，向支持 Agent Skills 的智能体发送下面的任务。

> 使用 $embodied-policy-training，检查我的头部相机、双腕图像、关节和示范指令是否按决策时刻对齐。按布局划分数据，训练一个小型记忆策略。用固定的模拟场景比较首抓、完成率和时间损失，把新增退步的回合列出来。只在仿真中运行。

## 换成自己的任务

1. [数据格式与异步对齐](skills/embodied-policy-training/references/data.md)　从一条原始回合核对时间、通道、单位和标签。
2. [训练与复盘流程](skills/embodied-policy-training/references/training-loop.md)　选择策略、建立固定对照、分析首次偏离并决定是否回训。
3. [运行接口](skills/embodied-policy-training/scripts/policy.py)　把动作提议和实际发送拆开，按回合重置记忆。
4. [逐场比较器](skills/embodied-policy-training/scripts/compare.py)　交叉统计光照、颜色和位置，列出缺失、无效、修复与退步。

三个原任务采用固定任务下的视觉动作策略，没有独立的语言编码器。公开实现面向仿真教学，省略了真实设备的硬件控制和安全适配。请只加载自己训练或来源可信的模型。

```bash
python -m unittest discover -s tests -v
```

[MIT 许可](LICENSE) 适用于仓库中的原创代码与文档。赛事规则、数据和第三方软件沿用各自许可。
