# controlled-software-delivery

本目录提供 **controlled-software-delivery 2.1.0** 的完整运行文件、示例、回归测试及第三方许可。

## 从哪里开始

先读 [SKILL.md](SKILL.md)。支持 skill 的宿主可按名称加载。其他模型或 harness 可直接读取同一文件，再按相对路径打开所需参考。在下面的提示词中填入实际工程的位置和授权范围。

```text
使用 $controlled-software-delivery。
项目根：[实际项目目录]。
唯一调度与当前任务入口：[实际文件]。
本轮目标及授权：[具体范围、环境与停止条件]。
先核当前源码、协议、在途任务与有效证据，按风险选择流程深度。
沿用已有成果，只读与当前动作有关的规则；缺少真正影响实现的决定时集中提出，继续不受影响的工作。
```

阶段表示责任和产出，不要求固定四个窗口。新轮次可以明确采用 v2；在途项目按 [兼容与接续](references/compatibility.md) 处理。既有授权、进度、冻结和接受继续由业务项目自己的权威入口维护。

## 内容导航

| 路径 | 用途 |
| --- | --- |
| [SKILL.md](SKILL.md)、`agents/openai.yaml` | 代理发现、入口和按需加载 |
| [workflow.md](references/workflow.md) | 四阶段、按风险选择深度、职责、依赖和人的介入 |
| [review-and-quality.md](references/review-and-quality.md) | 自检、独立审查、返工、UI和目标验证 |
| [reuse.md](references/reuse.md) | 框架、组件、库和已有能力复用 |
| [task-card.md](references/task-card.md) | 任务范围、交付说明和交接 |
| [gates.md](references/gates.md) | 放行时机、字段、命令、退出码和证据边界 |
| [compatibility.md](references/compatibility.md) | v1/v2及2.0到2.1接续 |
| `references/examples/` | 合成任务、状态、审查和目标回执样例 |
| `scripts/` | Python标准库实现的只读元数据校验器 |
| `tests/` | v1兼容和v2风险、依赖、授权、审查等回归 |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | 来源、改编关系和第三方许可 |

`references/00`至`09`的中文文件是历史路径的短兼容指引，详细规则只维护在上表文件中。不要将文件名中的旧阶段号当成当前业务授权。

## 依赖、检查与运行

本次复现环境为 Python 3.9.6，运行校验和回归只使用标准库；没有 pip 安装步骤、依赖锁文件、数据库、网络服务或应用构建步骤。其他 Python 版本应运行同一测试确认。下列命令在本 skill 目录运行：

```sh
python3 -B -m unittest discover -s tests -v
python3 -B scripts/stage_gate.py --help
python3 -B scripts/stage_gate.py --mode dispatch --state references/examples/state.json --task references/examples/task.json --actor root
python3 -B scripts/stage_gate.py --mode execute --state references/examples/state.json --task references/examples/task.json --actor worker
python3 -B scripts/stage_gate.py --mode release --state references/examples/release-state.json --receipt references/examples/receipt.json --actor root
python3 -B scripts/stage_gate.py --mode dispatch --state references/examples/v2-state.json --task references/examples/v2-task.json --actor root
python3 -B scripts/stage_gate.py --mode execute --state references/examples/v2-state.json --task references/examples/v2-task.json --actor worker
python3 -B scripts/stage_gate.py --mode review --state references/examples/v2-release-state.json --receipt references/examples/v2-review.json --actor independent
python3 -B scripts/stage_gate.py --mode release --state references/examples/v2-release-state.json --receipt references/examples/v2-receipt.json --actor root
```

上面的 CLI 使用 v1/v2 合成样例，不是项目操作授权，样例中引用的业务原件并未随包提供。真实字段按 [gates.md](references/gates.md) 从实际授权和原件建立只读投影；不得把样例中的接受或通过标记复制成项目事实。

退出码：`0`为相应元数据条件满足；`1`为流程阻断；`2`为输入、读取或参数错误。失败结果保留原件，修正真正的缺项，不改业务规则迎合校验器。

## 安装和升级

运行包是本目录的 `SKILL.md`、`agents/`、`references/`和`scripts/`；维护资料、许可与测试保留在源码交付中。按宿主支持的 skill 安装方式选择该目录；安装前对已有同名 skill 保存副本，检查目标与版本，避免覆盖正在使用的不同版本。本包不会自行修改宿主、安装依赖、创建对话、发送消息或操作业务系统。

升级只替换已经验证的运行包。2.1仍使用 `schema_version=2`，字段约束较2.0严格；下一次必要门禁补核实际授权和审查引用，不批量迁移业务卡。运行环境重启或重新发现 skill 的要求由宿主决定。

## 数据、配置与部署边界

本项目没有业务数据库、迁移SQL、密钥、生产地址或 `.env`。状态、任务和回执都是调用方提供的JSON，样例是合成数据。业务项目的数据库结构、配置、构建及部署说明应留在业务项目中。

校验脚本只读输入、不联网，不检查原件真实性、不验证签署人身份、不强制工具权限，也不执行代码审查、产品测试、派工或部署。`allowed=true`不证明代码、UI、业务、外部联调或生产通过。真实高风险机制、独立审查和发布责任见相应规则。

本版的 73 项回归可在本目录用 `python3 -B -m unittest discover -s tests` 复现。合成样例适合验证工具安装，项目的独立审查和验收沿用项目自己的记录。

## 来源和版本

- 1.0：原四阶段和首版只读门禁；2.0：新四阶段、风险与独立审查；2.1：返工转换、授权绑定、依赖链、审查覆盖和结构化拒绝等修订。
- 本地维护资料由本项目需求和案例迭代形成，部分方法参考并改编MiniMax与Google工程实践，见第三方声明。
- 自有部分本次没有新增对外开源许可证；仓库归集授权不等于整体采用第三方许可证。复制、分发改编部分须保留其来源及原有许可。
