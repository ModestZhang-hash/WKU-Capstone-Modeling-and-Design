"""Materialize the user's 2026-09-26 decisions without changing agent outputs."""

from __future__ import annotations

import copy
import json
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[3]
RUN = PROJECT / "artifacts" / "assignment3" / "20260924_r002"
REQ_DIR = RUN / "requirements"
SOURCE_MANIFEST = (
    PROJECT
    / "artifacts"
    / "assignment3"
    / "20260923_r001"
    / "source_audit"
    / "source_block_manifest.jsonl"
)

SOURCE_ADDITIONS = {
    "REQ-008": ["src_900a41ddca096bd55e57ec8f0931fa44", "src_5f7f386396c41e7375be5feaf444beed", "src_975bc4ea694f64df24cfdbcc5ef88816", "src_f2085327e0bac1509d2d12e533312112"],
    "REQ-009": ["src_14127f7283434e936b4afa75b18519dd", "src_c9b0c2991c3898a67163d79b52ece388", "src_6100cf85d79bc89ab9e6901d5a5ae3d9"],
    "REQ-010": ["src_fd71de1182ff2e52e78193c115d4338a", "src_b56d177e3f0f547b5ee6d3edef5d0f4e"],
    "REQ-011": ["src_a8df5e1e9a9f90f959dd022910772b65", "src_b19159461b4168425a0d426d98147d7a", "src_bbe1b3334d4f732e2c7e99a26e7c4495"],
    "REQ-012": ["src_f89927e0e9697a14a0ae7ad5af8dcfdd", "src_8648c619096628ee715a95d162021dc7"],
    "REQ-013": ["src_b324d33122bf554bdb0dee3d44ee6a3b", "src_b2eb8f9667c12b70ae875092a43bfdf0"],
    "REQ-014": ["src_642c1dfa724d8b809e9f1f1d7f0fbea7", "src_06edba354374891cfaddd1209e72eb04", "src_c06074034d2850acf8b155569e8f4795", "src_c15ede4849d4d57b1dd1fb06d0250a62", "src_f32cc8bf0ef368f6e5f3b94eaef9eef0"],
    "REQ-015": ["src_139357a269f8c78c53f9ad6a5a8a69e5", "src_3938d8590433433783038c47f28634a6"],
    "REQ-016": ["src_2a7f873c276879bcc03977f76f9c72c5"],
    "REQ-017": ["src_5cab56a18b2636faf96ac3cbf7216484"],
    "REQ-018": ["src_b9709d55d77343019c0327e5d7dec63c"],
    "REQ-019": ["src_e2dcd5cce5243748a4a58f6f23d322a7"],
    "REQ-020": ["src_db1d0ac41c4d69f2e9e87ed418c75edd", "src_f6e4ee0f50dc49b710dce59dcb4b616e"],
    "REQ-021": ["src_4a9535f51ec351a532a36b40ee2fd109"],
    "REQ-023": ["src_ab39eb20a9964cfe711e375017b7574f", "src_e27ef54d353c73ea9cb5725815378ab5", "src_316f1fc602f4d3718e8f02eff44b4b94"],
    "REQ-024": ["src_d4982fe1486ec0d3a451b0fdb80e92d3"],
}

MERGED_INTO = {
    "REQ-022": "REQ-013",
    "REQ-025": "REQ-008",
    "REQ-026": "REQ-011",
    "REQ-027": "REQ-016",
    "REQ-028": "REQ-018",
    "REQ-029": "REQ-019",
    "REQ-030": "REQ-020",
    "REQ-031": "REQ-021",
    "REQ-032": "REQ-009",
    "REQ-033": "REQ-014",
}

REWRITES = {
    "REQ-005": "The system shall maintain distinct source and target artifact references for each traceability link.",
    "REQ-010": "The system shall associate requirement artifacts with stakeholders, allowing multiple stakeholders per requirement artifact.",
    "REQ-012": "The system shall classify traceability links using the TraceLinkKind values SATISFIES, IMPLEMENTS, VERIFIES, DERIVES_FROM, REFINES, CONFLICTS_WITH, and DEPENDS_ON.",
    "REQ-014": "The system shall record trace evidence with a trace_link_id referencing an existing traceability link, a rationale, notes, and a structured recorded-at timestamp.",
}

REJECTED = {"REQ-034", "REQ-035"}


def dump_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    originals = [json.loads(line) for line in (REQ_DIR / "requirements.jsonl").open(encoding="utf-8")]
    by_id = {item["requirement_id"]: item for item in originals}
    assert len(originals) == 45 and len(by_id) == 45
    source_ids = {json.loads(line)["source_id"] for line in SOURCE_MANIFEST.open(encoding="utf-8")}

    active = []
    decisions = []
    for original in originals:
        rid = original["requirement_id"]
        if rid in REJECTED:
            action = "reject"
            target = None
        elif rid in MERGED_INTO:
            action = "merge"
            target = MERGED_INTO[rid]
        elif rid in REWRITES:
            action = "rewrite_and_retain"
            target = rid
        elif rid in SOURCE_ADDITIONS:
            action = "add_source_and_retain"
            target = rid
        else:
            action = "unchanged_outside_this_review"
            target = rid

        decisions.append({
            "requirement_id": rid,
            "decision": action,
            "resulting_id": target,
            "original_text": original["requirement_text"],
            "reviewed_text": REWRITES.get(rid, original["requirement_text"]) if target == rid else None,
        })

        if rid in REJECTED or rid in MERGED_INTO:
            continue
        item = copy.deepcopy(original)
        item["requirement_text"] = REWRITES.get(rid, item["requirement_text"])
        refs = list(dict.fromkeys(item["source_references"] + SOURCE_ADDITIONS.get(rid, [])))
        if rid == "REQ-005":
            refs = list(dict.fromkeys(refs + ["src_b19159461b4168425a0d426d98147d7a", "src_bbe1b3334d4f732e2c7e99a26e7c4495"]))
        item["source_references"] = refs
        if rid in SOURCE_ADDITIONS or rid == "REQ-005":
            item["evidence_classification"] = "DERIVED_FROM_SOURCE_MODEL"
            item["review_flags"] = []
            item["review_note"] = "User approved the documented triage; model structure supports the fields/relations, while system behavior is a derivation."
        active.append(item)

    active_by_id = {item["requirement_id"]: item for item in active}
    for old_id, target_id in MERGED_INTO.items():
        target = active_by_id[target_id]
        target["source_references"] = list(dict.fromkeys(target["source_references"] + by_id[old_id]["source_references"]))

    assert len(active) == 33
    assert all(set(item["source_references"]) <= source_ids for item in active)
    assert all(item["source_references"] for item in active)
    assert all("bidirectional" not in item["requirement_text"].lower() for item in active)
    assert not ({"REQ-034", "REQ-035"} & set(active_by_id))

    (REQ_DIR / "requirements_reviewed_20260926.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in active),
        encoding="utf-8",
    )
    dump_json(REQ_DIR / "review_decisions_20260926.json", {
        "status": "user_approved_triage_only",
        "approval_date": "2026-09-26",
        "source": "User message: 针对第一点，我现在同意建议处理",
        "original_candidate_count": len(originals),
        "reviewed_active_count": len(active),
        "merge_count": len(MERGED_INTO),
        "rejected_count": len(REJECTED),
        "note": "The decision covers requirement triage; it does not constitute signed human comments on diagrams or approval of unreviewed REQ-001..007 and REQ-036..045.",
        "decisions": decisions,
    })

    lines = [
        "# Reviewed requirement candidates — 2026-09-26",
        "",
        "The user approved the requirement triage described in REVIEW_TRIAGE_20260926.md. This is a curated derivative of the original Requirement Agent output, not a new Agent run. It contains 33 active candidates from the original 45: 10 merged and 2 rejected. Only the triage decisions are approved; diagram human comments and candidates outside the triage scope remain to be reviewed.",
        "",
        "| Original ID | Decision | Resulting ID |",
        "|---|---|---|",
    ]
    lines.extend(f"| {d['requirement_id']} | {d['decision']} | {d['resulting_id'] or '—'} |" for d in decisions)
    lines.extend(["", "## Active candidates", ""])
    for item in active:
        lines.extend([
            f"### {item['requirement_id']}",
            "",
            item["requirement_text"],
            "",
            "Source IDs: " + ", ".join(item["source_references"]),
            "",
            "Evidence class: " + item["evidence_classification"],
            "",
        ])
    (REQ_DIR / "requirements_reviewed_20260926.md").write_text("\n".join(lines), encoding="utf-8")

    original_use_cases = json.loads((RUN / "modeling" / "use_cases.json").read_text(encoding="utf-8"))
    reviewed_use_cases = copy.deepcopy(original_use_cases)
    for case in reviewed_use_cases["use_cases"]:
        rewritten_ids = []
        for rid in case["requirement_ids"]:
            replacement = MERGED_INTO.get(rid, rid)
            if replacement not in REJECTED and replacement not in rewritten_ids:
                rewritten_ids.append(replacement)
        case["requirement_ids"] = rewritten_ids
    reviewed_use_cases["review_note"] = "Requirement IDs normalized to the 2026-09-26 reviewed candidate set; actors and use-case operations still require human assessment."
    dump_json(RUN / "modeling" / "use_cases_reviewed_evidence_20260926.json", reviewed_use_cases)
    print(f"Curated {len(active)} active candidates; {len(MERGED_INTO)} merged; {len(REJECTED)} rejected.")


if __name__ == "__main__":
    main()
