---
name: embodied-policy-training
description: "Train, fine-tune and diagnose vision-action policies for simulated robot manipulation from demonstrations. Use for 具身模型训练、模仿学习、示范对齐、抓放时机、传送带拦截、闭环掉分复盘，或 OpenLET 任务 2、4、5. Includes CNN-GRU action chunks, visual event prediction and causal timing correction."
---

# 具身策略训练

把任务描述、可用观测和动作接口落实到一个可训练、可重放、可闭环验证的策略。优先使用项目已有的数据管线、训练器、模拟器与原始评分器。下文路径相对本文件所在目录。

## 接手一项任务

1. **读当前证据。** 对照评分器、训练配置、示范与失败回合。确认机器人、观测顺序、动作含义、控制步长、初始姿态和重置约定。写下当前版本、主指标、开发场景和未见组。只在关键缺口无法从项目确定时再问用户。
2. **检查可见信息。** 将实际发送的命令与决策时已到达的最新观测配对。按布局族和回合隔离训练、验证与最终评测。场景真值、接触、阶段、种子和得分只供离线监督或诊断。先抽查一条完整回合，再批量转换。格式与时间约束见[数据指南](references/data.md)。
3. **按失败原因选路线。** 只读相关案例。已有强基线时只改一个可核验的因素，保留原版作为同场对照。

| 观测或失败模式 | 首选试验 |
|---|---|
| 相似画面对应不同历史，抓空后需要重试 | [任务 2](references/task-2.md) · 三相机、GRU、自反馈命令、动作分块与首抓诊断 |
| 目标持续移动，机械臂在接触前遮挡目标 | [任务 4](references/task-4.md) · 预测位置和到达时间、证据记忆、接触修正、颜色与位置交叉对照 |
| 布局开局可见，抓放顺序稳定，闭合时早时晚 | [任务 5](references/task-5.md) · 事件对齐、分组交叉拟合与有界时机修正 |

4. **执行训练。** 先过拟合少量示范，核对损失、命令单位、二值通道和回合边界。再训练候选，保留每次运行的配置、数据指纹、验证曲线和最优权重。已有项目适配器优先。使用本包示例时，将 `SKILL_DIR` 替换为本技能目录，准备 Python 3.10+、NumPy 和 PyTorch。输出到项目下的新目录。
5. **从回放走到闭环。** 检查换图、遮挡、时间偏移、漏发、复位、训练与重载输出。用相同物理条件比较候选与原版，列出新修复和新退步的场景。动作大幅变化但机器人不动时先查执行链路。选型后冻结候选，在新布局上验证。按需读取[训练与复盘流程](references/training-loop.md)。
6. **交付。** 报告实际训练的版本、数据划分、主要动作指标、总分、哪些条件通过以及还不能证明什么。区分合成、开环、完整模拟器和官方成绩。缺少实机接口时不要声称已在真实机器人验证。用户暂停训练时保留进度，不自动恢复、提交或发布。

## 随附工具

```bash
python SKILL_DIR/scripts/train.py --data my-data --audit
python SKILL_DIR/scripts/train.py --data my-data --recipe memory --out runs/student-01
python SKILL_DIR/scripts/compare.py baseline.jsonl candidate.jsonl --plan plan.jsonl
```

- `--recipe` 可选 `memory`、`intercept`、`timing`。训练前检查各路线的数据前提。只有 memory 使用神经网络优化器，另两份精简示例用岭回归。
- 没有实际示范时，可以用 `python SKILL_DIR/scripts/demo.py --out runs/toy` 验证工具链，并列明真实任务还缺少的观测与标签。合成器只用于教学与测试。
- 运行时按整回合复位。每次 `propose` 后依据执行结果调用 `accept(sent)` 或 `discard()`。推送移动目标时使用真实时间差，固定顺序的抓放轨迹以已发布命令计数。
- 这些程序面向仿真。部署到其他设备前需根据实际接口补齐单位转换、限幅、控制状态和安全检查。不得将模拟器特权状态当作策略观测。
