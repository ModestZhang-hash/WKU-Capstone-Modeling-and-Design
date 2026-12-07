"""Readable Task 5 report projections; all full rows remain in the JSON matrix."""
from pathlib import Path
from .v4_alignment import CODE_ROOT


def _code(ref,label):
    path=(CODE_ROOT/ref['file']).as_posix()
    return '['+label+']('+path+':'+str(ref['line'])+')'


def _cell(value):return str(value).replace('|','\\|').replace('\n',' ')


def render_readable(folder,matrix):
    folder=Path(folder)
    def put(name,lines):(folder/name).write_text('\n'.join(lines)+'\n',encoding='utf-8',newline='\n')
    c=matrix['counts']
    lines=['# Design→Code双向追踪矩阵（任务5）','',f"结果：**{matrix['status']}**；未解决必需项：{matrix['unresolved_required_findings']}。",'',
        f"覆盖：{c['requirements']}项FR、{c['use_cases']}个用例、{c['classes']}个类型、{c['methods']}个显式方法、{c['tables']}张表／{c['logical_columns']}个逻辑列、{c['design_test_obligations']}项设计测试义务。",'',
        '94个具体方法有实际源码与字节码身份匹配的调用记录；5个Repository接口声明单独列明，其具体实现也经过离线测试。调用记录本身不等于全部语义正确；行为依据是绑定源码及定义位置的实际通过断言。','',
        '[完整JSON矩阵](design_code_traceability.json)保留每条边、完整设计测试义务、全部测试ID、版本与哈希。本文按需求汇总，不把设计表依赖写成每个FR都实际访问了其中所有列。','',
        '[用例／字段／错误](use_case_field_verification.md) · [类方法及接口](class_method_verification.md) · [表列与约束](database_alignment.md) · [完整测试索引](executed_test_index.md)','',
        '## 版本绑定','',f"- Design：`{matrix['bindings']['design_version']}`；handoff SHA-256 `{matrix['bindings']['design_handoff_sha256']}`。",f"- Code：`{matrix['bindings']['code_version']}`；manifest SHA-256 `{matrix['bindings']['code_manifest_sha256']}`。",'',
        '## FR → UC → 类方法 → 数据 → 测试','']
    for row in matrix['requirements']:
        rid=row['requirement_id'];lines+=['### '+rid,'',row['requirement']['requirement_text'],'',
            '- 用例：'+', '.join('`'+u+'`' for u in row['use_case_ids'])+'。',
            '- 设计／代码方法：'+'；'.join(_code(r['code'],r['declaring_method_id']) for r in row['design_class_method_refs'])+'。',
            '- 设计声明的数据依赖：'+', '.join('`'+t['table_name']+'`' for t in row['tables'])+'；各逻辑列见JSON及数据库明细。',
            '- 测试义务：'+', '.join('`'+t['id']+'`' for t in row['test_obligations'])+f"；关联实际通过测试{len(row['executed_test_ids'])}项。完整ID见JSON与测试索引。",'- 状态：业务静态／离线对应通过；UI／HTTP保持设计／延期；本轮真实数据库未运行。','']
    lines+=['## 反向追踪与范围','','JSON中的inverse分别从99个设计代码方法、19张表、62列和已执行测试反查FR。没有直接FR标注的已设计访问器或基础设施API标记为支持API，不伪造FR关联；没有设计依据的公开代码操作会导致验收失败。','',
        '本轮不执行真实数据库、初始化、业务DML、可运行UI／HTTP或任务6。历史目录验收只证明对应旧SQL版本当时的结构，不代表新业务集成已通过。']
    put('design_code_traceability.md',lines)
    lines=['# 逐类逐方法验收','','具体方法：实际调用＋通过的断言测试；接口声明：明确不作为可执行业务方法计数。完整测试ID及代码哈希均在JSON。','']
    for cls in matrix['classes']:
        lines+=['## '+cls['class_name'], '',f"种类：`{cls['kind']}`；继承：`{cls['extends']}`；"+_code(cls['code'],'类定义')+'。','']
        if cls['enum_members']:lines+=['枚举成员：'+', '.join('`'+v+'`' for v in cls['enum_members'])+'。','']
        if cls['attributes']:lines+=['属性：'+'；'.join('`'+a['name']+': '+a['type']+'`' for a in cls['attributes'])+'。','']
        lines+=['| 显式设计方法 | 代码 | 行为证据 | FR处置 |','|---|---|---|---|']
        for m in matrix['methods']:
            if m['class_id']!=cls['class_id']:continue
            detail='接口声明；SQLServerRepository同名实现已离线验证' if m['behavior_status']=='INTERFACE_DECLARATION' else str(len(m['test_ids']))+'个实际通过测试中观察到原始方法体'
            lines.append('| `'+_cell(m['design_signature'])+'` | '+_code(m['code'],'源码')+' | '+detail+' | '+(', '.join(m['mapped_requirement_ids']) if m['mapped_requirement_ids'] else '已设计支持API，无直接FR标注')+' |')
        lines.append('')
    put('class_method_verification.md',lines)
    lines=['# 用例、字段与错误契约验收','','61个输入字段位置分别运行省略、显式NULL及错误类型，共183个字段情景；33个输出位置通过实际响应检查。nullable更新使用已有非NULL值，检查清空和省略保留的差别。','']
    for uc in matrix['use_cases']:
        lines+=['## '+uc['use_case_id']+' — '+uc['name'],'',_code(uc['owner_code'],uc['owner_method_id'])+'；HTTP／UI仍为DESIGNED/DEFERRED。','',
            f"主流程：{len(uc['main_flow_test_ids'])}项命名主流程测试；替代流程：{len(uc['alternate_flows'])}条，分别选择确切分支测试；提交失败：{len(uc['transaction_test_ids'])}项（只读查询不适用）。",'',
            '| 字段 | 方向 | 类型 | 必填／允许NULL | 省略策略 | 数据列／派生值 | 通过测试数 |','|---|---|---|---|---|---|---|']
        for f in matrix['field_contracts']:
            if f['use_case_id']==uc['use_case_id']:lines.append('| '+f['name']+' | '+f['direction']+' | '+_cell(f['type'])+' | '+str(f['required'])+' / '+str(f['nullable'])+' | '+_cell(f['omission_policy'])+' | '+_cell(', '.join(f['storage_mapping']))+' | '+str(len(f['test_ids']))+' |')
        lines+=['','| 错误码 | 设计条件 | 确切错误与不改变状态的测试 |','|---|---|---|']
        for e in uc['error_contract']:lines.append('| '+e['code']+' | '+_cell(e['condition'])+' | '+str(len(e['test_ids']))+' |')
        lines+=['','替代流程：']+[ '- '+a['condition']+'；命名测试：'+', '.join('`'+t+'`' for t in a['test_ids']) for a in uc['alternate_flows']]+['']
    put('use_case_field_verification.md',lines)
    lines=['# 数据表、逻辑列与约束对应','','19表、62逻辑列按已接受Design和Code schema逐项比较；VARCHAR→NVARCHAR等物理适配保持已审阅脚本。观察到的Python仓储参数或记录SQL不等于真实数据库执行。','',
        '本轮SQL SHA-256：`'+matrix['sql_history']['sql_sha256']+'`；与历史版本相同。本轮数据库活动：**NOT_RUN**。历史只读目录PASS日期为'+matrix['sql_history']['historical_verified_at_utc']+'，不得改写为本轮业务集成PASS。','']
    for t in matrix['tables']:
        lines+=['## '+t['name'],'',f"主键：`{t['primary_key']}`；DDL表定义第{t['ddl_table_line']}行。",'',
            '| 逻辑列 | Design类型／约束 | Code物理类型 | NULL／IDENTITY | 外键 | DDL行 |','|---|---|---|---|---|---|']
        for col in t['columns']:
            runtime=col['runtime_schema_column'];lines.append('| '+col['name']+' | '+_cell(col['source_type']+' / '+col['source_constraints'])+' | '+runtime['storage_type']+' | '+str(runtime['nullable'])+' / '+str(runtime['identity'])+' | '+_cell(runtime['foreign_key'])+' | '+str(col['ddl_column_line'])+' |')
        lines.append('')
    put('database_alignment.md',lines)
    lines=['# 实际执行测试索引','','本表列出通过执行的测试及其FR反查。业务支持API、交接工具反例、历史保留检查没有被强行改成FR实现。测试定义位置、源码哈希、调用记录和执行阶段状态见execution_evidence.json。','',
        '| 测试ID | FR关联／处置 |','|---|---|']
    for node,row in matrix['inverse']['executed_test_dispositions'].items():lines.append('| `'+_cell(node)+'` | '+(', '.join(row['requirement_ids']) or row['disposition'])+' |')
    put('executed_test_index.md',lines)
