# Design→Code 交接一致性修复实施计划

> **For agentic workers:** Implement each task with a fresh review gate. Do not treat a passed ID count or offline test suite as proof of complete Design→Code correspondence.

**Goal:** 让最终 Design 类图中的每个类和方法都能与 Code 中明确的类定义及方法逐项对应，并让每个 Design 用例能追溯到负责类方法、错误契约、数据表和验证证据。

**Architecture:** 保留现有 Design v3、Code r001 和数据库验收记录为不可改写的历史基线；发布针对性 Design v4，再发布使用 v4 的 Code r002。用结构化交接契约驱动提示、实现和双向校验。允许多个用例共用一个方法，但必须在设计中显式声明。

**Tech Stack:** Python 3.10–3.13、CrewAI 1.15.21、本地 Ollama、pytest、JSON/Markdown、Microsoft SQL Server。当前工作目录没有 Git 仓库；阶段检查点使用独立版本目录、文件清单和 SHA-256。

**Spec:** Instructor 文件 `C:/Users/WIN/Documents/xwechat_files/wxid_m2e2lhpa3uvp22_edac/msg/file/2026-10/AI Design Agent Inputs and Outputs(1).docx`；当前基线 `artifacts/design/20261019_coding_readiness_v3_r001/design_handoff.json`；用户后来提供的 instructor 反馈要求 Part B 用例连接到类；本计划记录具体修复决策。


**执行状态（2026-10-28）：** Task 1–5均已获用户明确接受；用户正式授权Task 6后，已完成[最终交接包r002](../../../artifacts/delivery/20261028_design_code_final_r002/README.md)。新进程739项指定离线测试通过、六条独立抽查链PASS、1258项冻结文件及新进程固定哈希只读复核PASS；等待用户最终审阅确认。任务6授权及完成收据见 `artifacts/repair/20261027_design_v4_r001/task6/`。当前真实数据库NOT_RUN，UI/HTTP及完整Test Agent不作已完成运行结论。

## 全局约束

- 不修改 `artifacts/design/20261019_coding_readiness_v3_r001`、`artifacts/code/20261019_offline_r001`、早期 Design v2 和原始 Modeling/Requirements 输入。
- v4 保留 33 个原始 FR、12 个现有 UC、19 个逻辑表及原始 17 个类的来源记录；若更改业务语义，必须有独立决策记录和前后差异。
- 新增的应用服务类属于派生设计扩展，不得伪称原始 Papyrus 类图已有该类。
- 交接中的 SQL 必须注明作者/生成方式、方言、文件哈希和与逻辑表的对应关系；Code 生成的脚本不能倒填成历史 Design v3 已产出的 SQL。
- UI 设计必须保留并列出 12 UC→11 屏幕的映射；可运行 UI 继续标为未实现，除非另行改变实现范围。
- 生成候选、作者修复、校验结果与交付物分别记来源；不能把作者修复写成模型独立生成。
- 后续 SQL Server 目录检查只在批准的环境和阶段运行；静态/离线检查不得产生数据库操作。
- 2026-10-27 用户已接受 Design v4；Task 3、4、5、6 各自需要明确的正式启动授权。一个任务的完成、技术 PASS 或用户接受其成果，都不自动授权下一任务。
- instructor 对类及方法严格对应的要求适用于后续每个任务：最终类图中的类、类型种类、成员、方法签名和相关关系必须逐项可追溯；枚举保持真实 Enum 与精确成员；不得用模块级函数或同名记录替代设计类方法。

## 逐任务授权与交付门槛

1. Task 1–2 已获授权、完成，并已获得用户对 Design v4 的正式接受。接受记录独立于冻结的 v4 发布包保存，不改写发布时的状态快照。
2. Task 3 已取得用户正式授权，授权原文和范围见 `artifacts/repair/20261027_design_v4_r001/task3/authorization.json`。该授权不包括 Task 4。
3. 每个 Task 3–6 在自检通过后，提交该任务的详细成果、差异、输入输出清单、测试及证据，等待用户审核。Task 3 完成后停在 Task 4 之前，依此类推。
4. 启动下一任务必须同时具备：用户明确接受上一任务成果，以及正式授权下一任务。若用户只确认成果而未授权推进，继续等待。
5. 对未获授权的后续任务，可在当前交付报告中说明依赖和待办，但不预先修改其实现、运行其生成工作或发布其交付物。

| 任务 | 完成后必须提交的主要成果 | 后续启动门槛 |
|---|---|---|
| Task 3 | v4 版本/哈希绑定、完整任务契约、类与方法覆盖表、生成提示原文、逐字段输入收据、反例测试和 task_3_self_check.json | 用户审核接受 Task 3，并正式授权 Task 4 |
| Task 4 | 实际代码文件、逐类逐方法对应表、生成及作者修复来源、结构与行为验证、差异清单和 task_4_self_check.json | 用户审核接受 Task 4，并正式授权 Task 5 |
| Task 5 | 双向追踪矩阵、跨交付物验收脚本、正反例及回归结果、缺口清单和 task_5_self_check.json | 用户审核接受 Task 5，并正式授权 Task 6 |
| Task 6 | 最终版本包、清单哈希、复现说明、完整最终差异摘要、最终验证和 task_6_self_check.json | 提交最终成果供用户确认，仍未验证的运行范围如实标注 |

## 每项任务交付前的 self check

自检是正式宣布任务完成的必要条件，采用文件和运行证据，不能以模型自述或数量相同代替。自检范围按本任务的实际产出确定；Task 3 检查输入契约，不能声称尚未生成的代码已经一致。

- [ ] 核对本次用户授权、任务编号、已接受 Design v4 的 handoff/manifest/class_code_contract 哈希，确认执行未越过任务边界。
- [ ] 从最终类图和完整类目录逐类、逐方法核对本任务产物；检查类名、枚举成员、属性、继承/接口关系、方法参数/默认值/返回契约及行为/错误归属。方法继承须定位声明类与接收类。
- [ ] 核对用例主/替代流程、字段必填/NULL/省略策略、精确错误码、组件接口和存储映射；不允许静默丢失设计信息或自行改变设计决定。
- [ ] 对代码阶段的实际代码使用 AST 和适用行为测试检查明确类定义及方法；禁止空实现、只为计数而增加的方法、模块级函数冒充类方法或遗漏枚举类型。
- [ ] 对本任务最可能的偏离运行反例；记录具体命令、退出码、输入版本及产物哈希。测试范围与当前数据库操作授权相符。
- [ ] 核对报告中每项完成声明的证据位置；区分已实现、已验证、未运行、延期和模型/作者来源，检查是否有无证据断言或与文件不符的描述。
- [ ] 在 task_N_self_check.json 中列出检查项、PASS/FAIL/NOT_APPLICABLE、证据路径/哈希、偏离和处置。NOT_APPLICABLE 必须解释原因，不能用来跳过本任务的必需要求。
- [ ] 自检有未解决的必需项时，继续在当前任务内修复，或如实报告未完成；完成并交付后等待用户审核与下一任务的独立授权。

## 先固定的判定标准

**设计闭环：** 每个 UC 有 `owner_class_id`、`owner_method`、输入/输出/错误代码、协作类方法、相关表和测试义务；所有引用指向 v4 实际存在的对象。v4 的可阅读类图必须与机器可读类目录一致，列出每个类的名称、属性、方法名称、参数、返回类型及关系。`UC-create-artifact` 与 `UC-categorize-artifact` 共用一方法是允许的显式例外。

**代码闭环：** v4 类图中的每个类都对应一个清晰的代码类定义（枚举、抽象类和接口分别采用明确的 `Enum`、ABC/`Protocol` 等构造）；类名、公开方法名、参数和返回契约逐项一致。例如 v4 若定义 `Artifacts`，Code 必须有明确的 `class Artifacts` 及其所列方法。不能把模块级函数、仅同名数据记录、自动生成的访问器或 `Application` 适配器计作设计类方法的实现。每个 UC 的负责方法还须通过实际行为测试；额外私有辅助函数可以存在，但必须有清楚归属。

**双向一致：** 33/33 FR、12/12 UC、19/19 表仍被覆盖；同时不存在没有设计依据的公开代码操作或没有代码处置的设计操作。精确错误码、必填/NULL/省略、事务和字段名称均进入自动校验。

**交付真实性：** 报告区分 `DESIGNED`、`CODED`、`OFFLINE_VERIFIED`、`DB_VERIFIED`、`DEFERRED`，不得将某一层的 PASS 写成全链路 PASS。

建议的负责方法以现有 Code facade 命名为起点，最终由 v4 Design 审核确认：

| 用例 | `CL-traceabilityapplicationservice` 负责方法 |
|---|---|
| `UC-create-artifact`、`UC-categorize-artifact` | `create_artifact`（显式共用） |
| `UC-manage-traceability-links` | `create_traceability_link` |
| `UC-validate-trace-links` | `validate_trace_link` |
| `UC-associate-stakeholders` | `associate_stakeholders` |
| `UC-add-trace-evidence` | `add_trace_evidence` |
| `UC-manage-artifact-versions` | `create_artifact_version` |
| `UC-define-traceability-rules` | `create_traceability_rule` |
| `UC-create-stakeholder` | `create_stakeholder` |
| `UC-query-stakeholders` | `query_stakeholders` |
| `UC-update-stakeholder` | `update_stakeholder` |
| `UC-modify-trace-evidence` | `modify_trace_evidence`；协作 `CL-traceevidence.applyEdit` |

## 文件与职责

| 文件或新版本目录 | 职责 |
|---|---|
| `src/traceability_crew/design/v4_contracts.py`、`v4_prompts.py`、`v4_runner.py` | 构造并记录针对性的 v4 Design Agent 修订与来源 |
| `src/traceability_crew/design/v4_validation.py`、`v4_delivery.py` | 验收并发布类方法归属、错误目录、类图、SQL 和清单 |
| `src/traceability_crew/coding/handoff_contract.py` | 读取 v4，形成唯一的规范化 UC→类方法→代码目标映射 |
| `src/traceability_crew/coding/contracts.py`、`prompts.py`、`runner.py` | 从 v4 验证任务及生成提示；保留逐字段输入投影收据 |
| `src/traceability_crew/coding/validation.py`、`delivery.py` | 检查 AST、行为证据、双向矩阵和交付状态 |
| `src/traceability_crew/coding/infrastructure.py` 及新 Code 应用包 | 实现一致的错误码，以及 v4 最终类图中的全部代码类和方法 |
| `tests/design/test_v4_contracts.py`、`tests/coding/test_handoff_contract.py`、`tests/coding/test_prompt_projection.py`、`tests/coding/test_design_code_alignment.py` | 对缺失映射、字段丢失、错误码偏差和虚假 PASS 做反例验证 |
| `artifacts/design/<new-v4-run>`、`artifacts/code/<new-r002-run>` | 新的冻结交付版本，含原始响应、清单和矩阵 |

### Task 1：冻结基线并列出逐项差异

**产出：** `docs/design-code-baseline-diff.md` 与机器可读 `artifacts/repair/<run>/baseline_inventory.json`。记录 v3 与 Code r001 的 SHA-256、33/12/17/19 数量、全部 57 个当前设计类方法，以及现有 SQL/LocalDB 证据的版本来源。

- [x] 只读核对 v3 Design manifest、Code manifest 和 Code 报告引用的 Design 哈希；任一不匹配即停止使用该基线。
- [x] 对每个 UC 列出服务操作、目前缺少的类方法归属、代码函数、别名、错误码及 UI 状态；对当前类图中的每个类和方法列出代码定义或缺口，区分枚举/抽象/接口与普通类。
- [x] 记录 Design v2 有 SQLite SQL、Design v3 `database.sql=null`、Code r001 有 SQL Server DDL 的版本差异；不要合并为一份“Design SQL”。
- [x] 检查报告的每项结论能定位到冻结文件及行/JSON 路径；清单哈希复算全部通过。

### Task 2：形成可执行的 Design v4 交接契约

**前置：** Task 1 差异清单。**产出：** v4 JSON schema/契约、Design Agent 原始修订记录、设计决策日志。

- [x] 为 `CMP-APP` 增加明确的派生类设计 `CL-traceabilityapplicationservice`；在类图中列出 11 个负责方法以及它与领域类、仓储接口的关系。保留旧 17 类的原始来源，不改写历史输入。这个新类及其方法已随 Design v4 获用户接受。
- [x] 对 12 个 UC 增加 `owner_class_id`、`owner_method` 和必要的 `collaborator_methods`。创建/分类共用入口需有同一 `shared_operation_id`；其余每个 UC 均有可定位的负责方法。
- [x] 把现有服务名称中的空格、CamelCase、Python snake_case 关系写成显式 alias；设计逻辑名与代码标识符分别存放，不能靠字符串猜测。
- [x] 把所有 UC 的错误条件标准化为机器可读的 `condition → code → message/HTTP disposition`；其中创建 Artifact 缺必填项为 `MISSING_INPUT`、无效创建者为 `INVALID_CREATOR`，除非 v4 明确批准不同设计决定。
- [x] 明确 `TraceEvidence.applyEdit` 的调用契约及它与应用服务事务的责任边界；逐项审查原 17 类、57 个方法。v4 最终类图保留的方法必须可由 Code 中同名类方法实现；若某方法不应成为代码 API，须在 v4 发布前修订设计并说明原因，交给用户审阅，不能留待 Code 阶段临时决定。
- [x] 复核导师五类输出：数据描述、详细用例、组件关系、19 表及约束和 SQL、UI；发布与 SQL Server 目标一致的 Design SQL 文件或明确的经批准替代交付决策。若采用已有 Code DDL 为候选，须独立审查并标明其原始来源。
- [x] 增加 Design 反例校验：删除 owner 类、改错方法名、缺协作方法、错误目录不一致、SQL 哈希不符时均 FAIL。
- [x] 生成完整 Design v4 交付包、更新类图和用例关联视图、发布 manifest；v3 原件仍可按原哈希复核。
- [x] 输出 `class_code_contract.json`：每行至少有 `class_id`、`class_name`、`kind`、`method_name`、`parameters`、`return_type`、`planned_module`、`planned_code_class`、`planned_code_method`、`use_case_ids`；Code 目标必须与最终类图逐项同名同契约。设计阶段只规划目标，不生成代码。

**通过门槛：** 12/12 UC 均指向 v4 类方法；11 个独特负责方法均存在；v4 最终类图的全部类、属性和方法与机器可读目录一致，且每项均有同名代码目标；全部设计字段和错误可机器解析；Design v4 校验 PASS 且旧输入哈希未变。此门槛已通过，Design v4 已获用户接受；Task 3 已单独授权并完成输入准备。

### Task 3：修复 Code Agent 的输入投影与任务契约

**前置：** 用户已接受的冻结 Design v4，**以及用户对 Task 3 的正式启动授权**。**产出：** 后续 Code r002 的输入准备文件 `design_verification.json`、`task_contracts.json`、`prompt_input_manifest.json` 和生成提示；本任务不启动产品代码生成。

- [x] 更新版本固定值与 Design 哈希；拒绝把 v3 的任务/缓存/候选复用到 v4 运行目录。
- [x] `handoff_contract.py` 从 v4 读取 UC、负责类方法、完整类图/类方法目录、`class_code_contract.json`、领域协作、字段策略、主/替代流程、前后条件、错误、表/约束、UI 和 SQL 来源；生成规范化映射。
- [x] 保留分模块、限长提示，但每个任务必须收到相关类的完整定义、方法签名与所属 UC 契约。逐字段收据记录 `Design JSON path → task/prompt section`；缺少任何负责类或方法时在调用模型前 FAIL。
- [x] `contracts.py` 的 `UC_FUNCTIONS`、`SERVICE_MAP` 等人工映射只能是 v4 映射的实现投影，并被机器比较；不得自行覆盖设计中的类方法/错误码决定。
- [x] 加入反例测试：从提示移除类方法、替代流程、错误代码或必填/NULL 规则时，预生成校验 FAIL；改动 Design 哈希时拒绝启动。

**通过门槛：** 12/12 UC、全部相关设计类方法及字段/错误均有输入收据；任一缺失不会调用模型；所有提示和收据保留原文与哈希。

**交付与暂停：** 完成本任务 self check，提交完整输入/提示/契约与验证证据。用户审核接受并正式授权 Task 4 前，不执行 Task 4。

### Task 4：按差异修复 Code r002，不重新发明已一致部分

**前置：** Task 3 通过并获用户审核接受，且用户正式授权 Task 4。**产出：** 新版本应用源、作者修复记录、类/方法对应表。

- [x] 让公开应用入口以 v4 的确切类名实现 `CL-traceabilityapplicationservice` 的 11 个方法；需要兼容旧 `Application` 调用方时另设有记录的别名/适配器，适配器不计作 v4 类方法。
- [x] 为 v4 最终类图中的每个类写清晰的代码类定义，为其每个公开方法提供同名、同参数、同返回契约的实现；包括 `TraceEvidence.applyEdit`。模块级函数可作为内部帮助，但不能代替类方法；设计类方法不能在 Code 阶段被单方面取消。
- [x] 统一业务错误与 Design v4；尤其修复 `createArtifact` 的 `MISSING_INPUT`、`INVALID_CREATOR` 例子，确保通用 `require_fields` 和引用检查不再改写用例错误契约。
- [x] 只调整受影响的模块与测试；33 FR、12 UC、19 表、逻辑字段和已通过的数据库语义作为回归基线。模型候选、标准化、作者修复分别留痕。
- [x] UI 仍为设计规格时，在交付矩阵标 `DESIGNED/DEFERRED`；HTTP path 无实际路由时不得标 `CODED`。

**通过门槛：** v4 最终类图中的每个类及每个公开方法均在代码 AST 中有同名定义和一致签名；12/12 UC 负责方法存在且有实际调用/行为证据；错误代码通过离线行为测试；无用模块级函数冒充类方法的情况。

**交付与暂停：** 完成本任务 self check，提交实际代码、类方法对应表和验证结果。用户审核接受并正式授权 Task 5 前，不执行 Task 5。

### Task 5：增加跨交付物的强制验收

**前置：** Task 4 成果获用户审核接受，且用户正式授权 Task 5。**产出：** `design_code_traceability.json` 与便于导师审阅的 `.md`，以及可重跑验证脚本。

- [x] 双向遍历 `FR → UC → Design owner class.method → Code class.method → DB table/column → Design test obligation → executed test`；每条记录含 Design/Code 版本和文件哈希、代码定义行与状态。
- [x] 对 12 UC 验证参数、返回字段、正常/替代流程、错误码、缺省/NULL、事务边界；对 v4 最终类图的每个类、属性与方法验证代码类定义、签名及行为；对 19 表验证逻辑字段和约束。
- [x] 写负例：删除一个方法、让一个 UC 指向不存在类、改 `MISSING_INPUT` 为 `INVALID_INPUT`、删一个提示输入字段、用旧 Design 哈希或替换 SQL 时，整体验收均 FAIL。
- [x] 重跑现有 `tests/design/test_v3_contracts.py`（仅验证旧基线保留）、新增 v4 Design 测试、新增交接测试及既有 Code 离线测试。pytest 临时目录显式置于工作区；报告记录命令、退出码、通过数与环境。
- [x] 如 v4 SQL 字节或语义变化，重新执行其静态 SQL 对照及经批准的只读 SQL Server catalog 校验；旧 LocalDB PASS 不能替代新脚本验收。若 SQL 未变，引用原验收并验证哈希相同。

**本轮证据：** 新增7个独立验收工具及4个测试文件，保留旧23个Code Agent源文件；94个具体方法有源码/方法体身份匹配的执行及断言证据，5个Repository接口声明单列。独立审阅发现的Evidence时钟情景和测试源码执行前后绑定两项Important均经RED→GREEN修复；最终724 passed /26 warnings，84.19s。SQL字节不变，引用2026-10-20只读catalog验收；当前DB NOT_RUN。详见任务5包内自检、独立审阅处置及执行收据。Task 6保持未授权。

**通过门槛：** 任一未映射类、缺失/签名不符的方法、未批准别名、错误码差异或测试失败均阻止交付；状态报告不得把离线 PASS 写成 UI/HTTP/真实数据库集成已完成。

**交付与暂停：** 完成本任务 self check，提交全部追踪矩阵、测试和缺口处置。用户审核接受并正式授权 Task 6 前，不执行 Task 6。

**建议执行命令（新增测试文件就位后，从项目根目录运行）：**

```powershell
& .\.venv\Scripts\python.exe -m pytest tests/design/test_v4_contracts.py tests/design/test_v3_contracts.py -q --basetemp=artifacts/repair/20261027_handoff_fix/pytest_design
& .\.venv\Scripts\python.exe -m pytest tests/coding/test_handoff_contract.py tests/coding/test_prompt_projection.py tests/coding/test_design_code_alignment.py -q --basetemp=artifacts/repair/20261027_handoff_fix/pytest_handoff
& .\.venv\Scripts\python.exe -m pytest tests/coding/test_generated_app.py tests/coding/test_generated_storage.py tests/coding/test_sqlserver_static.py tests/coding/test_identifier_contracts.py tests/coding/test_pipeline_safety.py -q --basetemp=artifacts/repair/20261027_handoff_fix/pytest_code
```

验收脚本须先复核对应 Design/Code manifest 哈希，再生成矩阵；测试退出码为 0 只证明各自测试范围通过，还须检查矩阵中未解决项为 0。若测试运行环境无法创建默认临时目录，使用上述工作区 `--basetemp`，不将环境错误记作业务失败。

### Task 6：发布、审阅和可复现交接

**前置：** Task 5 通过并获用户审核接受，且用户正式授权 Task 6。**产出：** Design v4、Code r002、差异摘要、双向矩阵、复现说明和两个版本的独立 manifest。

- [x] 发布新版本，不覆写 v3/r001；在交付首页写明采用的 Design 哈希、Code 哈希、SQL 来源、测试范围、未完成 UI/HTTP/Test Agent 项目。
- [x] 在一页摘要中列出“原始 33/12/19 保留；新增/改变的类和方法；错误码修复；SQL 版本与验收；剩余明确延期项”。
- [x] 独立审阅三条样本：Artifact 创建、Stakeholder 管理、Evidence 修改，沿矩阵从导师要求追到实际代码和测试；再随机抽查其余 UC。
- [x] 用干净进程重新核验 manifest、输入收据、AST/行为测试与报告；只有全链路检查 PASS 才标记“Design→Code 对应已验收”。
- [x] 完成 Task 6 self check，提交完整最终交付物和详细证据供用户正式确认。

**任务6最终证据：** Design129、Code594、Task3 252、Task5 81项独立清单条目原样保留，外层清单1258项；最终manifest SHA-256 `803ea7db086201ea0120f2a8701c13b1f196911f8080a0f2187f21c8233fdf68`。739 passed /26 warnings /85.79s；三条指定链路及固定种子随机抽取Categorize Artifact、Associate Stakeholders、Validate Trace Links独立审阅通过，并补充Stakeholder query/update管理检查。沿革稳定ID匹配、重复审阅计数及授权字节复制等发布路径问题均经失败后转为通过的回归修复；最终冻结和单独新进程只读复算PASS。技术结论限于静态及指定离线业务范围；用户最终接受为PENDING。

## 风险与处理

1. **把组件冒充类。** 在 v4 类目录和类图中正式定义负责类，再映射 Code；`CMP-APP` 仅作为架构来源。
2. **复用旧生成物造成假一致。** 版本、哈希、任务契约和运行目录全部绑定；不允许跨版本静默复用。
3. **只为通过计数而增加空方法。** 类方法须由行为测试证明被实际调用或产生设计规定的状态/返回结果。
4. **SQL 归属再次混淆。** 逐文件写明 Design/Code/SQL Agent 的来源与版本；验收记录对应精确脚本哈希。
5. **用例与方法非一对一。** 允许经设计批准的共用方法，但矩阵仍须逐 UC 列出其输入、行为和错误测试。

## 本计划的建议决策

- 选择“**针对性 Design v4 + Code r002**”；不采用单纯 Code 修补，也不重做全部 Design。
- 用新增的应用服务设计类负责用例入口，用领域类方法承载其设计中已经声明的内部行为。
- 将 instructor 五类输出视为 Design 交付清单，同时新增严格的 Design→Code 机器可读交接契约与双向验收。
- Task 1–5均已完成并获用户接受；Task 6已单独授权、完成并通过最终自检，完整交接包已提交，等待用户最终审阅确认。不存在自动扩大到数据库集成、部署或新功能的授权。
