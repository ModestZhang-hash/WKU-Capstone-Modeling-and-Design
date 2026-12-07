import json

import pytest
from pydantic import ValidationError


def test_source_block_preserves_unicode_raw_and_normalized_text() -> None:
    from traceability_crew.docx_audit.models import SourceBlock

    block = SourceBlock(
        document_sha256="a" * 64,
        document_part="word/document.xml",
        source_id="src_123",
        block_type="paragraph",
        document_order=0,
        raw_text="  原始\t文本  ",
        normalized_text="原始 文本",
        xml_path_or_equivalent_locator="/word/document.xml/body/p[1]",
        source_text_sha256="b" * 64,
    )

    restored = SourceBlock.model_validate_json(block.model_dump_json())
    assert restored.raw_text == "  原始\t文本  "
    assert restored.normalized_text == "原始 文本"
    assert "原始" in json.dumps(block.model_dump(mode="json"), ensure_ascii=False)


def test_source_block_rejects_unknown_schema_version() -> None:
    from traceability_crew.docx_audit.models import SourceBlock

    with pytest.raises(ValidationError):
        SourceBlock(
            schema_version="wrong",
            document_sha256="a" * 64,
            document_part="word/document.xml",
            source_id="src_123",
            block_type="paragraph",
            document_order=0,
            raw_text="text",
            normalized_text="text",
            xml_path_or_equivalent_locator="/word/document.xml/body/p[1]",
            source_text_sha256="b" * 64,
        )
