---
name: controlled-software-delivery
description: Use when coordinating a complex software project or an existing controlled delivery workflow, including requirements, architecture, implementation, independent review, rework, release, or handoff. Also use for a bounded change inside such a project. Not for unrelated conversation or an isolated coding task without delivery coordination.
---

# 受控软件交付

版本：2.1.0。以项目质量、总耗时和可控程度判断流程是否必要。默认一个连续主执行过程，按需独立审查；阶段表示责任与产出，不要求固定窗口。

## 定位与加载

先核真实项目/源码、现行调度、当前卡、轮次、工作单元及授权。只初始化时核最少元数据并待命。**在途项目先读[兼容与接续](references/compatibility.md)**：安装不迁移进度，不把旧阶段编号解释成新阶段。

首次实际工作读[工作流](references/workflow.md)，后续只补当前卡和变化输入。不要递归加载所有引用。

| 本次动作 | 按需读取 |
| --- | --- |
| 定范围、选流程深度、分配责任、判断人的介入 | [工作流](references/workflow.md) |
| 签发、接收、返工、交付说明或交接 | [任务卡与交接](references/task-card.md) |
| 标准能力或新增/替换依赖的工程决定 | [成熟能力复用](references/reuse.md) |
| 自检、代表样板、独立review、验收或发布 | [审查与质量](references/review-and-quality.md) |
| 真正派工、首次执行、冻结审查或目标交付裁定 | [放行校验协议](references/gates.md)；运行`python3 scripts/stage_gate.py` |

## 执行约束

- 先确定当前单元的需求与必要契约，再正式实现。获授权的有界调查可提前；未确认业务不得靠实现补定。不同单元只有依赖稳定、写范围不冲突时才可并行。
- 依据影响分级；低风险用短卡，中风险用增量方案，高风险落实技术老师决定。输入变化只让受影响结论失效，不重启项目。
- 每条完整规则只在上表相应参考内维护。沿用项目已有权威和报告，不建立第二份可编辑调度账。
- 代码作者不能兼任该变更的独立审查者。完整闭环冻结后集中review，开发中及时快检；代表样板和真实纵向链按风险提前，正式候选才做发布检查。
- 已授权范围内连续执行；人的介入条件见工作流，既有授权不重复申请。skill不自行创建窗口、发跨对话消息、安装项目依赖、改模型或部署。

校验器只读可信元数据与证据引用，使用Python标准库；不能证明身份、语义、UI符合度或公网真实性，也没有接入工具权限强制层。工程判断仍须核原件。缺项精确反馈；未变化不重复报告和轮询。
