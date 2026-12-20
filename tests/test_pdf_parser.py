"""PDF parser cache identity tests."""

from core.pdf_parser import PDFParser


class RecordingExtractor:
    calls = []

    @classmethod
    def extract_content_from_pdf(cls, pdf_path, save_path, **kwargs):
        cls.calls.append(pdf_path)
        with open(save_path, "w", encoding="utf-8") as output:
            output.write(f"extracted call {len(cls.calls)}")
        return save_path, save_path


def test_pdf_parse_cache_is_reused_only_for_same_source(tmp_path):
    RecordingExtractor.calls = []
    pdf_dir = tmp_path / "pdfs"
    output_dir = tmp_path / "raw"
    pdf_dir.mkdir()
    pdf = pdf_dir / "lecture.pdf"
    pdf.write_bytes(b"version-one")
    parser = PDFParser(RecordingExtractor, api_key="test-key")

    first = parser.process_all(
        str(pdf_dir), str(output_dir), skip_existing=True, verbose=False
    )
    second = parser.process_all(
        str(pdf_dir), str(output_dir), skip_existing=True, verbose=False
    )

    assert first["success"] == 1
    assert second["skipped"] == 1
    assert len(RecordingExtractor.calls) == 1

    pdf.write_bytes(b"version-two")
    third = parser.process_all(
        str(pdf_dir), str(output_dir), skip_existing=True, verbose=False
    )

    assert third["success"] == 1
    assert third["skipped"] == 0
    assert len(RecordingExtractor.calls) == 2
    assert (output_dir / "lecture_提取文本.md.meta.json").exists()


def test_pdf_parse_cache_rejects_tampered_output_artifact(tmp_path):
    RecordingExtractor.calls = []
    pdf_dir = tmp_path / "pdfs"
    output_dir = tmp_path / "raw"
    pdf_dir.mkdir()
    pdf = pdf_dir / "lecture.pdf"
    pdf.write_bytes(b"source")
    parser = PDFParser(RecordingExtractor, api_key="test-key")
    parser.process_all(str(pdf_dir), str(output_dir), verbose=False)
    output = output_dir / "lecture_提取文本.md"
    output.write_text("nonempty but tampered", encoding="utf-8")

    result = parser.process_all(
        str(pdf_dir), str(output_dir), skip_existing=True, verbose=False
    )

    assert result["success"] == 1
    assert result["skipped"] == 0
    assert len(RecordingExtractor.calls) == 2
