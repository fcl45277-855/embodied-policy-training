# Embodied Policy Training

想让机器人学一件从没做过的事，还没采数据？可以先告诉智能体你想让它做什么。这个 Skill 会帮你找出最值得先试的一步，看看第一批示范应该录下什么。

已经有数据或模型时，也可以用它检查示范、训练或微调策略，再让新旧两版在同一批场景里各跑一遍，看看哪些回合有了进步，哪些反而退步了。

**只想看成绩？** [下载独立评测工作台](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/openlet-workbench.zip)，不用安装智能体。解压后，Windows 用户可以双击 `start.cmd`。其他系统在解压目录里执行 `python openlet.py web --open`。两种方式都需要 Python 3.10 或更高版本。

[从一句话开始](#从一句话开始) · [如何安装](#如何安装) · [怎样提问](#怎样提问) · [运行示例](#运行示例) · [比赛提交与进度查询](#比赛提交与进度查询) · [接入自己的数据](#接入自己的数据) · [完整经验复盘](docs/case-studies/README.md) · [English](README.en.md)

## 从一句话开始

> 请用 embodied-policy-training 帮我想想。我想让巡检车在没去过的仓库里选对岔路，可路标经常被货物挡住。还没开始采数据，第一天该试什么？

先在仿真里选一个岔路口，每次都让车从同一位置出发，给它同样长的时间。第一遍只许看正面，第二遍允许从侧面再看一眼。如果只有第二遍选对了，再做一次同样的侧移动作，这次把侧面的路标也遮住。

要是车又选错了，就值得录下它**什么时候需要换个角度看**。如果根本没法侧看，就沿着来路往回找。假如路标只有在上一个转弯处才看得清，单独录下最后几秒的选路过程，恰好会漏掉最有用的画面。

你也可以从[新任务指南](skills/embodied-policy-training/references/new-task.md)里看几个完全不同的例子。换到反光台面后抓空了，怎样分清是没看准还是抓住后打滑？同一块布要按两条指令折出不同效果，怎样判断机器人有没有用上指令？

<details>
<summary>在电脑上试一次选路实验，只需要 Python 3.10 或更高版本</summary>

克隆仓库后，在仓库根目录运行下面的命令。每次使用新的输出目录。

```bash
python skills/embodied-policy-training/scripts/active_view.py --out runs/view
```

这是个合成小实验。程序用四条示范学会根据标识选路，并估计再看一眼值不值得。下面是默认设置下选对的次数。

| 正面路标 | 只看正面 | 可以侧看 | 可以侧看，但侧面标识被遮住 |
|---|---:|---:|---:|
| 看得清 | 8/8 | 8/8 | 8/8 |
| 被挡住 | 4/8 | 8/8 | 4/8 |

最后一列里，车在正面被挡时仍然侧看了八次，却没能多选对一次。这个对照能让你看出新信息的作用。八次试验重复了两种标识，结果只说明这个例子里的规律。查看 `runs/view/summary.json` 可以找到每组的结果。想试试多看一眼的代价高了会怎样，可以换一个输出目录，在命令末尾加上 `--cost 0.6`。

</details>

## 如何安装

如果电脑上已经有 Node.js 和 `npx`，可以在训练项目目录里通过 [Skills CLI](https://github.com/vercel-labs/skills) 直接从 GitHub 导入。按提示选择智能体和安装位置。

```bash
npx skills add fcl45277-855/embodied-policy-training --skill embodied-policy-training --no-telemetry
```

也可以用仓库自带的 [Python 安装器](#在电脑上装到自己的项目)。用网页版时，可以[下载技能 ZIP](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/embodied-policy-training.zip) 或复制[通用指令](portable/INSTRUCTIONS.md)。这几种方法选一种即可。如果只想试跑 Python 脚本，克隆仓库后直接看[运行示例](#运行示例)。

| 你使用的工具 | 如何导入 | 如何确认安装成功 |
|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | 把完整技能目录放到项目的 `.agents/skills/` | 开启新会话，输入 `$embodied-policy-training` |
| [Claude Code](https://code.claude.com/docs/en/skills) | 放到项目的 `.claude/skills/` | 使用 `/embodied-policy-training` 开头，后接你的需求 |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | 放到项目的 `.agents/skills/` | 执行 `/skills reload` 刷新，再用 `/skills list` 查找技能名称 |
| [Antigravity](https://antigravity.google/docs/skills/) | 放到项目的 `.agents/skills/` | 在 IDE 的 Customizations 中查看，或在 App 中输入 `/embodied-policy-training` |
| [Claude 网页版](https://support.claude.com/en/articles/12512180-use-skills-in-claude) | 在支持自定义技能的账户中，打开 Customize → Skills，上传[技能 ZIP](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/embodied-policy-training.zip) | 启用后开新对话，说明要用这个技能 |
| [Gemini 网页版](https://support.google.com/gemini/answer/15146780?hl=zh-Hans)和其他接受文字指令的智能体 | 把[通用指令](portable/INSTRUCTIONS.md)的正文复制到 Gem 的指令栏、项目指令或新对话开头 | 发一份变量清单，让它先复述训练条件和缺少的信息 |

如果 Gemini CLI 没有列出技能，先看当前项目是否处于[受限模式](https://geminicli.com/docs/cli/trusted-folders/)。只在你检查过并信任的项目中启用项目技能。Claude 网页版需要单个技能的 ZIP，请用上表里的下载链接。GitHub 的 “Download ZIP” 会把整个仓库打包进去。

### 在电脑上装到自己的项目

需要 Git 和 Python 3.10 或更高版本。把 `../my-robot` 换成你已有的训练项目目录。如果路径中有空格，记得保留引号。

```bash
git clone https://github.com/fcl45277-855/embodied-policy-training.git
cd embodied-policy-training
python install.py --agent all --project "../my-robot"
```

`all` 会在项目的 `.agents/skills/` 和 `.claude/skills/` 下各放一份。Codex、Gemini CLI 和 Antigravity 共用第一份，Claude Code 读第二份。只用一个工具时，把 `all` 换成 `codex`、`claude`、`gemini` 或 `antigravity`。

想先看会写到哪里，在命令末尾加 `--dry-run`。同一版本重复安装会跳过。遇到同名但内容不同的文件夹，脚本会停下来。升级时先把旧目录备份到技能目录以外，再重新安装。

想在多个项目中使用这个技能，可以运行 `python install.py --agent codex --user`，按需替换工具名。其他支持 [Agent Skills](https://agentskills.io/specification) 规范的工具，可以使用 `python install.py --skills-dir "你的技能目录"`，或者直接复制 [embodied-policy-training](skills/embodied-policy-training) 整个文件夹。打开文件夹就应该看到 `SKILL.md`。

如果修改过技能，运行 `python install.py --zip out/embodied-policy-training.zip` 就能在本机重新打包。请使用新的文件名。安装器只收录清单中的技能文件，不会把训练日志、示范数据和模型权重一起打包。

复制文字指令后，智能体可以帮你审查方案、分析你提供的日志或写出训练命令。实际训练还需要能读取数据、运行 Python，并访问你授权的算力。网页对话通常看不到电脑上的本地路径，可以先用一小段脱敏样本试一试。

## 怎样提问

### 准备训练时可以照着填

**正式训练前，请提供训练变量和取值范围，或者告诉智能体去哪个配置文件里读。** 比如光线有明暗两档，目标可能在左边或右边。这四种组合各有多少段示范？哪一组失败最多？如果只看平均分，就容易漏掉这类问题。

把方括号里的内容换成你的实验条件。可以直接在对话里列出变量，也可以给出智能体能读取的配置文件，指出变量写在哪一节。

固定不变的条件也请写明取值。还没定下来的部分可以写“待确认”。智能体会先检查已有数据，等你补齐影响训练的条件后再开始训练。[查看变量填写示例](skills/embodied-policy-training/references/variables.md)

```text
请使用 embodied-policy-training。
我希望机器人学会 [目标]。满足 [成功条件] 算成功一次。
项目和数据在 [路径]。已有权重在 [路径，或写从头训练]。
训练变量是 [变量名、取值或范围、单位、相对哪个位置、何时变化]。
这些变量可以 [同时变化的组合]，不能 [禁止出现的组合]。
保持不变的是 [相机、控制频率等固定条件]。
训练参数按 [配置路径或具体数值] 执行，允许调整 [参数和范围，或请先给建议]。
可用资源是 [设备、时长或预算]。只允许在 [离线环境或指定仿真环境] 运行。
请先核对变量覆盖情况，再 [检查数据、训练、微调或对比]。结果保存在 [新目录]。
```

### 训练变量要写多细

同样写“位置随机”，左右各移动 5 厘米，整个区间就有 10 厘米。如果你说的是总共 5 厘米，范围就小了一半。写清原点、方向和单位，别人才能照着重现。

| 你想表达的意思 | 建议的写法 |
|---|---|
| 每个回合有哪些变化 | 光照有明暗两档，物体有黑白两种颜色。每回合开始时各选一次，途中不变 |
| 坐标或距离如何测量 | 以桌面中心为原点，沿机器人视角的左右方向，范围为 −5 cm 到 +5 cm，向右为正。 |
| 能否同时变化 | 两种光照都可能配两种外观，位置独立变化。重点检查暗光下靠右的黑色样本 |
| 哪些条件必须保持不变 | 相机位置固定，控制频率设为 20 Hz。在对比新旧模型时，使用同一批初始状态。 |
| 训练时允许调什么 | 固定训练集和验证集。每次最多训练 20 轮，学习率可以在 0.0001 到 0.001 之间选 |
| 如何判断新模型更好 | 在相同的 40 个测试场景中比较成功次数，并单独列出“原模型成功但新模型失败”的场景。 |

这些数值都只是例子。光照和位置决定模型会遇到什么情况，学习率和训练轮数决定模型怎么学。拿不准学习率时，可以请智能体先给建议。实际场景允许怎样变化，需要你提供依据，不能凭几条示范来猜。

你说某种组合会出现，记录里却没找到对应样本，智能体会把它列为“未覆盖”。如果日志压根没记这个变量，就标为“未知”。写下变量并不会自动生成缺少的示范，也不会让模型直接读到场景中的真实坐标。

### 一条可以直接改的请求

> 请用 embodied-policy-training 检查 ./data。场景变量写在 ./configs/env.yaml 的 randomization 段里，光照和位置可以同时变化，相机固定。先告诉我每种组合各有多少个独立场景，同一场景换颜色后别分到训练集和验证集两边。用现有配置在一张 GPU 上训练，最多两小时。最后用相同场景对比新旧两版，逐条列出新失败的回合，把结果放在 ./runs/check-01。

如果只想检查数据，把训练要求改成“先找出时间对不上的图像和动作，给我一条能复查的记录，暂时不训练”。如果已有表现不错的模型，附上权重和日志目录，说明允许改哪些层。想查某次失败时，再附一条相似的成功记录，方便定位两次动作从哪一步开始不同。

## 运行示例

没有自己的数据也可以试。示例里有一辆小车，方向提示只出现四帧。等它能动时，提示已经消失了。途中小车还会被推偏一次。模型要记住刚才的方向，重新靠近目标，并在最后保持住。

### 先跑一版

从上面克隆的 `embodied-policy-training` 仓库根目录运行。已经有 Python 虚拟环境的话，直接激活它。第一次使用时，也可以运行 `python -m venv .venv` 创建一个。在 Windows PowerShell 中用 `.\.venv\Scripts\Activate.ps1` 激活，在 macOS 或 Linux 上用 `source .venv/bin/activate`。

```bash
python -m pip install -r requirements.txt
python skills/embodied-policy-training/scripts/demo.py --recipe memory --out runs/first
```

第一次安装 NumPy 和 PyTorch 可能需要联网。装好后，演示用本机 CPU 就能跑。脚本会生成 48 段训练示范，另留 8 段用来挑选模型。接着，它从磁盘重新加载模型，让模型在 24 个没见过的合成场景里控制小车。模型这一步的动作会影响它下一步看到的画面，这就是闭环测试。

`--recipe memory` 只运行这个例子。去掉这两个词可以运行全部三种示例。每次换一个新的输出目录，以免把不同实验的文件混在一起。

### 先看哪几个文件

先打开 `runs/first/synthetic-only.json`。如果 `valid` 为 24，`action_full` 为 18，说明 24 轮都有有效结果，其中 18 轮达到全部动作要求，成功率为 75%。`action_mean` 是平均动作分，和成功率的含义不同。

| 想了解什么 | 查看路径 |
|---|---|
| 哪些轮次失败了 | `runs/first/memory/closed-loop.jsonl`。每行是一个场景，查看 `case` 找到对应轮次，查看 `components` 确认各步骤得分。 |
| 训练数据长什么样 | `runs/first/memory/data/`。包含示范数据、通道定义以及各轮次的分组信息。 |
| 下次怎么重跑 | `runs/first/memory/fit/run.json`，记录参数、软件版本和输入文件的校验值 |
| 最终选了哪一轮 | `runs/first/memory/fit/metrics.json`，还可以查看动作误差、换错图像后的对照和重载校验 |
| 继续训练要用哪个文件 | `runs/first/memory/fit/policy.pt`，旁边的两份 JSON 也一起保留 |

### 接着试一次微调

这次给每个训练场景再补一条示范，让模型多看一次小车被推偏后怎样回到目标。微调时冻结图像处理网络，也就是保留它的参数，只更新负责记忆和输出动作的部分。训练 5 轮后，再让新版跑刚才那 24 个场景。

```bash
python skills/embodied-policy-training/scripts/toy.py make runs/updated --kind cue --recovery
python skills/embodied-policy-training/scripts/train.py --data runs/updated --init-from runs/first/memory/fit/policy.pt --freeze-encoder --epochs 5 --out runs/adapt
python skills/embodied-policy-training/scripts/toy.py run runs/adapt/policy.pt runs/after.jsonl --count 24
python skills/embodied-policy-training/scripts/compare.py runs/first/memory/closed-loop.jsonl runs/after.jsonl
```

在一次 CPU 测试中，微调后的验证集损失从 0.2980 降至 0.2956，模型模仿动作的误差也略有下降。但在 24 个测试场景中，成功次数依然是 18 次。所以这次我们保留了原版。另一组[逐场实验](docs/experiment.md)里，新版救回了 3 场，却也丢了原本能完成的 4 场。看比较结果时，`gained_full` 和 `lost_full` 会分别列出这两类场景。

### 把变量放在一起看

刚才的日志记录了光照 `light` 和方向 `side`。在比较命令后面加上 `--by light side`，就能看到每种组合里各有多少轮成功。

```bash
python skills/embodied-policy-training/scripts/compare.py runs/first/memory/closed-loop.jsonl runs/after.jsonl --by light side
```

| 场景条件 | 原版成功次数 | 微调后成功次数 |
|---|---:|---:|
| 亮，向左 | 6/6 | 6/6 |
| 亮，向右 | 3/5 | 3/5 |
| 暗，向左 | 7/8 | 7/8 |
| 暗，向右 | 2/5 | 2/5 |

6 次失败中有 5 次发生在目标位于右侧的场景。下一步可以固定起点和扰动，分别测左右两个方向，再只改变光照。每组只有 5 到 8 个样本，还不能断定失败是光照造成的。这些数字来自合成示例，换环境或软件版本后可能不同。

## 比赛提交与进度查询

仓库包含三个可以独立使用的入口。训练 Skill 负责和智能体协作。命令行脚本可以提交和追踪评测。这个项目还提供 [OpenLET 评测工作台](apps/openlet/README.md)，可以在本机用浏览器查看结果。三者共用一套统计代码。

![评测工作台的内置模拟示例，包含得分曲线、分项与逐轮明细](docs/workbench.png)

```bash
python openlet.py web --open
```

第一次打开没有本地记录时，会看到标有“模拟数据”的示例。点一下曲线里的低分点，就能看到那一轮的分项和事件。导入自己的报告后，在“成绩明细”中切换到“按种子”，查看同一个随机种子（seed）运行了多少次、最低分是多少、哪些分项有失分。选择“未满分”，只要有一次没拿满分的种子就会出现在表格里。

想把几次提交放在一起看，可以在“导入数据”里一次选中多份逐轮 JSON 报告。侧栏会列出每份报告的均分和中位数。点“导出本批汇总”就能拿到一张 CSV 表，每份报告占一行。表里还列出了满分率、各分项的得分和有多少轮能查到种子。想给某次评测补上日志或种子表，单独导入那份报告就行。

**轮号不能代替种子。** 如果报告没写种子，可以同时导入该次评测的详细日志，或提供 `round,seed` 对照表。匹配不到的轮次标成“未知”。同一轮出现两个不同的种子时，保留这一轮的成绩，单列冲突，不并入任何种子。

在仓库根目录也可以直接运行命令。第一条列出公开任务。第二条处理你已下载的报告和日志，把结果保存为 Markdown、JSON 和 CSV。只有报告时可以省略 `--log run.log`。

```bash
python openlet.py tasks
python openlet.py analyze --report rounds.json --log run.log --save result.json --markdown summary.md --csv per-round.csv
python openlet.py web --review result.json --open
```

模型打包后，你可以让智能体检查文件，提交一次线上仿真评测，随后跟到出分。也可以直接给它评测编号，或者把下载好的逐轮报告和日志交给它统计。查询和统计不会消耗提交次数。

> 请查一下这次评测到哪一步了。结束后告诉我有效轮数、总分中位数和满分率。按阶段统计每个动作出现了多少次、覆盖了多少轮。把第一次和第二次抓取分开算，再看看从抓取到放开通常要多久。

如果 100 轮里只有 20 轮记录到了第二次抓取，对应的时间中位数只能代表有时间记录的这些轮次。报告会列出每个中位数用了多少样本。没有时间戳的动作仍能计数，耗时留空。

[比赛平台模块与使用示例](skills/embodied-policy-training/scripts/openlet/README.md)里有登录配置、预检、一次性提交、断点续传、状态跟踪和离线统计的命令。安装完整 Skill 或下载单技能 ZIP 时已包含这个模块，只需 Python 3.10 或更高版本。

## 接入自己的数据

已有训练工程时，请提供项目入口、示范目录、变量定义和评估方法。让智能体沿用原项目的数据格式和训练器。先抽一条完整记录，核对画面出现的时间、关节角度的单位，以及每条动作指令与当时的画面是否对应。

想用仓库里的小模型，可以参照 `runs/first/memory/data/` 和[数据指南](skills/embodied-policy-training/references/data.md)准备下面三样东西。

- `spec.json` 写明有几路相机、每一列状态和动作表示什么。
- `episodes.jsonl` 每行指向一个回合，写明它属于哪组场景、用于训练还是验证。同一场景的重复演示和换色版本放在同一组。
- 每个回合一个 `.npz` 文件，保存图像、状态、已发送的命令和时间戳。

把命令里的 `my-data` 换成自己的数据目录。第一条只检查数据，有问题先修正。第二条才开始训练。

```bash
python skills/embodied-policy-training/scripts/train.py --data my-data --audit
python skills/embodied-policy-training/scripts/train.py --data my-data --recipe memory --out runs/my-policy
```

`--audit` 参数会检查数据格式、时间顺序和分组情况。想按光照和方向比较表现，还需要把每一轮的实际取值写入评估日志的 `factors` 字段中，例如 `{"light":"dim","side":"right"}`。使用 `--by` 参数时，请使用相同的字段名称。

| 问题类型 | 参考文档 |
|---|---|
| 只有目标，想知道第一批数据该采什么 | [新任务指南与配对试验](skills/embodied-policy-training/references/new-task.md) |
| 不确定使用哪个模型或冻结哪些层 | [模型选择与微调](skills/embodied-policy-training/references/methods.md) |
| 相机与控制器的采样频率不一致 | [数据格式说明](skills/embodied-policy-training/references/data.md) 与 [时间对齐工具](skills/embodied-policy-training/scripts/align.py) |
| 已有仿真环境，想接入模型 | [推理接口](skills/embodied-policy-training/scripts/policy.py) 与 [回合对比](skills/embodied-policy-training/references/training-loop.md) |
| 训练误差很小但实际运行失败 | [失败诊断清单](skills/embodied-policy-training/references/diagnosis.md) |
| 想了解这些方法的实验背景 | [项目完整复盘](docs/case-studies/README.md) |

随附训练器提供一种带记忆的神经网络策略和两种基于事件的回归方法。`--init-from` 只接受本训练器生成、输入输出规格相同的 `memory` 权重。语言条件策略和其他预训练模型请用原工程加载、微调。示例用于离线学习与仿真，不提供实体机器人的控制接口。只加载自己训练或来源可信的模型。

## 验证与许可

如果你改了程序，或想确认安装包和训练流程都能正常工作，可以从仓库根目录运行测试。

```bash
python -m unittest discover -s tests -v
```

[Skill 入口](skills/embodied-policy-training/SKILL.md)和随附工具可以单独复制。项目复盘、专用分析工具和测试保留在仓库里。

本项目原创代码和文档采用 [MIT 许可](LICENSE)。第三方软件和外部数据沿用各自许可。
