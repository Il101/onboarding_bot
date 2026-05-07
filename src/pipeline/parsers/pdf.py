from pathlib import Path

from src.core.config import settings

try:
    from docling.document_converter import DocumentConverter
except Exception:  # noqa: BLE001
    DocumentConverter = None


def extract_pdf_text(filepath: str) -> str:
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(filepath)
    if path.suffix.lower() != ".pdf":
        raise ValueError("Only PDF files are supported")
    if path.stat().st_size > settings.max_file_size_mb * 1024 * 1024:
        raise ValueError("PDF file too large")
    if not path.read_bytes()[:5].startswith(b"%PDF-"):
        raise ValueError("Invalid PDF content")

    if DocumentConverter is not None:
        converter = DocumentConverter()
        result = converter.convert(str(path))
        markdown = result.document.export_to_markdown().strip()
        if markdown:
            return markdown

    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    text = []
    for i in range(len(pdf)):
        page = pdf[i]
        textpage = page.get_textpage()
        text.append(textpage.get_text_bounded())

    result_text = "\n\n".join(text).strip()
    if not result_text:
        # Fallback if PDF is empty (e.g. scanned)
        # We could use LLM vision here, but for now we raise an error
        raise ValueError("No text could be extracted. The PDF might be scanned.")

    return result_text
