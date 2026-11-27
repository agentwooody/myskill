# 放行校验协议

2.1.0｜输入须从可信项目记录读取或生成临时只读投影；脚本不写状态、不联网、不执行检查和部署。v2字段补核的接续方式见[兼容说明](compatibility.md)。

## 时机与模式

| 模式 | 调用者 | 成功表示 |
| --- | --- | --- |
| dispatch | 当前总控，签新卡/返工卡之前 | 本单元的风险、依赖、权限与并行范围可放行；随后在原调度记录授权 |
| execute | 执行者首次动手、或授权/输入实质变化时 | 与唯一有效卡的ID、版本、执行者、操作、输入及写范围完全相符 |
| review | 干净上下文审查者，完整单元冻结后 | 该候选的审查独立性、必要证据和发现处置满足元数据条件 |
| release | 当前总控，目标验证后宣布交付之前 | 当前候选/目标的独立review和声明关键链、必要拒绝/持久事实证据齐备 |

不逐文件、逐工具调用或逐回复运行。相同输入与脚本指纹复用通过结果；候选、相关输入、授权或环境变化才补核。初始化不跑。v1仍只支持dispatch/execute/release；不能混用新旧状态和卡。

正式部署对应phase4的deploy卡：先核已有授权、冻结候选、独立review和目标验证计划，**不要求已有部署后证据**。完成获授权的目标验证后再用release裁定可体验/交付。低风险、未部署的本地交付可止于适用的review，不额外要求公网环境；已有线上系统发布小改仍不能省略受影响的真实入口检查。

## v2最小字段

通用标识为非空字符串，schema_version为整数2。所有输入/决定/证据只引用原件，不复制秘密或敏感数据。参考examples/v2-*.json安全样例，不能直接当项目授权。

**state**（单元级投影，活动授权须覆盖同项目可能冲突的任务）：

| 字段 | 内容 |
| --- | --- |
| project / cycle / unit / controller / status | 项目、当前轮次、完整变更单元、唯一总控、active或paused |
| risk | level=low/medium/high；basis为实际依据；signals为影响标签列表 |
| inputs | 按需含intent、solution；每个有revision、cycle、status、accepted_by、record、based_on |
| grants | 当前活动卡列表；未运行时可为空，不能漏掉真实冲突任务 |
| human_decisions | 决定列表；没有待决时为空，不为普通推进创造人类签字 |

已接受输入status=accepted，cycle为当前轮次且版本、接受者、原件非空。based_on的键和值均须为非空字符串。solution的based_on必须绑定当前intent版本；所有声明的间接依赖也须有效接受且无循环，不能只让最外层solution盖章。继承旧成果须有本轮适用性确认。调查允许依赖draft，版本绑定仍须真实非空。

signals：authorization、inventory、award、payment、migration、irreversible-data触发high下限；business-flow、shared-api、new-dependency、shared-ui、proxy-config触发medium下限。只按实际触及的责任标记，例如接入图像库不自动等于改变认证边界。脚本仅核已声明标签，不扫描代码推断风险；未知或其他重大影响由总控判断，不能为过校验删标签。

**task**：schema_version/project/cycle/unit，id/revision/phase/operation/executor/authorized_by，allowed_write_paths和based_on。实现另有verification_plan原件引用。

操作映射：clarify→1，design/investigate→2，implement→3，deploy→4。

- clarify可以归并草案；design须有效intent；investigate可在上游draft时进行，但须isolated=true、evidence_goal、stop_condition与明确写范围，原卡另外限定工具/副作用授权。
- implement：low仅须当前intent短卡；medium/high还须当前solution。所有实际依赖输入都要接受并绑定，不能通过少填based_on省略必需前置。high还须技术老师绑定当前输入的决定。
- deploy：有效输入、冻结候选、独立review与release计划/授权；task还须含candidate和target，与release计划一致；不会自己部署。
- 路径为项目内明确相对文件或目录，禁止上跳/通配符；它只核字段和父子路径重叠，实际写权限、符号链接和外部环境仍由执行工具控制。

每个grant包含task中的unit/id/revision/phase/operation/executor/allowed_write_paths/based_on，并按操作复制：implement的verification_plan；investigate的isolated/evidence_goal/stop_condition；deploy的candidate/target。execute逐项相等，不能沿用旧卡换验证计划、放宽调查停止条件或切换发布目标。原件引用指向不可变版本或内容指纹；同一路径覆盖内容不算证据未变，脚本不会读取原件代为发现。

其他单元在依赖稳定、写范围无重叠时可活动；同单元需求/方案仍在写时阻断正式实现。旧卡仍活动不能悄悄换版本或扩写范围。冻结期间implement的dispatch和execute都阻断；返工先按[任务卡](task-card.md)完成保留旧快照、登记返工、撤销旧grant及工作副本解冻，再派新卡。

**human_decisions**每项：id、kind=business/specialist/release、status=pending/resolved、blocks=[所阻断操作]、record、based_on。pending只阻断blocks内操作；resolved必须有真实原件并绑定当前适用输入。high的implement必须有kind=specialist且blocks含implement的resolved决定，绑定intent与solution，不能用旧方案老师意见。真实决定和人身份仍由总控核原件。

## 冻结review与目标交付字段

state.delivery：candidate、author、frozen=true、based_on、required_checks（非空），接受后沿原入口引用review原件。

candidate须涵盖实际代码/依赖/迁移/非敏感配置；变更后不可复用旧审查。required_checks来自本次风险和验收，可为真实视觉核对，不强制给纯样式写镜像测试。历史债务与非阻断建议不伪造成必检失败。

review原件：通用标识、candidate、based_on、reviewer、context="clean"、diff_record、requirements_record、test_results_record、checks和findings。based_on须覆盖当前intent、适用solution及delivery声明的全部输入，不能遗漏额外契约；相关输入及其依赖均须有效接受。只改delivery投影不能使旧审查自动有效。high另有specialist_record，绑定该候选风险代码的老师审查依据。reviewer不得等于author，context只是可信声明，不证明实际隔离。

覆盖与结论字段：scope=complete/partial，scope_record引用实际覆盖及未查范围，verdict=approve/approve_with_comments/request_changes/needs_specialist。complete表示本次必要审查范围完整覆盖，不表示审完整个仓库。partial或后两种结论不能接受候选；补齐缺口后由独立审查者形成当前结论，不能只改标记。脚本不测量实际阅读覆盖。

checks项为{id,result,record}；result如实保留passed/failed/skipped/not_checked，必检项只有passed且有原件才通过。findings项为{id,severity,status}且ID唯一，severity为blocker/important/question/nit/optional，status为open/resolved/rejected/waived。非open须record处置依据；blocker和待裁定question不可直接waive；open的blocker/important/question阻断，nit/optional不阻断。位置/原因/影响、处置责任人及真实复核仍按审查协议核原件。

state.release：candidate、target、authorized_by、authorization_record、requirements_record、required_journeys=[{id,steps:[必要按序步骤ID]}]，至少一条；required_checks=[必要拒绝例/持久事实ID]，无相关项可为空。不可为过校验把真实关键链裁成健康或入口页。

目标receipt：通用标识、candidate、based_on、target、via_target_entry=true、uses_real_request_shapes=true、journeys=[{id,steps:[实际完成步骤],result:"passed",record}]、checks。based_on同样覆盖当前验收和delivery声明的全部输入，不能以代码未变复用适用性不明的旧目标证据。必要步骤必须按序包含，可有额外实际步骤。字段声明不能替代实际日志、页面和持久事实；非Web系统映射真实入口与数据通路，不额外搭建代理。

## 使用

在skill目录运行（也可使用实际安装脚本绝对路径）；参数指向真实输入或本次临时投影：

```sh
python3 scripts/stage_gate.py --mode dispatch --state state.json --task task.json --actor controller-id
python3 scripts/stage_gate.py --mode execute --state state.json --task task.json --actor executor-id
python3 scripts/stage_gate.py --mode review --state state.json --receipt review.json --actor reviewer-id
python3 scripts/stage_gate.py --mode release --state state.json --receipt target-receipt.json --actor controller-id
```

退出0=元数据满足；1=流程条件阻断；2=输入/映射/读取错误。输出allowed/mode/reasons/input_digest。digest仅对小型输入、调用身份/模式及校验代码计算，不扫描业务仓库。保留在原卡或验收记录即可，不生成同义回执。

脚本不会核原件内容、真实性、权限签名或实际人类决定；也没有消息/文件工具强制隔离。不能因allowed=true声称业务、UI或生产通过。遇错补具体事实或输入，不篡改业务、已接受规则和证据刷绿。
