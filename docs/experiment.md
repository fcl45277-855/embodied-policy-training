# 一次没有通过闭环验证的改进

同一份训练代码，两种示范组合。加入扰动后的恢复示范后，离线动作误差下降了，为什么仍然保留原版？

这是仓库自带的合成记忆任务，不涉及 OpenLET 服务器或真实机械臂。方向提示只出现四帧。小车随后移向目标，中途被推偏，最终需要靠近目标并保持闭合。每一次模型输出都会改变下一轮读数。

## 复现实验

在仓库根目录运行。两组使用相同的 48 个训练布局、8 个验证布局、训练随机数种子 23、batch 8 和 4 步动作块。候选组为每个训练布局追加一次老师恢复，扰动时刻和强度有变化。一个布局的两次记录保持在同一组，验证布局不变。

```bash
python skills/embodied-policy-training/scripts/toy.py make runs/normal --kind cue
python skills/embodied-policy-training/scripts/toy.py make runs/paired --kind cue --recovery

python skills/embodied-policy-training/scripts/train.py --data runs/normal --out runs/base --epochs 64
python skills/embodied-policy-training/scripts/train.py --data runs/paired --out runs/candidate --epochs 32

python skills/embodied-policy-training/scripts/toy.py run runs/base/policy.pt runs/base.jsonl --start 12000 --count 48
python skills/embodied-policy-training/scripts/toy.py run runs/candidate/policy.pt runs/candidate.jsonl --start 12000 --count 48
python skills/embodied-policy-training/scripts/compare.py runs/base.jsonl runs/candidate.jsonl --by light side
```

第一组每轮更新 6 次，共 64 轮。第二组每轮更新 12 次，共 32 轮。两组最大更新预算都是 384 次，按各自验证损失最低的轮次保存。训练过程使用自身上一拍提议的动作，离线回放仍然使用示范状态。闭环测试才会根据当前策略更新位置与夹爪。

## 一次实际运行

Windows CPU，Python 3.13、PyTorch 2.10.0、NumPy 2.4.2。数值可能随线程、线性代数库和 PyTorch 版本变化。复现时以本机新生成的日志为准。

| 观察量 | 普通示范 | 普通示范加恢复 |
|---|---:|---:|
| 训练回合 | 48 | 96 |
| 验证集连续命令 RMSE | 0.01469 | 0.01334 |
| 验证集开合不一致率 | 2.08% | 2.60% |
| 闭环满分 | 41/48 | 40/48 |
| 闭环动作均分 | 95.625 | 95.000 |

连续命令误差改善，开合不一致率却上升。逐场对照能看见均分隐藏的变化。

- **候选救回 3 场**，编号为 12011、12012、12025。
- **候选新增 4 场失分**，编号为 12024、12028、12030、12046。
- 48 场都有效，每场平均变化 −0.625 分。保留普通示范模型作为比较基线。

本例是开发对照。一个训练随机种子和 48 个模拟场景不能证明恢复示范总会降低表现。两版看到的样本分布和验证可选轮次数也不同。

## 下一次训练前先检查哪里

1. 读取四个退步场景的 `components`，区分没靠近、没有效闭合和最后没持稳。
2. 对齐提示消失、扰动、首次闭合、最后一拍，画出位置误差和闭合量。检查第一次动作分歧出现在扰动前还是扰动后。
3. 在相同布局族上改一个因素，例如提高闭合附近的损失权重，记录所有修复和新增退步。
4. 选定方案后再冻结一个未见组，重复多次训练随机种子。不要反复用上面七个编号估计最终成功率。

[回到训练流程](../skills/embodied-policy-training/references/training-loop.md) · [数据约定](../skills/embodied-policy-training/references/data.md)
