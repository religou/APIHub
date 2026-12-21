"""AI 问答（#16）。向量库用 Qdrant 内存模式，大模型用 FakeLlm。

FakeLlm 的向量按关键词生成，所以“问题里出现的词”决定检索到哪些 API。
"""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import create_api, create_user
from tests.fake_llm import FakeLlm
from tests.test_documents import drafts_of, uploaded

VOCAB = ["订单", "退款", "支付", "用户"]


def answer_citing(ids_from_candidates: bool = True, extra_ids: tuple[int, ...] = ()) -> Any:
    def handler(system: str, user: str) -> Any:
        payload = json.loads(user.split("输入：", 1)[1])
        if "candidates" not in payload:
            # 上传源文档时的分组与补全：不做改动
            return {"apis": []}
        ids = [c["id"] for c in payload["candidates"]] if ids_from_candidates else []
        ids += list(extra_ids)
        text = "可以调用 " + "、".join(f"[[{i}]]" for i in ids)
        return {"answer": text, "api_ids": ids}

    return handler


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm(chat_handler=answer_citing(), vocabulary=VOCAB)


@pytest.fixture
def catalog(owned: dict) -> dict:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    order = create_api(c, sid, gid, path="/orders/{id}", name="查询订单", description="查询订单状态")
    refund = create_api(c, sid, gid, method="POST", path="/orders/{id}/refund", name="申请退款", description="退款")
    return {"client": c, "order": order, "refund": refund}


def ask(c: TestClient, question: str, history: list[dict] | None = None) -> dict:
    resp = c.post("/api/qa/ask", json={"question": question, "history": history or []})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_question_retrieves_relevant_api_and_cites_it(catalog: dict, admin: TestClient, make_client) -> None:
    create_user(admin, "viewer", "viewer")

    reply = ask(make_client("viewer"), "怎么退款")

    cited = [c["id"] for c in reply["citations"]]
    assert cited == [catalog["refund"]["id"]], "问退款时不应该检索到和退款无关的查询订单接口"
    [hit] = reply["citations"]
    assert hit["path"] == "/orders/{id}/refund"
    assert hit["method"] == "POST"
    assert hit["system"]["name"] == "订单系统"
    assert f"[[{catalog['refund']['id']}]]" in reply["answer"]


def test_candidates_sent_to_model_are_published_apis(catalog: dict, llm: FakeLlm) -> None:
    ask(catalog["client"], "退款怎么申请")

    _, user = llm.chat_calls[-1]
    payload = json.loads(user.split("输入：", 1)[1])
    assert payload["question"] == "退款怎么申请"
    assert {c["path"] for c in payload["candidates"]} >= {"/orders/{id}/refund"}


def test_fabricated_citations_are_removed(catalog: dict, llm: FakeLlm) -> None:
    llm.chat_handler = answer_citing(extra_ids=(99999,))

    reply = ask(catalog["client"], "订单")

    assert 99999 not in [c["id"] for c in reply["citations"]]
    assert "[[99999]]" not in reply["answer"]


def test_no_candidates_means_no_relevant_api(catalog: dict, llm: FakeLlm) -> None:
    calls_before = len(llm.chat_calls)

    reply = ask(catalog["client"], "怎么申请年假")

    assert reply["answer"] == "没有找到相关接口"
    assert reply["citations"] == []
    assert len(llm.chat_calls) == calls_before, "检索不到候选时不调用对话模型"


def test_model_citing_nothing_means_no_relevant_api(catalog: dict, llm: FakeLlm) -> None:
    llm.chat_handler = answer_citing(ids_from_candidates=False)

    reply = ask(catalog["client"], "订单")

    assert reply["answer"] == "没有找到相关接口"
    assert reply["citations"] == []


def test_drafts_are_not_used(owned: dict) -> None:
    c, sid = owned["client"], owned["system"]["id"]
    uploaded(c, sid, "pay-postman.json")

    reply = ask(c, "支付")

    assert reply["citations"] == []


def test_approved_draft_becomes_answerable(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    doc = uploaded(c, sid, "pay-postman.json")
    draft = drafts_of(c, doc["id"])[("POST", "/payments")]
    api_id = c.post(f"/api/drafts/{draft['id']}/approve", json={"group_id": gid}).json()["api_id"]

    reply = ask(c, "支付")

    assert [x["id"] for x in reply["citations"]] == [api_id]


def test_edits_update_the_index(catalog: dict) -> None:
    c = catalog["client"]
    order = catalog["order"]
    assert ask(c, "用户")["citations"] == []
    keys = ("method", "path", "description", "parameters", "request_body", "responses", "error_codes")
    body = {k: order[k] for k in keys}

    c.put(f"/api/apis/{order['id']}", json={**body, "name": "查询用户", "description": "查询用户资料"})

    assert [x["id"] for x in ask(c, "用户")["citations"]] == [order["id"]]


def test_deprecated_apis_are_flagged(catalog: dict) -> None:
    c = catalog["client"]
    c.post(f"/api/apis/{catalog['order']['id']}/deprecation", json={"deprecated": True})

    reply = ask(c, "订单")

    hit = next(x for x in reply["citations"] if x["id"] == catalog["order"]["id"])
    assert hit["deprecated"] is True


def test_history_is_sent_but_not_stored(catalog: dict, llm: FakeLlm, engine) -> None:
    from sqlalchemy import inspect

    history = [{"role": "user", "content": "怎么查订单"}, {"role": "assistant", "content": "可以调用 [[1]]"}]

    ask(catalog["client"], "那退款呢", history)

    payload = json.loads(llm.chat_calls[-1][1].split("输入：", 1)[1])
    assert payload["history"] == history
    tables = set(inspect(engine).get_table_names())
    assert not any("conversation" in t or "message" in t or "qa" in t for t in tables)


def test_history_helps_retrieval(catalog: dict) -> None:
    history = [{"role": "user", "content": "退款流程是怎样的"}]

    reply = ask(catalog["client"], "需要哪些参数", history)

    assert catalog["refund"]["id"] in [x["id"] for x in reply["citations"]]


def test_admin_rebuilds_index(catalog: dict, admin: TestClient, llm: FakeLlm) -> None:
    resp = admin.post("/api/qa/reindex")

    assert resp.status_code == 200
    assert resp.json()["indexed"] == 2
    assert catalog["order"]["id"] in [x["id"] for x in ask(admin, "订单")["citations"]]


def test_only_admin_can_rebuild(catalog: dict) -> None:
    assert catalog["client"].post("/api/qa/reindex").status_code == 403


def test_question_must_not_be_empty(catalog: dict) -> None:
    assert catalog["client"].post("/api/qa/ask", json={"question": "  ", "history": []}).status_code == 422


def test_requires_login(client: TestClient) -> None:
    assert client.post("/api/qa/ask", json={"question": "x", "history": []}).status_code == 401


class TestWithoutLlm:
    @pytest.fixture
    def llm(self) -> FakeLlm:
        return FakeLlm(configured=set())

    def test_ask_says_not_configured(self, owned: dict) -> None:
        resp = owned["client"].post("/api/qa/ask", json={"question": "订单", "history": []})

        assert resp.status_code == 503
        assert "未配置" in resp.json()["detail"]

    def test_publishing_still_works(self, owned: dict) -> None:
        create_api(owned["client"], owned["system"]["id"], owned["group"]["id"])
