# OpenLET 训练复盘

[回到使用指南](../../README.md) · [通用 Skill](../../skills/embodied-policy-training/SKILL.md) · [训练方法](../../skills/embodied-policy-training/references/methods.md)

这些复盘记录了三个项目中实际用过的老师、训练数据规模、架构选择、失败版本和验证边界。文中的命令均从仓库根目录运行。只安装 Skill 就能使用提炼后的训练方法，完整的历史证据留在本目录。

## 三个任务，三个训练决定

| 任务与复盘 | 最难判断的事 | 训练方法 | OpenLET 任务最高分 |
|---|---|---|---:|
| [2 · 双臂协同搬箱](task-2.md) | 手又回到箱沿，究竟在接近还是重抓？ | 三路视觉、GRU 记忆、动作分块和几何修正 | [100](https://openlet.openatom.tech/api/v1/events/openlet/leaderboard?board=LEADERBOARD-JM40OZXGRW) |
| [4 · 开关件对齐](task-4.md) | 夹爪挡住盒子后，什么时候推、推到哪里？ | 遮挡前定位、到达时刻预测、连续动作和末端纠偏 | [100](https://openlet.openatom.tech/api/v1/events/openlet/leaderboard?board=LEADERBOARD-VEHTFQWHJW) |
| [5 · 食品盒收纳](task-5.md) | 看准了盒子，为什么还是抓空？ | 按抓放事件对齐轨迹，用实测关节角调整时机 | [100](https://openlet.openatom.tech/api/v1/events/openlet/leaderboard?board=LEADERBOARD-ZSISGLURHA) |

分数为 2026 年 12 月 25 日核对的参赛队伍在 [OpenLET 公开榜](https://openlet.openatom.tech/events/openlet/leaderboard) 上的分任务最高成绩。编号沿用项目总序，任务 4、5 分别对应 4Pro 的任务一、二。榜单最高成绩不能说明所有随机场景都能通过。仓库自带的示例代码是独立编写的教学实现，未发布参赛权重、原始示范或比赛镜像。

## 先看三次失误

**搬箱时，模型一启动就失败。** 同一份学生权重从默认视角接管，三次都是 0 分。恢复训练时的头部视角后，四次都搬完了两箱。这个案例说明为什么相机姿态和复位方式也要跟权重一起记录。[看怎样选老师、训练记忆和核对首抓](task-2.md)

**推盒时，本地 99.25 分，线上只有 85.10 分。** 早期模型在 35 个失分回合中有 32 个丢了到边分，同样有 32 个丢了入箱分。后来把关键的定位移到遮挡之前。另一次排查发现，程序发出数百步指令，夹爪却只移动了 0.78 毫米。[看颜色与位置的交叉对照、落箱实验和执行链路](task-4.md)

**收纳时，定位只差 0.41 毫米，整轮却只拿 45 分。** 两次下发动作的传感器编号从 52 跳到 65，模型跳过了抓取。从此把传感器时间、决策时间和实际命令序号分开记录。[看如何学抓放时间和重现漏拍](task-5.md)

## 从实验取走哪些方法

| 遇到的现象 | 能直接迁移的检查 | 相关工具或指南 |
|---|---|---|
| 老师总分相同，首轮接触表现不同 | 逐次标注首次达成、重试、恢复和耗时，按来源选择监督 | [数据与训练](../../skills/embodied-policy-training/references/training-loop.md) |
| 增加修正后常规样本退步 | 保留父模型，固定归一化，对零偏移和已解决样本分别回归 | [模型与微调](../../skills/embodied-policy-training/references/methods.md) |
| 外观、位置、光照同时影响动作 | 做同物理状态的配对换色，再在独立场景重跑 | [成对实验](../../examples/sweep.py) |
| 逐轮汇总有损失，未知每个物体的颜色 | 先核对计分和有效轮数，避免从聚合数据推断因果 | [分项核算](../../examples/audit_alignment.py) |
| 离线误差更小，整轮动作反而变差 | 在相同场景列出新增成功、退步和无效记录 | [逐场比较](../../skills/embodied-policy-training/scripts/compare.py) |
| 部署命令与训练时序不一致 | 拆开采集、可用、决策、发布与实际运动，验证多次独立复位 | [问题排查](../../skills/embodied-policy-training/references/diagnosis.md) |

历史分数来自公开榜单与当时的训练、评测记录。分任务最高分、某个版本的线上记录、本地原生仿真以及简化实验各自有不同的证据范围。复盘保留了有用的失败与反例。这里没有原始训练集、参赛镜像、私有账号或逐次提交标识。
