# Design v3 → Code r001 基线核对

核对日期：2026-10-27。此文件只记录原交付物事实；v4 尚待用户确认，Code r002 未生成。

Design v3 SHA-256：`5b6ff6c5dac96d8f4b9d0a1e7510d7a53906e8ed36b51eb9da1941d836601762`。两个清单共 507 个文件、7 个原始输入均已核对；未访问数据库。

## 类与方法逐项差异

| 设计类 | 类型 | 设计方法数 | Code 同名类 | 同名方法直接匹配数 |
|---|---|---:|---|---:|
| ArtifactType | enum | 0 | 无 | 0 |
| TraceLinkKind | enum | 0 | 无 | 0 |
| TraceStatus | enum | 0 | 无 | 0 |
| StructuredTimestamp | class | 6 | 无 | 0 |
| Stakeholder | class | 11 | 无 | 0 |
| Artifact | class | 7 | 无 | 0 |
| Version | class | 5 | 无 | 0 |
| TraceabilityLink | class | 7 | 无 | 0 |
| TraceEvidence | class | 4 | 无 | 0 |
| TraceabilityRule | class | 1 | 有 | 1 |
| RequirementArtifact | class | 3 | 有 | 0 |
| ModelArtifact | class | 3 | 有 | 0 |
| CodeArtifact | class | 2 | 有 | 0 |
| TestArtifact | class | 2 | 有 | 0 |
| HardwareArtifact | class | 3 | 有 | 0 |
| DocumentArtifact | class | 2 | 有 | 0 |
| ArtifactFactory | class | 1 | 有 | 1 |

## 原 57 个方法逐项定位

构造方法的旧名称是语言中立表示；这里按原名称核对，不把 Python `__init__` 自动当作已满足。

| 类 | 设计方法 | Code 直接定位 |
|---|---|---|
| StructuredTimestamp | new | 缺少同名类方法 |
| StructuredTimestamp | getYear | 缺少同名类方法 |
| StructuredTimestamp | getMonth | 缺少同名类方法 |
| StructuredTimestamp | getDay | 缺少同名类方法 |
| StructuredTimestamp | getHour | 缺少同名类方法 |
| StructuredTimestamp | getMinute | 缺少同名类方法 |
| Stakeholder | Stakeholder | 缺少同名类方法 |
| Stakeholder | getName | 缺少同名类方法 |
| Stakeholder | setName | 缺少同名类方法 |
| Stakeholder | getTitle | 缺少同名类方法 |
| Stakeholder | setTitle | 缺少同名类方法 |
| Stakeholder | getRole | 缺少同名类方法 |
| Stakeholder | setRole | 缺少同名类方法 |
| Stakeholder | getAffiliation | 缺少同名类方法 |
| Stakeholder | setAffiliation | 缺少同名类方法 |
| Stakeholder | getContactId | 缺少同名类方法 |
| Stakeholder | setContactId | 缺少同名类方法 |
| Artifact | Artifact | 缺少同名类方法 |
| Artifact | getName | 缺少同名类方法 |
| Artifact | setName | 缺少同名类方法 |
| Artifact | getLocationURI | 缺少同名类方法 |
| Artifact | setLocationURI | 缺少同名类方法 |
| Artifact | getDescription | 缺少同名类方法 |
| Artifact | setDescription | 缺少同名类方法 |
| Version | Version | 缺少同名类方法 |
| Version | getVersionId | 缺少同名类方法 |
| Version | setVersionId | 缺少同名类方法 |
| Version | getChangeComment | 缺少同名类方法 |
| Version | setChangeComment | 缺少同名类方法 |
| TraceabilityLink | TraceabilityLink | 缺少同名类方法 |
| TraceabilityLink | getLinkId | 缺少同名类方法 |
| TraceabilityLink | setLinkId | 缺少同名类方法 |
| TraceabilityLink | getKind | 缺少同名类方法 |
| TraceabilityLink | setKind | 缺少同名类方法 |
| TraceabilityLink | getStatus | 缺少同名类方法 |
| TraceabilityLink | setStatus | 缺少同名类方法 |
| TraceEvidence | getEvidenceId | 缺少同名类方法 |
| TraceEvidence | getRationale | 缺少同名类方法 |
| TraceEvidence | getNotes | 缺少同名类方法 |
| TraceEvidence | applyEdit | 缺少同名类方法 |
| TraceabilityRule | isLinkValid | artifacts/code/20261019_offline_r001/application/traceability_app/rule_policy.py:25 |
| RequirementArtifact | RequirementArtifact | 缺少同名类方法 |
| RequirementArtifact | getPriority | 缺少同名类方法 |
| RequirementArtifact | setPriority | 缺少同名类方法 |
| ModelArtifact | ModelArtifact | 缺少同名类方法 |
| ModelArtifact | getModelingTool | 缺少同名类方法 |
| ModelArtifact | setModelingTool | 缺少同名类方法 |
| CodeArtifact | setLanguage | 缺少同名类方法 |
| CodeArtifact | getLanguage | 缺少同名类方法 |
| TestArtifact | setTestType | 缺少同名类方法 |
| TestArtifact | getTestType | 缺少同名类方法 |
| HardwareArtifact | setPartNumber | 缺少同名类方法 |
| HardwareArtifact | setName | 缺少同名类方法 |
| HardwareArtifact | getName | 缺少同名类方法 |
| DocumentArtifact | setFileFormat | 缺少同名类方法 |
| DocumentArtifact | getFileFormat | 缺少同名类方法 |
| ArtifactFactory | create | artifacts/code/20261019_offline_r001/application/traceability_app/artifact_policy.py:69 |

## 用例入口

所有 12 个用例的 v3 owner_class_id/owner_method 均未定义；Code 使用 11 个独特模块级操作，由 Application 转发。

| UC | Design 服务名 | Code 位置 |
|---|---|---|
| UC-create-artifact | createArtifact | application/traceability_app/artifacts.py:16 |
| UC-categorize-artifact | createArtifact | application/traceability_app/artifacts.py:16 |
| UC-manage-traceability-links | CreateTraceabilityLink | application/traceability_app/links.py:9 |
| UC-validate-trace-links | validateTraceLink | application/traceability_app/links.py:30 |
| UC-associate-stakeholders | Associate Stakeholders | application/traceability_app/stakeholders.py:95 |
| UC-add-trace-evidence | addTraceEvidence | application/traceability_app/evidence.py:12 |
| UC-manage-artifact-versions | Create Artifact Version | application/traceability_app/artifacts.py:87 |
| UC-define-traceability-rules | createTraceabilityRule | application/traceability_app/rules.py:8 |
| UC-create-stakeholder | createStakeholder | application/traceability_app/stakeholders.py:28 |
| UC-query-stakeholders | queryStakeholders | application/traceability_app/stakeholders.py:51 |
| UC-update-stakeholder | updateStakeholder | application/traceability_app/stakeholders.py:68 |
| UC-modify-trace-evidence | modifyTraceEvidence | application/traceability_app/evidence.py:48 |

## 代码中额外类

`Application`, `VersionDraft`, `ArtifactDraft`, `GenericArtifact`, `DomainError`, `Repository`, `SQLServerConfig`, `SQLServerRepository`。v4 会把必要产品/支持类型纳入最终类模型，Draft 重复表示在未来 Code 阶段由对应的正式领域类替代。

## 已一致的范围

33 FR ID/文本、12 UC ID、19 表及 62 逻辑列、25 外键在先前逐项审计中一致；本轮重新核对冻结清单、ID集合及 SQL pin。测试通过仍不能证明类 API 一致。

## 错误契约具体差异

创建 Artifact：Design 要求缺必填项 `MISSING_INPUT`、创建者未知 `INVALID_CREATOR`；Code r001 的 `common.require_fields` 与 `artifacts.createArtifact` 分别使用 `INVALID_INPUT`、`INVALID_REFERENCE`。v4 会标准化用例错误目录；Code 修复属于后续授权阶段。

## SQL 与 UI 版本边界

Design v2 含 SQLite SQL（9773 字符，另有 MySQL 投影视图）；Code 实际引用的 Design v3 的 database.sql 为 null，DEFERRED_TO_CODE_AGENT。Code r001 有 SQL Server DDL，哈希 `addaabc88e4efa715869b772a2b500561b2993f264c5c32d0f3930ff45fe3585`。因此不能把 Code SQL 写成历史 Design v3 已产出 SQL。

已有后续 LocalDB 只读目录验收属于历史证据，本轮不执行或访问数据库。11 个 UI 屏幕是 Design 规格；当前没有可运行 UI/HTTP 实现交付。

机器可读证据：`artifacts/repair/20261027_design_v4_r001/baseline_inventory.json`。
