import json

import pytest
import yaml
from fastapi.testclient import TestClient
from openapi_spec_validator import validate

from tests.conftest import create_api, create_group, create_user


def _export(c: TestClient, scope: str, id_: int, fmt: str, include_deprecated: bool = False):
    return c.get(
        "/api/export",
        params={"scope": scope, "id": id_, "format": fmt, "include_deprecated": include_deprecated},
    )


@pytest.fixture
def catalog(owned: dict) -> dict:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    refunds = create_group(c, sid, "退款")
    get_order = create_api(c, sid, gid)
    create_api(
        c,
        sid,
        gid,
        method="POST",
        path="/orders",
        name="创建订单",
        request_body={
            "content_type": "application/json",
            "description": "订单信息",
            "schema": {"type": "object", "properties": {"sku": {"type": "string"}}},
            "example": {"sku": "S1"},
        },
    )
    refund = create_api(c, sid, refunds["id"], method="POST", path="/orders/{id}/refund", name="申请退款")
    old = create_api(c, sid, gid, path="/orders/legacy", name="旧接口")
    c.post(f"/api/apis/{old['id']}/deprecation", json={"deprecated": True})
    return {**owned, "refunds": refunds, "get_order": get_order, "refund": refund, "old": old}


def _openapi(resp) -> dict:
    assert resp.status_code == 200, resp.text
    return json.loads(resp.content)


def test_system_export_is_valid_openapi_3(catalog: dict) -> None:
    doc = _openapi(_export(catalog["client"], "system", catalog["system"]["id"], "openapi-json"))

    validate(doc)
    assert doc["openapi"].startswith("3.0")
    assert doc["info"]["title"] == "订单系统"
    assert set(doc["paths"]) == {"/orders/{id}", "/orders", "/orders/{id}/refund"}


def test_openapi_carries_parameters_body_responses_and_tags(catalog: dict) -> None:
    doc = _openapi(_export(catalog["client"], "system", catalog["system"]["id"], "openapi-json"))

    get_op = doc["paths"]["/orders/{id}"]["get"]
    assert get_op["summary"] == "查询订单"
    assert get_op["tags"] == ["订单"]
    assert get_op["parameters"][0] == {
        "name": "id",
        "in": "path",
        "required": True,
        "description": "订单号",
        "schema": {"type": "string"},
    }
    assert get_op["responses"]["200"]["content"]["application/json"]["example"] == {"id": "A001"}
    post_op = doc["paths"]["/orders"]["post"]
    assert post_op["requestBody"]["content"]["application/json"]["schema"]["properties"]["sku"] == {"type": "string"}
    assert doc["paths"]["/orders/{id}/refund"]["post"]["tags"] == ["退款"]


def test_error_codes_are_kept_in_extension(catalog: dict) -> None:
    doc = _openapi(_export(catalog["client"], "api", catalog["get_order"]["id"], "openapi-json"))

    op = doc["paths"]["/orders/{id}"]["get"]
    assert op["x-error-codes"][0]["code"] == "ORDER_NOT_FOUND"


def test_deprecated_excluded_by_default_and_included_on_request(catalog: dict) -> None:
    c, sid = catalog["client"], catalog["system"]["id"]

    without = _openapi(_export(c, "system", sid, "openapi-json"))
    with_dep = _openapi(_export(c, "system", sid, "openapi-json", include_deprecated=True))

    assert "/orders/legacy" not in without["paths"]
    assert with_dep["paths"]["/orders/legacy"]["get"]["deprecated"] is True
    validate(with_dep)


def test_group_export_only_contains_that_group(catalog: dict) -> None:
    doc = _openapi(_export(catalog["client"], "group", catalog["refunds"]["id"], "openapi-json"))

    assert set(doc["paths"]) == {"/orders/{id}/refund"}


def test_single_api_export(catalog: dict) -> None:
    doc = _openapi(_export(catalog["client"], "api", catalog["refund"]["id"], "openapi-json"))

    assert list(doc["paths"]) == ["/orders/{id}/refund"]
    validate(doc)


def test_path_parameters_are_reconciled_with_the_path(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    # 声明了路径里不存在的 id，却没有声明路径里的 itemId
    api = create_api(c, sid, gid, path="/carts/{cartId}/items/{itemId}")

    doc = _openapi(_export(c, "api", api["id"], "openapi-json"))

    validate(doc)
    params = doc["paths"]["/carts/{cartId}/items/{itemId}"]["get"]["parameters"]
    assert {p["name"] for p in params if p["in"] == "path"} == {"cartId", "itemId"}


def test_single_deprecated_api_is_exported_when_asked_directly(catalog: dict) -> None:
    doc = _openapi(_export(catalog["client"], "api", catalog["old"]["id"], "openapi-json"))

    assert list(doc["paths"]) == ["/orders/legacy"]


def test_yaml_export_matches_json(catalog: dict) -> None:
    c, sid = catalog["client"], catalog["system"]["id"]

    resp = _export(c, "system", sid, "openapi-yaml")

    assert resp.status_code == 200
    assert yaml.safe_load(resp.content) == _openapi(_export(c, "system", sid, "openapi-json"))


def test_markdown_export(catalog: dict) -> None:
    resp = _export(catalog["client"], "system", catalog["system"]["id"], "markdown")

    assert resp.status_code == 200
    text = resp.content.decode("utf-8")
    assert text.startswith("# 订单系统")
    assert "## 订单" in text and "## 退款" in text
    assert "GET /orders/{id}" in text
    assert "ORDER_NOT_FOUND" in text
    assert "| id | path |" in text
    assert "/orders/legacy" not in text


def test_download_has_filename(catalog: dict) -> None:
    resp = _export(catalog["client"], "system", catalog["system"]["id"], "markdown")

    assert "attachment" in resp.headers["content-disposition"]
    assert ".md" in resp.headers["content-disposition"]


def test_viewer_can_export(catalog: dict, admin: TestClient, make_client) -> None:
    create_user(admin, "viewer", "viewer")

    assert _export(make_client("viewer"), "system", catalog["system"]["id"], "markdown").status_code == 200


def test_unknown_target_is_404(admin: TestClient) -> None:
    assert _export(admin, "system", 999, "markdown").status_code == 404


def test_bad_format_is_422(catalog: dict) -> None:
    assert _export(catalog["client"], "system", catalog["system"]["id"], "pdf").status_code == 422
