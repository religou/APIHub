from fastapi.testclient import TestClient

from tests.conftest import create_api, create_group, create_system, create_user


def _search(c: TestClient, q: str) -> list[dict]:
    resp = c.get("/api/search", params={"q": q})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _paths(results: list[dict]) -> set[str]:
    return {r["path"] for r in results}


def _seed(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    create_api(c, sid, gid, path="/orders/{id}", name="查询订单", description="按订单号查询订单详情")
    create_api(
        c, sid, gid, method="POST", path="/orders/{id}/refund", name="申请退款", description="对已支付订单发起退款"
    )
    create_api(c, sid, gid, path="/refunds", name="退款列表", description="分页列出退款记录")
    create_api(c, sid, gid, path="/coupons", name="优惠券", description="列出可用优惠券")


def test_search_by_path_fragment(owned: dict) -> None:
    _seed(owned)

    assert _paths(_search(owned["client"], "/refund")) == {"/orders/{id}/refund", "/refunds"}


def test_search_by_chinese_name(owned: dict) -> None:
    _seed(owned)

    assert _paths(_search(owned["client"], "退款")) == {"/orders/{id}/refund", "/refunds"}


def test_search_by_description(owned: dict) -> None:
    _seed(owned)

    assert _paths(_search(owned["client"], "分页")) == {"/refunds"}


def test_search_is_case_insensitive(owned: dict) -> None:
    _seed(owned)

    assert _paths(_search(owned["client"], "/COUPONS")) == {"/coupons"}


def test_results_show_system_group_and_deprecation(owned: dict) -> None:
    c = owned["client"]
    api = create_api(c, owned["system"]["id"], owned["group"]["id"], path="/legacy", name="旧接口")
    c.post(f"/api/apis/{api['id']}/deprecation", json={"deprecated": True})

    [hit] = _search(c, "legacy")

    assert hit["system"]["name"] == "订单系统"
    assert hit["group"]["name"] == "订单"
    assert hit["deprecated"] is True
    assert hit["method"] == "GET"
    assert hit["id"] == api["id"]


def test_deprecated_results_come_last(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    old = create_api(c, sid, gid, path="/a/orders", name="旧订单")
    create_api(c, sid, gid, path="/b/orders", name="新订单")
    c.post(f"/api/apis/{old['id']}/deprecation", json={"deprecated": True})

    assert [r["path"] for r in _search(c, "orders")] == ["/b/orders", "/a/orders"]


def test_search_spans_systems(owned: dict, admin: TestClient) -> None:
    _seed(owned)
    other = create_system(admin, "支付系统")
    group = create_group(admin, other["id"], "通用")
    create_api(admin, other["id"], group["id"], path="/payments/refund", name="支付退款", description="")

    results = _search(owned["client"], "/refund")

    assert {r["system"]["name"] for r in results} == {"订单系统", "支付系统"}


def test_wildcard_characters_are_literal(owned: dict) -> None:
    c, sid, gid = owned["client"], owned["system"]["id"], owned["group"]["id"]
    create_api(c, sid, gid, path="/a_b", name="下划线")
    create_api(c, sid, gid, path="/axb", name="普通")

    assert _paths(_search(c, "a_b")) == {"/a_b"}
    assert _search(c, "%") == []


def test_blank_query_returns_nothing(owned: dict) -> None:
    _seed(owned)

    assert _search(owned["client"], "   ") == []


def test_viewer_can_search(owned: dict, admin: TestClient, make_client) -> None:
    _seed(owned)
    create_user(admin, "viewer", "viewer")

    assert len(_search(make_client("viewer"), "订单")) >= 2


def test_search_requires_login(client: TestClient) -> None:
    assert client.get("/api/search", params={"q": "x"}).status_code == 401
