"""生成非结构化文档的样例文件。修改后运行：python tests/fixtures/make_fixtures.py"""

import zlib
from pathlib import Path

from docx import Document

HERE = Path(__file__).parent


def make_docx() -> None:
    doc = Document()
    doc.add_heading("订单系统接口说明", level=1)
    doc.add_heading("订单", level=2)
    doc.add_paragraph("GET /orders/{id} 查询订单")
    doc.add_paragraph("按订单号查询订单详情。")
    table = doc.add_table(rows=2, cols=3)
    table.rows[0].cells[0].text = "参数"
    table.rows[0].cells[1].text = "位置"
    table.rows[0].cells[2].text = "说明"
    table.rows[1].cells[0].text = "id"
    table.rows[1].cells[1].text = "path"
    table.rows[1].cells[2].text = "订单号"
    doc.add_heading("退款", level=2)
    doc.add_paragraph("POST /orders/{id}/refund 申请退款")
    doc.add_paragraph("错误码 REFUND_NOT_ALLOWED：当前状态不允许退款。")
    doc.save(HERE / "orders-guide.docx")


def _pdf(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _stream(data: bytes, extra: str = "") -> bytes:
    return f"<< /Length {len(data)} {extra}>>\nstream\n".encode() + data + b"\nendstream"


def make_text_pdf() -> None:
    lines = [
        "Order Service API",
        "GET /orders/{id} Query order",
        "Path parameter id: order number",
        "POST /orders/{id}/refund Apply for refund",
        "Error code REFUND_NOT_ALLOWED: refund not allowed in current state",
    ]
    ops = ["BT", "/F1 12 Tf", "50 750 Td", "16 TL"]
    for line in lines:
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"({escaped}) Tj T*")
    ops.append("ET")
    content = "\n".join(ops).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        _stream(content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    (HERE / "orders-text.pdf").write_bytes(_pdf(objects))


def make_scanned_pdf() -> None:
    """只有一张图片、没有文字层的 PDF，模拟扫描件。"""
    width = height = 8
    pixels = zlib.compress(bytes([200, 60] * (width * height // 2)))
    image = _stream(
        pixels,
        f"/Type /XObject /Subtype /Image /Width {width} /Height {height} "
        "/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode ",
    )
    content = b"q 500 0 0 700 50 50 cm /Im1 Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /XObject << /Im1 5 0 R >> >> >>",
        _stream(content),
        image,
    ]
    (HERE / "scanned.pdf").write_bytes(_pdf(objects))


if __name__ == "__main__":
    make_docx()
    make_text_pdf()
    make_scanned_pdf()
    print("fixtures written")
