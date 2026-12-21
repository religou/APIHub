"""从 Word、PDF、Markdown 中提取纯文本，交给 AI 提取 API。"""

import io
import re

from apihub.parsing.structured import DocumentFormatError

TEXT_SUFFIXES = {".md", ".markdown", ".docx", ".pdf"}
# 少于这么多个非空白字符，就认为 PDF 没有文字层
MIN_PDF_CHARS = 10


def extract_text(data: bytes, suffix: str) -> str:
    if suffix in (".md", ".markdown"):
        return _decode(data)
    if suffix == ".docx":
        return _docx(data)
    if suffix == ".pdf":
        return _pdf(data)
    raise DocumentFormatError(f"不支持的文件类型 {suffix}")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentFormatError("无法识别文件编码，请保存为 UTF-8")


def _docx(data: bytes) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:
        raise DocumentFormatError(f"无法读取 Word 文档：{e}") from e
    lines: list[str] = []
    # 按正文顺序读取段落和表格；标题转成 Markdown 标题，方便按章节分组
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = para.style.name if para.style is not None else ""
            m = re.match(r"Heading (\d)", style or "")
            lines.append(f"{'#' * int(m.group(1))} {text}" if m else text)
        elif tag == "tbl":
            for row in Table(child, doc).rows:
                lines.append("| " + " | ".join(cell.text.strip() for cell in row.cells) + " |")
    return "\n".join(lines)


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DocumentFormatError("PDF 已加密，无法读取")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except PyPdfError as e:
        raise DocumentFormatError(f"无法读取 PDF：{e}") from e
    if len(re.sub(r"\s", "", text)) < MIN_PDF_CHARS:
        raise DocumentFormatError("无法识别文字：PDF 里没有文字层，可能是扫描件。第一期不支持 OCR")
    return text
