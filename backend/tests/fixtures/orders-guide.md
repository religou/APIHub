# 订单系统接口说明

本文档说明订单系统对外提供的接口。所有接口返回 JSON。

## 订单

### GET /orders/{id} 查询订单

按订单号查询订单详情。

| 参数 | 位置 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | path | 是 | 订单号 |

返回示例：

```json
{"id": "A001", "status": "PAID"}
```

### DELETE /orders/{id} 取消订单

只有未支付的订单可以取消。

## 退款

### POST /orders/{id}/refund 申请退款

请求体：

```json
{"reason": "不想要了"}
```

错误码：

- REFUND_NOT_ALLOWED：当前状态不允许退款
