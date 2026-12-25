# 接入自己的示范

[训练流程](training-loop.md) · [对齐工具](../scripts/align.py) · [数据检查](../scripts/episodes.py) · [推理接口](../scripts/policy.py)

## 目录与轴顺序

一个目录包含 `spec.json`、`episodes.jsonl` 和每回合一个 NPZ 文件。三个教学环境会生成可直接检查的样本。训练器将训练与验证回合读入内存，适合先验证一小批数据。大规模图片流可替换为分片读取，沿用回合分组、时间约束与窗口掩码。

```json
{
  "cameras": ["head", "left_wrist", "right_wrist"],
  "height": 48,
  "width": 64,
  "state": ["arm_rad", "measured_jaw"],
  "action": ["arm_target_rad", "close"],
  "binary": ["close"],
  "max_age_s": 0.12
}
```

这是格式示例。通道、名称、单位、顺序、相机裁剪与最大容许帧龄都要根据目标系统设定。高宽至少 8。每个状态量、每个动作量分别列名。离散开合通道只能是 0 或 1，连续手指关节放在连续通道里。至少需要一个连续动作。示例里的 `simulator` 键是玩具环境的标记，真实数据无需添加。

```jsonl
{"file":"a.npz","group":"layout-a","split":"train"}
{"file":"b.npz","group":"layout-b","split":"train"}
{"file":"c.npz","group":"layout-c","split":"train"}
{"file":"d.npz","group":"layout-d","split":"val"}
{"file":"e.npz","group":"layout-e","split":"test"}
```

`group` 是布局族。把同一场景重试、换色、裁剪和相邻片段归入同一组，保留一致的 split。至少需要 train 与 val。test 可不提供。若提供，程序只检查路径与分组，训练时不读取内容。封存集不能仅靠篡改 group 名来隔离，需要从原始采集记录核对来源。

### 每个 NPZ

T 为实际发布的命令数量，V 为相机数，D 为状态维数，A 为动作维数。只保存数值数组，不使用 pickle、对象数组或从日志执行代码。

| 名称 | 类型和形状 | 定义 |
|---|---|---|
| `rgb` | uint8 [T,V,H,W,3] | 顺序固定的 RGB，0–255，图像预处理须与部署一致 |
| `state` | float [T,D] | 本次决策已获得的机器人读数 |
| `action` | float [T,A] | 经审核的老师实际发送命令，连续通道使用其原始单位 |
| `observed_s` | float64 [T,V+1] | 相机各帧的采集时刻，最后一列为状态采集时刻 |
| `ready_s` | float64 [T,V+1] | 各观测实际可供程序读取的时刻 |
| `decision_s` | float64 [T] | 读取快照并开始本次决策的时刻 |
| `sent_s` | float64 [T] | 实际发布时刻，同一时间基准下的秒数 |
| `targets` | float [T,3]，可选 | 只供 intercept 的训练和离线诊断，列含义见下文 |

每行满足 `observed_s ≤ ready_s ≤ decision_s ≤ sent_s`。发送时距离最早采集的样本不能超过 `max_age_s`。参考实现假定串行控制，下一次决策不早于上一次发送。记录设备分属不同时钟时，先估计同步关系与误差。没有采集或到达时间的旧记录应标明限制，不能为了通过检查编造时间。最少两条命令。

### 三条路线的额外约束

- **memory** 使用所有相机、当前状态、隐藏状态和上一条命令。只对有真实标签的未来步求损失。训练时输入学生自己的动作历史，但图像和实测状态仍来自录制，须另做闭环验证。
- **intercept** 以第一路相机为目标区域，要求训练回合提供 `targets`。每行为 `[slot, lateral_position, seconds_until_contact]`。0 表示无可用目标，此时其余两项可填 0。可见帧以 1、2、3 等连续编号标注目标。最后一列是从该帧曝光到示范推送事件的正时间差。每条训练回合有相同的对象顺序和数量。只给遮挡前、能区分单个目标的帧做正标注。静止背景中存在多个强反光物体时，应替换质心提取器。部署只接收画面和时钟，不接收这张标签表。
- **timing** 至少三个训练组，需指定二值开合通道。所有训练示范的开合模式顺序相同，切换点不能在最后一拍。开局画面影响整段轨迹，第一帧应可见布局。根据控制频率选择 `--lead`、`--lag` 与 `--max-shift`。提前量必须大于修正上限，首个触发前需要足够的历史。若回合间切换次数不同，先排查标签抖动或改用 memory。

## 将异步观测对齐到真实命令

已有正确对齐的数组时，可直接存为上表的 NPZ。若有异步记录，先按单回合导出下列中间数组，交给转换器。

- 每次决策均有 `decision_s`、`sent_s`、`action` 和 bool 向量 `accepted`。只有发布成功的决策保留。发送失败的尝试可另存日志诊断。
- 相机按 spec 顺序存成 `cam0`、`cam1` 等，每路 [N,H,W,3]。状态存成 `state`，形状 [M,D]。每路独立提供 `cam0_capture_s`、`cam0_ready_s` 或 `state_capture_s`、`state_ready_s` 等 float64 向量，长度与各路样本一致。
- 若有 `targets`，它在异步记录中与 `cam0` 按曝光逐帧对应。转换后才变成每条已发送命令对应一行。
- 按可用时刻排序，在每个决策点选择已经到达的最新曝光。迟到的旧帧不会覆盖新帧。没有足够历史或样本过期时转换失败，不会借用后面的画面。

```bash
python skills/embodied-policy-training/scripts/align.py raw-one.npz my-data/spec.json my-data/a.npz
python skills/embodied-policy-training/scripts/train.py --data my-data --audit
python skills/embodied-policy-training/scripts/train.py --data my-data --recipe memory --horizon 8 --out runs/memory-v1
```

若源文件是 LeRobot 表格、ROS 包或 HDF5，先确认动作语义、视频帧时间、同步与重置边界。此仓库不含这些平台的自动解码器。保留一条从原始记录到输出数组的对照用于抽查。

## 模型输出与接入

训练目录必须是新目录。`run.json` 记录训练文件、配置、程序摘要与版本。`metrics.json` 包含回放指标与模型摘要，`policy.pt` 是校验过重载动作序列的参数。错配图像指标只在有多条验证回合时生成。单看离线误差不能认定真机或官方表现。

下例从仓库根目录运行。`Policy` 用于仿真和回放，加载自己训练或信任的产物。它没有真实机器人的碰撞防护或控制器适配。

```python
from pathlib import Path
import sys

sys.path.insert(0, str(Path("skills/embodied-policy-training/scripts").resolve()))
from policy import Policy

policy = Policy.load("runs/memory-v1/policy.pt")
policy.reset()

# 在模拟器的每次决策中调用，obs 由自己的适配器提供。
def step(obs, simulator):
    cmd = policy.propose(obs.rgb, obs.state, now_s=obs.decision_s, capture_s=obs.head_capture_s)
    accepted, sent = simulator.publish(cmd)
    if accepted:
        policy.accept(sent)
    else:
        policy.discard()
```

每轮开始调用 `reset()`。每条提议必须以一次 `accept(sent)` 或 `discard()` 结束，传入限幅后实际发送的命令。在线适配器负责检查每路观测的顺序、有效期和单位。`intercept` 还核验传入的头部时间。部署端如修改模型指令，分别记录原命令、发送命令与实测运动。
