import type { ReactNode } from 'react'
import { Card, Descriptions, Empty, Space, Table, Tag, Tooltip, Typography } from 'antd'
import { RobotOutlined } from '@ant-design/icons'
import type { ApiContent } from '../api/apis'

export const methodColors: Record<string, string> = {
  GET: 'green',
  POST: 'blue',
  PUT: 'orange',
  PATCH: 'gold',
  DELETE: 'red',
}

export function MethodTag({ method }: { method: string }) {
  return <Tag color={methodColors[method] ?? 'default'} style={{ fontFamily: 'monospace' }}>{method}</Tag>
}

/** AI 生成标记：标在由 AI 补全、未经人工修改的内容上。 */
export function AiMark({ field, aiFields }: { field: string; aiFields: string[] }) {
  if (!aiFields.includes(field)) return null
  return (
    <Tooltip title="这部分内容由 AI 生成，没有源文档原文依据">
      <Tag icon={<RobotOutlined />} color="purple" style={{ marginLeft: 8 }}>AI 生成</Tag>
    </Tooltip>
  )
}

function Json({ value }: { value: unknown }) {
  if (value === null || value === undefined) return null
  return (
    <pre style={{ background: '#fafafa', padding: 12, borderRadius: 6, margin: 0, maxHeight: 360, overflow: 'auto' }}>
      {JSON.stringify(value, null, 2)}
    </pre>
  )
}

function Section({ title, field, aiFields, children }: { title: string; field: string; aiFields: string[]; children: ReactNode }) {
  return (
    <Card size="small" title={<>{title}<AiMark field={field} aiFields={aiFields} /></>}>
      {children}
    </Card>
  )
}

/** 只读展示一个 API 的内容。详情页和审核页共用。 */
export default function ApiView({ content, aiFields = [] }: { content: ApiContent; aiFields?: string[] }) {
  return (
    <Space direction="vertical" style={{ width: '100%' }} size="middle">
      <Section title="描述" field="description" aiFields={aiFields}>
        <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{content.description || '—'}</Typography.Paragraph>
      </Section>
      <Section title="请求参数" field="parameters" aiFields={aiFields}>
        {content.parameters.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无参数" />
        ) : (
          <Table
            size="small"
            rowKey={(p) => `${p.location}:${p.name}`}
            pagination={false}
            dataSource={content.parameters}
            columns={[
              { title: '参数名', dataIndex: 'name', render: (v: string) => <code>{v}</code> },
              { title: '位置', dataIndex: 'location' },
              { title: '类型', dataIndex: 'type' },
              { title: '必填', dataIndex: 'required', render: (v: boolean) => (v ? '是' : '否') },
              { title: '说明', dataIndex: 'description' },
            ]}
          />
        )}
      </Section>
      <Section title="请求体" field="request_body" aiFields={aiFields}>
        {content.request_body ? (
          <Space direction="vertical" style={{ width: '100%' }}>
            <Descriptions size="small" column={2}>
              <Descriptions.Item label="Content-Type">{content.request_body.content_type}</Descriptions.Item>
              <Descriptions.Item label="说明">{content.request_body.description || '—'}</Descriptions.Item>
            </Descriptions>
            {content.request_body.schema && <><Typography.Text strong>Schema</Typography.Text><Json value={content.request_body.schema} /></>}
            {content.request_body.example != null && <><Typography.Text strong>示例</Typography.Text><Json value={content.request_body.example} /></>}
          </Space>
        ) : (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无请求体" />
        )}
      </Section>
      <Section title="返回值" field="responses" aiFields={aiFields}>
        {content.responses.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="未描述返回值" />
        ) : (
          <Space direction="vertical" style={{ width: '100%' }}>
            {content.responses.map((r) => (
              <Card key={r.status} size="small" type="inner" title={<><Tag>{r.status}</Tag>{r.description}</>} extra={r.content_type}>
                {r.schema && <><Typography.Text strong>Schema</Typography.Text><Json value={r.schema} /></>}
                {r.example != null && <><Typography.Text strong>示例</Typography.Text><Json value={r.example} /></>}
              </Card>
            ))}
          </Space>
        )}
      </Section>
      <Section title="错误码" field="error_codes" aiFields={aiFields}>
        {content.error_codes.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无错误码" />
        ) : (
          <Table
            size="small"
            rowKey="code"
            pagination={false}
            dataSource={content.error_codes}
            columns={[
              { title: '错误码', dataIndex: 'code', render: (v: string) => <code>{v}</code> },
              { title: '错误信息', dataIndex: 'message' },
              { title: '说明', dataIndex: 'description' },
            ]}
          />
        )}
      </Section>
    </Space>
  )
}
