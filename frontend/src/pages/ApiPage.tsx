import { useCallback, useEffect, useState } from 'react'
import { Alert, Breadcrumb, Card, Result, Space, Spin, Tabs, Tag, Timeline, Typography } from 'antd'
import { Link, useParams } from 'react-router-dom'
import { getApi, listRevisions, type ApiDetail, type Revision } from '../api/apis'
import { ApiError } from '../api/client'
import ApiView, { AiMark, MethodTag } from '../catalog/ApiView'

export const revisionLabels: Record<Revision['kind'], string> = {
  created: '新建',
  updated: '修改',
  moved: '移动分组',
  deprecated: '设为已废弃',
  undeprecated: '取消废弃',
}

export function useApiDetail(apiId: number) {
  const [api, setApi] = useState<ApiDetail | null>(null)
  const [revisions, setRevisions] = useState<Revision[]>([])
  const [error, setError] = useState<number | null>(null)
  const reload = useCallback(async () => {
    try {
      const [a, r] = await Promise.all([getApi(apiId), listRevisions(apiId)])
      setApi(a)
      setRevisions(r)
      setError(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.status : 500)
    }
  }, [apiId])
  useEffect(() => {
    reload()
  }, [reload])
  return { api, revisions, error, reload }
}

export function RevisionTimeline({ revisions }: { revisions: Revision[] }) {
  return (
    <Timeline
      items={revisions.map((r) => ({
        key: r.id,
        children: (
          <Space direction="vertical" size={0}>
            <span>
              <Tag>{revisionLabels[r.kind]}</Tag>
              {new Date(r.created_at).toLocaleString('zh-CN')}
            </span>
            <Typography.Text type="secondary">
              {r.actor ? r.actor.display_name : '系统'}
              {r.source_document_id ? `，来自源文档 #${r.source_document_id}` : '，手工操作'}
            </Typography.Text>
          </Space>
        ),
      }))}
    />
  )
}

export default function ApiPage() {
  const apiId = Number(useParams().apiId)
  const { api, revisions, error } = useApiDetail(apiId)

  if (error === 404) return <Result status="404" title="API 不存在" />
  if (error) return <Result status="error" title="加载失败" />
  if (!api) return <Spin style={{ display: 'block', marginTop: 80 }} />

  return (
    <Space direction="vertical" style={{ width: '100%' }} size="middle">
      <Breadcrumb
        items={[
          { title: <Link to={`/systems/${api.system.id}`}>{api.system.name}</Link> },
          { title: api.group.name },
          { title: api.name },
        ]}
      />
      <Card>
        <Space direction="vertical" size={4}>
          <Typography.Title level={4} style={{ margin: 0 }}>
            {api.name}
            <AiMark field="name" aiFields={api.ai_fields} />
            {api.deprecated && <Tag color="default" style={{ marginLeft: 8 }}>已废弃</Tag>}
          </Typography.Title>
          <span>
            <MethodTag method={api.method} />
            <Typography.Text code copyable style={{ fontSize: 15 }}>{api.path}</Typography.Text>
          </span>
        </Space>
        {api.deprecated && <Alert type="warning" showIcon message="这个 API 已废弃，不应再被调用" style={{ marginTop: 16 }} />}
      </Card>
      <Tabs
        items={[
          { key: 'doc', label: '文档', children: <ApiView content={api} aiFields={api.ai_fields} /> },
          { key: 'history', label: `修订历史（${revisions.length}）`, children: <Card><RevisionTimeline revisions={revisions} /></Card> },
        ]}
      />
    </Space>
  )
}
