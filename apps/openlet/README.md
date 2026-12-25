# OpenLET 评测工作台

用浏览器查看提交状态、总分、分项得分和随机种子（seed）的成绩。它和训练 Skill 使用同一套分析脚本。只需要 Python 3.10 或更高版本，不需要安装 Agent、训练框架或第三方 Python 包。

[下载独立工作台](https://github.com/fcl45277-855/embodied-policy-training/raw/refs/heads/main/downloads/openlet-workbench.zip) · [提交和统计命令详解](https://github.com/fcl45277-855/embodied-policy-training/blob/main/skills/embodied-policy-training/scripts/openlet/README.md) · [官网评测工作台](https://openlet.openatom.tech/evaluation?event=openlet)

## 先看一份报告

解压后，Windows 用户可以双击 `start.cmd`。也可以在解压目录或仓库根目录运行下面的命令。

```bash
python openlet.py web --open
```

默认只监听本机 `http://127.0.0.1:8765/`。如果端口已被占用，在命令末尾加 `--port 0`，程序会显示新的地址。要关闭服务，在终端按 Ctrl+C。

1. 没有记录时会显示一份标有“模拟数据”的示例。点击曲线里的低分点，查看这一轮的种子、分项和动作事件。
2. 选择“导入数据”，加载官方逐轮 JSON。可以同时选中同一笔评测的详细日志和种子对照表。展开“事件文件、计分规则和其他设置”还能填写计分单位、满分值，或标明日志被截断。
3. 在“成绩明细”中选择“按种子”，查看每个 seed 跑了多少次、最低分是多少、各分项的中位数是多少。筛选“未满分”时，至少一次失分的种子都会显示。点开种子，可以回到对应的各轮记录。
4. 打开“阶段事件”查看事件数量、覆盖轮数、各次发生时间和相邻间隔。打开“提交进度”查看已有的状态记录、平台时间和本机轮询时间。

网页在本机处理手动导入的文件。关闭或刷新网页后，本次导入记录就不再显示。分享结果前可以先筛选，再点“导出 CSV”，它会导出匹配筛选条件的所有页。文件名、评测编号、种子和场景参数都可能涉及隐私，请先检查。

## 一次查看多次评测

在“导入数据”里一次选中多份逐轮 JSON 报告。侧栏会列出每份报告的均分和中位数。点“导出本批汇总”，就能拿到一张 CSV 表。每份报告占一行，列出总分和各分项的统计、有效轮数、满分率，以及有多少轮能查到种子。不同任务分别统计。表里的均分按收到的有效轮次计算，官方成绩请在“官网查询”里核对。

保存报告时可以保留官网的文件名，比如 `EVAL-demo-round-report.json`。如果还有一份 `EVAL-demo-round-report (1).json`，工作台会核对文件名中的评测编号和报告内容。两者都一致时才跳过副本。编号不同，即使两份报告都是满分，也会分别保留。同一编号的内容有差异时，工作台会保留两行并提示你核对。没有这类编号的文件会逐份列出。

批量导入时，满分值、计分单位和部分报告标记会应用到整批文件。规则不同时可以分批导入。要补日志、事件文件或种子表时，一次只选一份报告，避免把另一场评测的记录算进来。如果种子很长，用电子表格打开 CSV 时请把种子列设为文本，以免软件截掉末尾的数字。

## 轮号和种子怎样对应

第 7 轮不一定使用种子 7。程序读取报告中的种子字段，也会核对同一轮最后一次已结算尝试的日志。没有种子时，可以提供一份来自同一次运行的 CSV 或 JSONL 对照表。比如下面这份虚构的 `seeds.csv` 中，种子 3100 出现了两次。

```csv
round,seed
1,3100
2,4200
3,3100
```

没有依据的轮次会标成“未知”。如果同一轮出现不同的种子记录，程序会保留得分，把种子标成“冲突”，并从种子汇总中排除该轮。日志结算分与报告不一致时，不会采用该条日志的种子。重试不能当作独立的成功回合。使用不同版本的结果时，先确认任务、场景生成器和初始条件相同。

## 留下可复查的结果

只给报告就能算分。下面的示例还提供了同一评测的日志和对照表。没有的文件可以省略相应参数。每次导出使用新文件名。

```bash
python openlet.py analyze --report rounds.json --log run.log --seeds seeds.csv --save result.json --markdown summary.md --csv per-round.csv
python openlet.py web --review result.json --open
```

`--review` 也可以直接打开官方逐轮报告，重复传入可在左侧切换多份结果。`--unit edge=20:3` 表示该分项每次计 20 分、每轮上限 3 次。只在评测规则明确给出单位时使用。超出上限、不能整除或缺失的分项会单列。折算的是计分次数，动作尝试次数要看事件记录。

## 比较两次提交的种子成绩

使用两份 `analyze --save` 保存的分析结果，或者两次查询产生的 `stats.json` 文件。

```bash
python openlet.py compare-seeds before.json after.json --save changes.json
```

先核实两次评测的任务、环境版本和计分规则相同。每个共同种子只算一次，比较各自的总分中位数和分项中位数。`regressed` 列出中位数降低的种子，`lower_minimum` 列出最低分降低的种子。没有对应关系的轮次不强行配对。

## 查看我的提交

网页默认离线。若要查官网，在本机为启动进程配置 `OPENLET_TOKEN` 或 `OPENLET_COOKIE` 其中一个有效会话变量，然后运行下面的命令。不要在网页、命令行参数或聊天中粘贴凭据。

```bash
python openlet.py web --online --open
```

点击“官网查询”，输入评测编号或读取自己的提交列表。选中排队中或评测中的作品，可勾选每 30 秒刷新。自动刷新只在页面可见且未打开对话框时进行。状态和统计保存在 `runs/openlet`。若命令行和网页用不同的工作目录，请给两边指定同一个绝对路径 `--out`。

网页只查询结果。实际提交从命令行或已授权的训练 Skill 发起。下面的命令可以查看公开任务、验证本地文件、查看提交选项、跟踪已有编号以及汇总本地历史。最后三条中的示例 ID 需要替换为真实编号。

```bash
python openlet.py tasks
python openlet.py check release.zip
python openlet.py submit --help
python openlet.py status EVAL-ID
python openlet.py watch EVAL-ID --interval "抓取:放开" --poll 30 --timeout 7200
python openlet.py history --task-id TASK-ID --markdown history.md
```

只有用户明确授权并接受赛事规则时才提交。请先用 `submit --dry-run` 核对任务、队伍和摘要。参阅[预检和防重复登记说明](https://github.com/fcl45277-855/embodied-policy-training/blob/main/skills/embodied-policy-training/scripts/openlet/README.md)，把说明里的 `scripts/openlet/cli.py` 换成 `openlet.py` 即可。

这是独立的社区工具。平台判定以官网为准。源代码与发布包使用 MIT 许可。
