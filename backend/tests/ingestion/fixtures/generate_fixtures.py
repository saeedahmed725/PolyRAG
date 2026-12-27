"""Generate the Phase 1 ingestion fixture files (run from backend/).

Usage:
    uv run python tests/ingestion/fixtures/generate_fixtures.py

The generated fixtures are committed next to this script; re-run only when the
fixture content needs to change.

PDF fixtures are rendered from the HTML sources stored in ``pdf_sources/`` with
headless Chrome/Edge, so the Arabic text is shaped and laid out as real RTL PDF
content (unlike reportlab ``drawString``, which draws raw logical-order glyphs
left-to-right). Tests only read the committed PDFs and never need a browser.
``blank.pdf`` and ``encrypted.pdf`` are still generated with reportlab.
"""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

from docx import Document as DocxDocument
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
PDF_SOURCES_DIR = HERE / "pdf_sources"

AR_TITLE = "دليل PolyRAG التجريبي"
AR_PARAGRAPH = "هذا مستند اختباري عربي للتحقق من قراءة المحتوى واستخراج النص."
EN_PARAGRAPH = "PolyRAG ingestion fixture paragraph for multilingual extraction."

_BROWSER_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)
_BROWSER_COMMANDS = (
    "google-chrome",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    "msedge",
)

_PDF_STYLE = """
  body { font-family: Arial, "Segoe UI", sans-serif; font-size: 14pt; line-height: 1.8; margin: 48px; }
  h1 { font-size: 22pt; }
  p.en { direction: ltr; text-align: left; }
"""

_PDF_SOURCES = {
    "sample": f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<title>{AR_TITLE}</title>
<style>{_PDF_STYLE}</style>
</head>
<body>
  <h1>{AR_TITLE}</h1>
  <p>{AR_PARAGRAPH}</p>
  <p class="en">PDF fixture marker: MARKER_PDF. {EN_PARAGRAPH}</p>
</body>
</html>
""",
    "mixed": """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<title>مستند مختلط عربي وإنجليزي</title>
<style>
  body { font-family: Arial, "Segoe UI", sans-serif; font-size: 14pt; line-height: 1.8; margin: 48px; }
  h1 { font-size: 22pt; }
  p.ltr { direction: ltr; text-align: left; }
</style>
</head>
<body>
  <h1>مستند مختلط عربي وإنجليزي</h1>
  <p>هذا نص عربي مع English words والأرقام 1234 ونهاية.</p>
  <p>Mixed sentence: هذا نص عربي مع English words والأرقام 1234 ونهاية.</p>
  <p class="ltr">English paragraph marker MARKER_MIXED with Arabic word كتاب inside it.</p>
</body>
</html>
""",
    "multipage": """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<title>مستند متعدد الصفحات</title>
<style>
  body { font-family: Arial, "Segoe UI", sans-serif; font-size: 14pt; line-height: 1.8; margin: 48px; }
  h1 { font-size: 22pt; }
  section.page { page-break-after: always; break-after: page; }
  section.last { page-break-after: auto; break-after: auto; }
  p.en { direction: ltr; text-align: left; }
</style>
</head>
<body>
  <section class="page">
    <h1>الصفحة الأولى</h1>
    <p>هذا نص عربي في الصفحة الأولى للاختبار.</p>
    <p class="en">MULTIPAGE_PAGE_ONE English content on the first page.</p>
  </section>
  <section class="page">
    <h1>الصفحة الثانية</h1>
    <p>هذا نص عربي في الصفحة الثانية للاختبار.</p>
    <p class="en">MULTIPAGE_PAGE_TWO English content on the second page.</p>
  </section>
  <section class="last">
    <h1>Third page</h1>
    <p class="en">MULTIPAGE_PAGE_THREE English content on the third page.</p>
  </section>
</body>
</html>
""",
    "table": """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<title>جدول تجريبي</title>
<style>
  body { font-family: Arial, "Segoe UI", sans-serif; font-size: 13pt; margin: 48px; }
  h1 { font-size: 20pt; }
  table { border-collapse: collapse; width: 100%; }
  th, td { border: 1px solid #333; padding: 6px 10px; text-align: right; }
</style>
</head>
<body>
  <h1>جدول تجريبي</h1>
  <p>MARKER_TABLE PDF table fixture.</p>
  <table>
    <thead><tr><th>id</th><th>name</th><th>description</th></tr></thead>
    <tbody>
      <tr><td>1</td><td>الاسم الأول</td><td>MARKER_TABLE_ROW_ONE</td></tr>
      <tr><td>2</td><td>Second item</td><td>MARKER_TABLE_ROW_TWO</td></tr>
    </tbody>
  </table>
</body>
</html>
""",
}


def _find_browser() -> Path:
    for candidate in _BROWSER_CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            return path
    for command in _BROWSER_COMMANDS:
        found = shutil.which(command)
        if found:
            return Path(found)
    raise RuntimeError(
        "Chrome or Edge is required to render the PDF fixtures; install one or set it on PATH."
    )


def _render_pdf(browser: Path, html_path: Path, pdf_path: Path) -> None:
    pdf_path.unlink(missing_ok=True)
    subprocess.run(
        [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_path.resolve().as_uri(),
        ],
        check=True,
        timeout=120,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"browser did not produce {pdf_path}")


def make_markdown() -> None:
    (HERE / "sample.md").write_text(
        f"""# {AR_TITLE}

{AR_PARAGRAPH}

## قسم إنجليزي

MD fixture marker: MARKER_MD. {EN_PARAGRAPH}

- العنصر الأول
- العنصر الثاني
""",
        encoding="utf-8",
    )


def make_html() -> None:
    (HERE / "sample.html").write_text(
        f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="utf-8">
  <title>{AR_TITLE}</title>
</head>
<body>
  <h1>{AR_TITLE}</h1>
  <p>{AR_PARAGRAPH}</p>
  <h2>English section</h2>
  <p>HTML fixture marker: MARKER_HTML. {EN_PARAGRAPH}</p>
  <table>
    <thead><tr><th>id</th><th>name</th></tr></thead>
    <tbody>
      <tr><td>1</td><td>الاسم الأول</td></tr>
      <tr><td>2</td><td>Second item</td></tr>
    </tbody>
  </table>
</body>
</html>
""",
        encoding="utf-8",
    )


def make_csv() -> None:
    (HERE / "sample.csv").write_text(
        "id,title,description\n"
        "1,مدخل إلى الاسترجاع,Hybrid retrieval combines dense and sparse signals (MARKER_CSV)\n"
        "2,التقطيع,CSV fixture marker: MARKER_CSV row two\n",
        encoding="utf-8",
    )


def make_xlsx() -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Products"
    ws.append(["id", "name", "description"])
    ws.append([1, "مستند تجريبي", "XLSX fixture marker: MARKER_XLSX"])
    ws.append([2, "Second item", "English description for row two"])
    wb.save(HERE / "sample.xlsx")


def make_docx() -> None:
    doc = DocxDocument()
    doc.add_heading(AR_TITLE, level=1)
    doc.add_paragraph(AR_PARAGRAPH)
    doc.add_heading("English section", level=2)
    doc.add_paragraph(f"DOCX fixture marker: MARKER_DOCX. {EN_PARAGRAPH}")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "id"
    table.cell(0, 1).text = "name"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "الاسم الأول"
    doc.save(HERE / "sample.docx")


def make_pptx() -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])  # title and content
    slide.shapes.title.text = AR_TITLE
    body = slide.placeholders[1]
    body.text = f"PPTX fixture marker: MARKER_PPTX\n{AR_PARAGRAPH}"
    note = slide.shapes.add_textbox(Inches(1), Inches(5), Inches(6), Inches(1))
    note.text_frame.text = EN_PARAGRAPH
    prs.save(HERE / "sample.pptx")


def make_pdf() -> None:
    """Render the HTML PDF sources and write the text-free/encrypted PDFs."""
    PDF_SOURCES_DIR.mkdir(parents=True, exist_ok=True)
    browser = _find_browser()
    for name, html in _PDF_SOURCES.items():
        html_path = PDF_SOURCES_DIR / f"{name}.html"
        html_path.write_text(html, encoding="utf-8")
        _render_pdf(browser, html_path, HERE / f"{name}.pdf")

    # Text-free PDF (simulates a scanned document without a text layer).
    blank = canvas.Canvas(str(HERE / "blank.pdf"))
    blank.rect(50, 50, 300, 300, fill=1)
    blank.showPage()
    blank.save()

    # Password-protected PDF (parsing without the password must fail).
    encrypted = canvas.Canvas(str(HERE / "encrypted.pdf"), encrypt="polyrag-fixture")
    encrypted.setFont("Helvetica", 12)
    encrypted.drawString(72, 720, "Encrypted PDF fixture marker MARKER_ENCRYPTED")
    encrypted.showPage()
    encrypted.save()


def make_epub() -> None:
    path = HERE / "sample.epub"
    container = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""
    chapter = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="ar" lang="ar">
<head><meta charset="utf-8"/><title>{AR_TITLE}</title></head>
<body>
  <h1>{AR_TITLE}</h1>
  <p>{AR_PARAGRAPH}</p>
  <h2>English section</h2>
  <p>EPUB fixture marker: MARKER_EPUB. {EN_PARAGRAPH}</p>
</body>
</html>
"""
    opf = """<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">urn:uuid:polyrag-fixture-epub</dc:identifier>
    <dc:title>PolyRAG Fixture</dc:title>
    <dc:language>ar</dc:language>
    <meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>
  </metadata>
  <manifest>
    <item id="chapter1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine>
    <itemref idref="chapter1"/>
  </spine>
</package>
"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container)
        zf.writestr("OEBPS/content.opf", opf)
        zf.writestr("OEBPS/chapter1.xhtml", chapter)


def make_latex() -> None:
    (HERE / "sample.tex").write_text(
        rf"""\documentclass{{article}}
\begin{{document}}
\section{{{AR_TITLE}}}
{AR_PARAGRAPH}

\subsection{{English section}}
LaTeX fixture marker: MARKER_TEX. {EN_PARAGRAPH}
\end{{document}}
""",
        encoding="utf-8",
    )


def make_invalid_and_empty() -> None:
    (HERE / "broken.pdf").write_bytes(b"this is definitely not a pdf file")
    (HERE / "whitespace.md").write_text("   \n\n\t\n\n   ", encoding="utf-8")
    (HERE / "zero.md").write_text("", encoding="utf-8")


def main() -> None:
    HERE.mkdir(parents=True, exist_ok=True)
    make_markdown()
    make_html()
    make_csv()
    make_xlsx()
    make_docx()
    make_pptx()
    make_pdf()
    make_epub()
    make_latex()
    make_invalid_and_empty()
    print("fixtures written to", HERE)


if __name__ == "__main__":
    main()
