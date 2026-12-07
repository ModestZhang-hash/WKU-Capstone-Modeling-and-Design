"""Render complete Design v4 views from one catalog; no business implementation."""
from __future__ import annotations

import html
import json
from pathlib import Path
import textwrap

from .v4_contracts import class_code_contract
from .v4_schema import handoff_schema
from .v3_delivery import _component_svg, _usecase_svg, _er_svg, _wireframe_svg


def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


def _write(path,text):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(text.rstrip()+"\n",encoding="utf-8")


def _table(headers,rows):
    def cell(x): return str(x).replace("|","\\|").replace("\n","<br>")
    return "\n".join(["| "+" | ".join(headers)+" |","| "+" | ".join("---" for _ in headers)+" |"]+
        ["| "+" | ".join(cell(x) for x in r)+" |" for r in rows])+"\n"


def _class_svg(c):
    esc=html.escape
    rows=[("head",f"{c['name']}  <<{c['kind']}{', abstract' if c['abstract'] else ''}>>"),
          ("sub",c["id"]+" | "+c["planned_module"])]
    if c["extends"]: rows.append(("sub","extends "+c["extends"]))
    rows.append(("section","ATTRIBUTES / ENUM VALUES"))
    for a in c["attributes"]: rows += [("body",line) for line in textwrap.wrap("- "+a["name"]+": "+a["type"],112)]
    for lit in c.get("enum_literals",[]): rows.append(("body",lit))
    if not c["attributes"] and not c.get("enum_literals"): rows.append(("sub","No own attributes; inherited fields follow the declared base."))
    rows.append(("section","EXPLICIT METHODS"))
    for m in c["methods"]:
        rows += [("body",line) for line in textwrap.wrap("+ "+m["python_signature"]+" ["+m["kind"]+"]",112,subsequent_indent="    ")]
    if not c["methods"]: rows.append(("sub","Enum members only; no additional public methods."))
    height=28+len(rows)*23
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="{height}" viewBox="0 0 1120 {height}">',
        '<rect x="1" y="1" width="1118" height="'+str(height-2)+'" rx="10" fill="#ffffff" stroke="#889ab6"/>',
        '<style>text{font-family:Consolas,monospace;font-size:13px;fill:#14253d}.head{font-size:19px;font-weight:700}.sub{fill:#52667d}.section{font-weight:700;fill:#165b85}</style>',
        '<desc>'+esc("\n".join(m["python_signature"] for m in c["methods"]))+'</desc>']
    for i,(kind,line) in enumerate(rows):
        parts.append(f'<text x="22" y="{30+i*23}" class="{kind}">{esc(line)}</text>')
    return "\n".join(parts+["</svg>"])


def _overview(package):
    classes=package["classes"]; width=1260; height=120+((len(classes)+2)//3)*115
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#f3f6fb"/>',
        '<style>text{font-family:Arial,sans-serif;fill:#14253d}.title{font-size:24px;font-weight:700}.name{font-size:17px;font-weight:700}.meta{font-size:13px;fill:#52667d}</style>',
        '<text x="24" y="38" class="title">Design v4 — 23 explicit code-facing class definitions</text>',
        '<text x="24" y="65" class="meta">17 source types + GenericArtifact + application service + 4 infrastructure types. Full fields/methods in each linked panel.</text>']
    for i,c in enumerate(classes):
        x=24+(i%3)*412;y=90+(i//3)*115
        parts += [f'<a href="{c["id"]}.svg"><rect x="{x}" y="{y}" width="390" height="95" rx="8" fill="white" stroke="#9badc5"/>',
            f'<text x="{x+14}" y="{y+27}" class="name">{html.escape(c["name"])}</text>',
            f'<text x="{x+14}" y="{y+49}" class="meta">{html.escape(c["kind"])} | {len(c["attributes"])} own fields | {len(c["methods"])} explicit methods</text>',
            f'<text x="{x+14}" y="{y+72}" class="meta">{html.escape("extends "+c["extends"] if c["extends"] else c["layer"])}</text></a>']
    return "\n".join(parts+["</svg>"])


def _plantuml(package):
    lines=["@startuml","skinparam classAttributeIconSize 0","hide empty members"]
    for c in package["classes"]:
        kind="enum" if c["kind"]=="enum" else "interface" if c["kind"]=="protocol" else "abstract class" if c["abstract"] else "class"
        lines.append(f'{kind} {c["name"]} {{')
        lines += ["  "+v for v in c.get("enum_literals",[])]
        lines += ["  -"+a["name"]+": "+a["type"] for a in c["attributes"]]
        lines += ["  +"+m["python_signature"] for m in c["methods"]]
        lines.append("}")
    for r in package["class_relationships"]:
        arrow="--|>" if r["relation_type"]=="inheritance" else "..>" if r["relation_type"]=="dependency" else "-->"
        left=r['source']+(' "'+r['source_multiplicity']+'"' if r.get('source_multiplicity') else '')
        right=('"'+r['target_multiplicity']+'" ' if r.get('target_multiplicity') else '')+r['target']
        lines.append(left+" "+arrow+" "+right+(" : "+str(r["label"]) if r.get("label") else ""))
    return "\n".join(lines+["@enduml"])


def _relationships_svg(package):
    relations=package['class_relationships']; height=95+len(relations)*76
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1260" height="{height}" viewBox="0 0 1260 {height}">',
        '<rect width="100%" height="100%" fill="#f3f6fb"/><defs><marker id="arrow" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M1 1 L9 5 L1 9" fill="none" stroke="#345b80"/></marker></defs>',
        '<style>text{font:14px Consolas,monospace;fill:#19314b}.title{font:700 22px Arial}.label{font:12px Arial;fill:#536b83}</style>',
        '<text x="22" y="34" class="title">UML relationships — source associations, inheritance and UC collaboration</text>',
        '<text x="22" y="61" class="label">Full attributes and explicit method signatures are in the linked class panels. Derived relationships retain their basis in JSON.</text>']
    for i,r in enumerate(relations):
        y=95+i*76; label=r['relation_type']+(' / '+r['label'] if r.get('label') else '')
        srcmult=r.get('source_multiplicity','');tgtmult=r.get('target_multiplicity','')
        parts += [f'<rect x="24" y="{y}" width="355" height="45" rx="5" fill="white" stroke="#a8b7ca"/>',
            f'<rect x="867" y="{y}" width="355" height="45" rx="5" fill="white" stroke="#a8b7ca"/>',
            f'<text x="37" y="{y+28}">{html.escape(r["source"])}</text><text x="880" y="{y+28}">{html.escape(r["target"])}</text>',
            f'<path d="M382 {y+25} H862" fill="none" stroke="#345b80" marker-end="url(#arrow)"'+(' stroke-dasharray="6 4"' if r['relation_type']=='dependency' else '')+'/>',
            f'<text x="450" y="{y+13}" class="label">{html.escape(label)}</text>',
            f'<text x="388" y="{y+43}" class="label">{html.escape(srcmult)}</text><text x="830" y="{y+43}" class="label">{html.escape(tgtmult)}</text>']
    return '\n'.join(parts+['</svg>'])


def render_package(package,outdir):
    out=Path(outdir); out.mkdir(parents=True,exist_ok=True)
    write_json(out/'design_handoff.json',package)
    write_json(out/'design_handoff.schema.json',handoff_schema())
    contract=class_code_contract(package)
    write_json(out/'class_code_contract.json',contract)
    matrix=[{k:u[k] for k in ("id","name","owner_class_id","owner_method","shared_operation_id","collaborator_methods")} for u in package['use_cases']]
    write_json(out/'use_case_class_matrix.json',matrix)
    write_json(out/'error_catalog.json',{u['id']:u['error_contract'] for u in package['use_cases']})
    write_json(out/'design_decisions.json',package['v4_decisions'])
    write_json(out/'domain_storage_mapping.json',package['domain_storage_mapping'])
    write_json(out/'data_dictionary.json',package['data_dictionary'])
    write_json(out/'ui_specifications.json',package['ui'])
    _write(out/'sql/schema.sql',package['database']['sql'])
    # Preserve adopted script bytes exactly, including its original final newline.
    (out/'sql/schema.sql').write_bytes(package['database']['sql'].encode())
    _write(out/'diagrams/class_diagram.puml',_plantuml(package))
    _write(out/'diagrams/class_diagram.svg',_overview(package))
    _write(out/'diagrams/class_relationships.svg',_relationships_svg(package))
    for c in package['classes']: _write(out/'diagrams'/f"{c['id']}.svg",_class_svg(c))
    for name,svg in (("components",_component_svg(package)),("use_cases",_usecase_svg(package)),("er",_er_svg(package['database']['tables']))):
        _write(out/'diagrams'/f'{name}.svg',svg)
    for s in package['ui']['screens']: _write(out/'diagrams'/f"{s['id']}.svg",_wireframe_svg(s))
    _write(out/'use_case_class_matrix.md',"# 用例与负责类方法\n\n全部负责方法属于 `TraceabilityApplicationService`。这是 Design 目标，Code r002 尚未生成。\n\n"+
        _table(["UC","负责方法","协作类方法"],[[u['id'],u['owner_method'],', '.join(x['class_id']+'.'+x['method'] for x in u['collaborator_methods'])] for u in package['use_cases']]))
    _write(out/'class_catalog.md',"# 完整类与方法契约\n\n"+"\n".join(
        f"## {c['name']} ({c['id']})\n\n计划代码：`{c['planned_module']}`；继承：`{c['extends']}`。\n\n![{c['name']}](diagrams/{c['id']}.svg)\n\n"+
        _table(["方法","行为","错误"],[[m['python_signature'],'; '.join(m['logic']),', '.join(m['errors'])] for m in c['methods']]) for c in package['classes']))
    _write(out/'complete_use_cases.md',"# 完整用例规格\n\n"+"\n".join(
        "## "+u['id']+" — "+u['name']+"\n\n```json\n"+json.dumps(u,ensure_ascii=False,indent=2)+"\n```\n" for u in package['use_cases']))
    _write(out/'data_description.md', '# 数据类型、格式、必填、NULL 与省略规则\n\n'+
        _table(['UC','方向','字段','类型','必填','可为 NULL','格式','省略规则'],[[f['use_case_id'],f['direction'],f['name'],f['type'],f['required'],f['nullable'],f['format'],f['omission_policy']] for f in package['field_policy']['fields']]))
    _write(out/'database_design.md','# 数据库表、约束与 SQL\n\nSQL Server 脚本：`sql/schema.sql`。它逐字节采纳自 Code r001，完整来源及哈希见 `design_handoff.json.database.sql_artifact`；本轮未执行。\n\n'+
        '\n'.join('## '+t['name']+'\n\n'+_table(['列','逻辑类型','约束'],[[c['name'],c['data_type'],c.get('constraints','')] for c in t['columns']]) for t in package['database']['tables'])+
        '\n## 详细表设计、索引、事务和语义政策\n\n```json\n'+json.dumps({'table_designs':package['tables'],'semantic_policies':package['database'].get('semantic_policies')},ensure_ascii=False,indent=2)+'\n```\n')
    _write(out/'ui_design.md','# UI 设计规格\n\n11 个屏幕覆盖 12 个用例；这是界面设计，未交付可运行前端。\n\n'+
        '\n'.join('## '+s['name']+' ('+s['id']+')\n\n![screen](diagrams/'+s['id']+'.svg)\n\n```json\n'+json.dumps(s,ensure_ascii=False,indent=2)+'\n```\n' for s in package['ui']['screens']))
    _write(out/'instructor_output_checklist.md',"# Instructor 输出清单\n\n"+_table(["要求","v4 交付位置","范围"],[
        ["数据类型/格式/必填/NULL","design_handoff.json: field_policy + data_dictionary；data_dictionary.json","保留 v3 完整字段策略"],
        ["详细用例输入/输出/逻辑","complete_use_cases.md；use_case_class_matrix.json；error_catalog.json","12 UC，11 负责方法，新增显式类归属"],
        ["组件、连接、消息与接口","design_handoff.json: architecture；diagrams/components.svg","5 组件、4 接口、4 连接"],
        ["表、约束、关联和 SQL","design_handoff.json: database + tables；sql/schema.sql；sql_static_verification.json","19 表；Code r001 SQL 的有来源静态采纳，本轮未执行"],
        ["用户界面","ui_specifications.json；diagrams/UI-*.svg","11 屏幕设计；未实现可运行 UI"],
        ["后续 instructor 类对应要求","class_catalog.md；class_code_contract.json；diagrams/CL-*.svg；class_diagram.puml","23 类均有计划同名代码类；全部方法有签名"],
    ]))
    esc=html.escape
    nav=''.join(f'<a href="#{c["id"]}">{esc(c["name"])}</a>' for c in package['classes'])
    cards=[]
    for c in package['classes']:
        cards.append(f'<section id="{c["id"]}"><h2>{esc(c["name"])} <small>{c["id"]}</small></h2><p>{esc(c["responsibility"])}</p>'+
            f'<p><code>{esc(c["planned_module"])}</code> · {esc(c["origin"])}</p>'+
            f'<img class="classcard" src="diagrams/{c["id"]}.svg" alt="{esc(c["name"])} 完整属性与方法">'+
            '<details><summary>方法行为与错误契约</summary><pre>'+esc(json.dumps(c['methods'],ensure_ascii=False,indent=2))+'</pre></details></section>')
    ucrows=''.join('<tr><td>'+esc(u['id'])+'</td><td><code>'+esc(u['owner_method'])+'</code></td><td>'+esc(', '.join(x['class_id']+'.'+x['method'] for x in u['collaborator_methods']))+'</td></tr>' for u in package['use_cases'])
    _write(out/'REVIEW.html','<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Design v4 审阅包</title><style>'+
        'body{font:16px/1.65 system-ui,sans-serif;color:#15273e;background:#eef3f8;margin:0}main{max-width:1200px;margin:auto;padding:32px}section{background:white;padding:22px;margin:20px 0;border-radius:12px}h1,h2{line-height:1.25}small{color:#61758d;font-size:14px}nav{display:flex;flex-wrap:wrap;gap:7px}a{color:#146491}nav a{background:white;padding:3px 8px;border-radius:5px}.classcard{width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6fa;padding:14px}td,th{border-bottom:1px solid #d5deea;padding:9px;text-align:left}table{width:100%;font-size:13px}code{overflow-wrap:anywhere}.note{border-left:5px solid #d18c23;padding:14px;background:#fff7e8}</style><main>'+
        '<h1>Design v4：类与方法逐项对应审阅包</h1><p class="note">任务 1–2 的设计成果。静态验收与本地 Design Agent 自审不等于项目所有者确认。Code Agent 任务 3–6 等待你另行授权。</p>'+
        '<p>33 FR · 12 UC · 23 明确类（17 原始 + 6 扩展/支持） · 19 表 · 11 UI 规格。完整 JSON 与 SQL 均在本包内。</p>'+
        '<p><a href="class_code_contract.json">逐类逐方法代码目标契约</a> · <a href="design_handoff.json">完整设计</a> · <a href="validation_report.json">静态校验</a> · <a href="sql/schema.sql">SQL Server SQL</a> · <a href="design_decisions.json">设计决策</a> · <a href="instructor_output_checklist.md">导师输出清单</a></p>'+
        '<p><a href="data_description.md">完整数据描述</a> · <a href="complete_use_cases.md">完整用例</a> · <a href="database_design.md">完整表与约束</a> · <a href="ui_design.md">完整 UI 规格</a> · <a href="review_resolution.json">本地 Agent 审阅处置</a></p>'+
        '<section><h2>用例负责类：TraceabilityApplicationService</h2><table><tr><th>用例</th><th>负责方法</th><th>领域协作</th></tr>'+ucrows+'</table></section><nav>'+nav+'</nav>'+''.join(cards)+
        '<section><h2>架构与关系视图</h2><p><a href="diagrams/class_diagram.puml">全部类/属性/方法与关系的 UML 源</a> · <a href="diagrams/class_relationships.svg">类关联、继承与依赖图</a> · <a href="domain_storage_mapping.json">类属性到数据库映射</a></p><img class="classcard" src="diagrams/class_relationships.svg"><img class="classcard" src="diagrams/components.svg"><img class="classcard" src="diagrams/er.svg"></section>'+
        '<section><h2>正式确认前需要审阅的设计决定</h2><pre>'+esc(json.dumps(package['v4_decisions'],ensure_ascii=False,indent=2))+'</pre></section></main></html>')
    _write(out/'README.md',"# Design v4 审阅交付包\n\n请先打开 [REVIEW.html](REVIEW.html)。\n\n状态：静态设计候选，等待用户确认及 Code 阶段独立授权。\n\n"+
        f"包含 {len(package['classes'])} 个明确类、{len(contract['methods'])} 个显式方法目标、12 个用例。\n\n"+
        "`design_handoff.json` 为完整设计；`class_code_contract.json` 为未来 Code 输入目标；`complete_use_cases.md` 保留全部用例内容。SQL 是有来源的历史脚本采纳。类图和目标路径是设计产物，本包不含 Code r002 实现。\n")
    return {"classes":len(package['classes']),"methods":len(contract['methods']),"use_cases":len(matrix)}
