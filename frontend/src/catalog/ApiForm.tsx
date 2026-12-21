import { Button, Card, Col, Form, Input, Row, Select, Space, Switch, type FormInstance } from 'antd'
import { MinusCircleOutlined, PlusOutlined } from '@ant-design/icons'
import { HTTP_METHODS, type ApiContent } from '../api/apis'
import type { Group } from '../api/catalog'

/** 表单内部值：schema 和 example 用 JSON 文本编辑。 */
export interface ApiFormValues {
  group_id?: number
  method: string
  path: string
  name: string
  description: string
  parameters: ApiContent['parameters']
  has_body: boolean
  body_content_type: string
  body_description: string
  body_schema: string
  body_example: string
  responses: { status: string; description: string; content_type: string; schema: string; example: string }[]
  error_codes: ApiContent['error_codes']
}

const toText = (v: unknown) => (v === null || v === undefined ? '' : JSON.stringify(v, null, 2))

function parseJson(text: string, label: string): unknown {
  if (!text.trim()) return null
  try {
    return JSON.parse(text)
  } catch {
    throw new Error(`${label} 不是合法的 JSON`)
  }
}

export function toFormValues(c: ApiContent, groupId?: number): ApiFormValues {
  return {
    group_id: groupId,
    method: c.method,
    path: c.path,
    name: c.name,
    description: c.description,
    parameters: c.parameters,
    has_body: c.request_body !== null,
    body_content_type: c.request_body?.content_type ?? 'application/json',
    body_description: c.request_body?.description ?? '',
    body_schema: toText(c.request_body?.schema),
    body_example: toText(c.request_body?.example),
    responses: c.responses.map((r) => ({
      status: r.status,
      description: r.description,
      content_type: r.content_type ?? '',
      schema: toText(r.schema),
      example: toText(r.example),
    })),
    error_codes: c.error_codes,
  }
}

export const emptyFormValues = (groupId?: number): ApiFormValues =>
  toFormValues(
    {
      method: 'GET',
      path: '',
      name: '',
      description: '',
      parameters: [],
      request_body: null,
      responses: [{ status: '200', description: '成功', content_type: 'application/json', schema: null, example: null }],
      error_codes: [],
    },
    groupId,
  )

/** 把表单值转换成接口需要的结构；JSON 不合法时抛出错误。 */
export function fromFormValues(v: ApiFormValues): ApiContent {
  return {
    method: v.method,
    path: v.path,
    name: v.name,
    description: v.description ?? '',
    parameters: (v.parameters ?? []).map((p) => ({ ...p, required: !!p.required, description: p.description ?? '' })),
    request_body: v.has_body
      ? {
          content_type: v.body_content_type || 'application/json',
          description: v.body_description ?? '',
          schema: parseJson(v.body_schema ?? '', '请求体 Schema') as Record<string, unknown> | null,
          example: parseJson(v.body_example ?? '', '请求体示例'),
        }
      : null,
    responses: (v.responses ?? []).map((r) => ({
      status: r.status,
      description: r.description ?? '',
      content_type: r.content_type || null,
      schema: parseJson(r.schema ?? '', `返回值 ${r.status} 的 Schema`) as Record<string, unknown> | null,
      example: parseJson(r.example ?? '', `返回值 ${r.status} 的示例`),
    })),
    error_codes: (v.error_codes ?? []).map((e) => ({ ...e, message: e.message ?? '', description: e.description ?? '' })),
  }
}

interface Props {
  form: FormInstance<ApiFormValues>
  initialValues: ApiFormValues
  groups?: Group[]
  onFinish: (values: ApiFormValues) => void
}

export default function ApiForm({ form, initialValues, groups, onFinish }: Props) {
  const hasBody = Form.useWatch('has_body', form)
  return (
    <Form form={form} layout="vertical" initialValues={initialValues} onFinish={onFinish}>
      <Row gutter={12}>
        {groups && (
          <Col span={6}>
            <Form.Item name="group_id" label="分组" rules={[{ required: true, message: '请选择分组' }]}>
              <Select options={groups.map((g) => ({ value: g.id, label: g.name }))} />
            </Form.Item>
          </Col>
        )}
        <Col span={4}>
          <Form.Item name="method" label="方法" rules={[{ required: true }]}>
            <Select options={HTTP_METHODS.map((m) => ({ value: m, label: m }))} />
          </Form.Item>
        </Col>
        <Col span={groups ? 14 : 20}>
          <Form.Item name="path" label="路径" rules={[{ required: true, whitespace: true }]}>
            <Input placeholder="/orders/{id}" />
          </Form.Item>
        </Col>
      </Row>
      <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="description" label="描述">
        <Input.TextArea rows={3} />
      </Form.Item>

      <Card size="small" title="请求参数" style={{ marginBottom: 16 }}>
        <Form.List name="parameters">
          {(fields, { add, remove }) => (
            <>
              {fields.map(({ key, name }) => (
                <Space key={key} align="baseline" wrap>
                  <Form.Item name={[name, 'name']} rules={[{ required: true, message: '参数名' }]}>
                    <Input placeholder="参数名" style={{ width: 140 }} />
                  </Form.Item>
                  <Form.Item name={[name, 'location']} initialValue="query">
                    <Select style={{ width: 100 }} options={['path', 'query', 'header', 'cookie'].map((l) => ({ value: l, label: l }))} />
                  </Form.Item>
                  <Form.Item name={[name, 'type']} initialValue="string">
                    <Input placeholder="类型" style={{ width: 100 }} />
                  </Form.Item>
                  <Form.Item name={[name, 'required']} valuePropName="checked" initialValue={false}>
                    <Switch checkedChildren="必填" unCheckedChildren="选填" />
                  </Form.Item>
                  <Form.Item name={[name, 'description']}>
                    <Input placeholder="说明" style={{ width: 260 }} />
                  </Form.Item>
                  <MinusCircleOutlined onClick={() => remove(name)} />
                </Space>
              ))}
              <Button type="dashed" icon={<PlusOutlined />} onClick={() => add()}>添加参数</Button>
            </>
          )}
        </Form.List>
      </Card>

      <Card
        size="small"
        title="请求体"
        style={{ marginBottom: 16 }}
        extra={
          <Form.Item name="has_body" valuePropName="checked" noStyle>
            <Switch checkedChildren="有" unCheckedChildren="无" />
          </Form.Item>
        }
      >
        {hasBody && (
          <>
            <Row gutter={12}>
              <Col span={8}>
                <Form.Item name="body_content_type" label="Content-Type">
                  <Input />
                </Form.Item>
              </Col>
              <Col span={16}>
                <Form.Item name="body_description" label="说明">
                  <Input />
                </Form.Item>
              </Col>
            </Row>
            <Row gutter={12}>
              <Col span={12}>
                <Form.Item name="body_schema" label="Schema（JSON）">
                  <Input.TextArea rows={6} style={{ fontFamily: 'monospace' }} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="body_example" label="示例（JSON）">
                  <Input.TextArea rows={6} style={{ fontFamily: 'monospace' }} />
                </Form.Item>
              </Col>
            </Row>
          </>
        )}
      </Card>

      <Card size="small" title="返回值" style={{ marginBottom: 16 }}>
        <Form.List name="responses">
          {(fields, { add, remove }) => (
            <>
              {fields.map(({ key, name }) => (
                <Card key={key} size="small" style={{ marginBottom: 8 }} extra={<MinusCircleOutlined onClick={() => remove(name)} />}>
                  <Row gutter={12}>
                    <Col span={4}>
                      <Form.Item name={[name, 'status']} label="状态码" rules={[{ required: true }]}>
                        <Input />
                      </Form.Item>
                    </Col>
                    <Col span={6}>
                      <Form.Item name={[name, 'content_type']} label="Content-Type">
                        <Input />
                      </Form.Item>
                    </Col>
                    <Col span={14}>
                      <Form.Item name={[name, 'description']} label="说明">
                        <Input />
                      </Form.Item>
                    </Col>
                  </Row>
                  <Row gutter={12}>
                    <Col span={12}>
                      <Form.Item name={[name, 'schema']} label="Schema（JSON）">
                        <Input.TextArea rows={5} style={{ fontFamily: 'monospace' }} />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name={[name, 'example']} label="示例（JSON）">
                        <Input.TextArea rows={5} style={{ fontFamily: 'monospace' }} />
                      </Form.Item>
                    </Col>
                  </Row>
                </Card>
              ))}
              <Button type="dashed" icon={<PlusOutlined />} onClick={() => add({ status: '', description: '', content_type: 'application/json', schema: '', example: '' })}>
                添加返回值
              </Button>
            </>
          )}
        </Form.List>
      </Card>

      <Card size="small" title="错误码">
        <Form.List name="error_codes">
          {(fields, { add, remove }) => (
            <>
              {fields.map(({ key, name }) => (
                <Space key={key} align="baseline" wrap>
                  <Form.Item name={[name, 'code']} rules={[{ required: true, message: '错误码' }]}>
                    <Input placeholder="错误码" style={{ width: 180 }} />
                  </Form.Item>
                  <Form.Item name={[name, 'message']}>
                    <Input placeholder="错误信息" style={{ width: 200 }} />
                  </Form.Item>
                  <Form.Item name={[name, 'description']}>
                    <Input placeholder="说明" style={{ width: 260 }} />
                  </Form.Item>
                  <MinusCircleOutlined onClick={() => remove(name)} />
                </Space>
              ))}
              <Button type="dashed" icon={<PlusOutlined />} onClick={() => add()}>添加错误码</Button>
            </>
          )}
        </Form.List>
      </Card>
    </Form>
  )
}
