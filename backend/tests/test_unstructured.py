"""AI 提取非结构化文档（#13）：Word、带文字层的 PDF、Markdown。大模型用 FakeLlm 代替。

假的大模型按真实提取出的文本工作：在文本里找 “方法 路径 名称” 这样的行，
所以只有文本真的从文件里提取出来了，测试才能通过。
"""

import json
import re
from typing import Any

import pytest

from apihub.llm.client import LlmError
from tests.fake_llm import FakeLlm
from tests.test_documents import drafts_of, upload, uploaded

LINE = re.compile(r"(GET|POST|PUT|PATCH|DELETE)\s+(/\S+)\s*(.*)")


def fake_extract(text: str) -> dict[str, Any]:
    apis = []
    for m in LINE.finditer(text):
        method, path, name = m.group(1), m.group(2), m.group(3).strip().splitlines()[0] if m.group(3) else ""
        apis.append(
            {
                "method": method,
                "path": path,
                "name": name.lstrip("# ").strip() or f"{method} {path}",
                "description": "",
                "group": "退款" if "refund" in path else "订单",
                "parameters": [
                    {"name": v, "location": "path", "required": True, "type": "string", "description": ""}
                    for v in re.findall(r"{(\w+)}", path)
                ],
                "request_body": None,
                "responses": [],
                "error_codes": [
                    {"code": c, "message": "", "description": ""} for c in re.findall(r"REFUND_NOT_ALLOWED", text)
                ]
                if "refund" in path
                else [],
            }
        )
    return {"apis": apis}


def handler(system: str, user: str) -> Any:
    payload = user.split("输入：", 1)[1]
    if "提取" in system:
        return fake_extract(json.loads(payload)["text"])
    # 分组与补全：照单全收，不补全
    return {"apis": [{"index": a["index"]} for a in json.loads(payload)["apis"]]}


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm(chat_handler=handler)


EXPECTED = {("GET", "/orders/{id}"), ("POST", "/orders/{id}/refund")}


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("orders-guide.md", EXPECTED | {("DELETE", "/orders/{id}")}),
        ("orders-guide.docx", EXPECTED),
        ("orders-text.pdf", EXPECTED),
    ],
)
def test_unstructured_document_produces_drafts(owned: dict, fixture: str, expected: set) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    doc = uploaded(c, sid, fixture)

    assert doc["status"] == "completed", doc["error"]
    assert set(drafts_of(c, doc["id"])) == expected


def test_extracted_content_comes_from_the_text(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-guide.docx")
    drafts = drafts_of(c, doc["id"])

    assert drafts[("GET", "/orders/{id}")]["content"]["name"] == "查询订单"
    refund = drafts[("POST", "/orders/{id}/refund")]["content"]
    assert refund["error_codes"][0]["code"] == "REFUND_NOT_ALLOWED"
    # AI 从原文提取的内容有原文依据，不带 AI 生成标记
    assert drafts[("GET", "/orders/{id}")]["ai_fields"] == []


def test_extraction_group_is_used_as_hint(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    doc = uploaded(c, sid, "orders-guide.md")
    drafts = drafts_of(c, doc["id"])

    assert drafts[("GET", "/orders/{id}")]["group"]["name"] == "订单"


def test_scanned_pdf_cannot_be_read(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    doc = uploaded(c, sid, "scanned.pdf")

    assert doc["status"] == "failed"
    assert "无法识别文字" in doc["error"]
    assert doc["draft_count"] == 0
    assert llm.chat_calls == []


def test_corrupt_docx_fails_cleanly(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    resp = upload(c, sid, "broken.docx", content=b"not a zip file")

    doc = c.get(f"/api/documents/{resp.json()['id']}").json()
    assert doc["status"] == "failed"
    assert doc["error"]


def test_long_document_is_split_and_merged(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    filler = "这是一段很长的说明文字。" * 400
    sections = [f"## 第 {i} 节\n\nGET /items/{i} 查询第 {i} 项\n\n{filler}\n" for i in range(4)]
    # 同一个接口在两段里都出现，只生成一个草稿
    sections.append("## 附录\n\nGET /items/0 查询第 0 项\n")
    text = "# 长文档\n\n" + "\n".join(sections)

    doc = upload(c, sid, "long.md", content=text.encode()).json()

    extract_calls = [u for s, u in llm.chat_calls if "提取" in s]
    assert len(extract_calls) > 1
    assert set(drafts_of(c, doc["id"])) == {("GET", f"/items/{i}") for i in range(4)}


def test_invalid_items_are_reported_others_kept(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    def partly_bad(system: str, user: str) -> Any:
        if "提取" not in system:
            return {"apis": []}
        return {
            "apis": [
                {"method": "GET", "path": "/ok", "name": "好的"},
                {"method": "FETCH", "path": "/bad", "name": "坏的"},
                {"path": "/no-method"},
                "not even an object",
            ]
        }

    llm.chat_handler = partly_bad
    doc = uploaded(c, sid, "orders-guide.md")

    assert doc["status"] == "completed"
    assert set(drafts_of(c, doc["id"])) == {("GET", "/ok")}
    assert len(doc["item_errors"]) == 3
    assert any("FETCH" in e for e in doc["item_errors"])


def test_llm_failure_during_extraction_fails_document(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]

    def boom(system: str, user: str) -> Any:
        raise LlmError("大模型服务返回 500")

    llm.chat_handler = boom
    doc = uploaded(c, sid, "orders-guide.md")

    assert doc["status"] == "failed"
    assert "500" in doc["error"]


def test_document_without_any_api_fails(owned: dict, llm: FakeLlm) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    llm.chat_handler = lambda s, u: {"apis": []}

    doc = uploaded(c, sid, "orders-guide.md")

    assert doc["status"] == "failed"
    assert "没有找到" in doc["error"]


class TestWithoutLlm:
    @pytest.fixture
    def llm(self) -> FakeLlm:
        return FakeLlm(configured=set())

    def test_unstructured_needs_a_chat_model(self, owned: dict) -> None:
        c, sid = owned["client"], owned["system"]["id"]

        doc = uploaded(c, sid, "orders-guide.md")

        assert doc["status"] == "failed"
        assert "对话模型" in doc["error"]

    def test_structured_still_works(self, owned: dict) -> None:
        doc = uploaded(owned["client"], owned["system"]["id"], "pay-postman.json")

        assert doc["status"] == "completed"
