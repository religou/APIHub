import { useEffect, useState } from 'react'
import { Card, Empty, List, Space, Tag, Typography } from 'antd'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Ref } from '../api/apis'
import { MethodTag } from '../catalog/ApiView'

interface SearchHit {
  id: number
  method: string
  path: string
  name: string
  description: string
  deprecated: boolean
  system: Ref
  group: Ref
}

export default function SearchPage() {
  const [params] = useSearchParams()
  const q = params.get('q') ?? ''
  const [hits, setHits] = useState<SearchHit[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!q.trim()) {
      setHits([])
      return
    }
    setLoading(true)
    api<SearchHit[]>(`/search?q=${encodeURIComponent(q)}`)
      .then(setHits)
      .finally(() => setLoading(false))
  }, [q])

  return (
    <Card title={`搜索：${q}`}>
      <List
        loading={loading}
        dataSource={hits}
        locale={{ emptyText: <Empty description="没有找到匹配的 API" /> }}
        renderItem={(h) => (
          <List.Item>
            <List.Item.Meta
              title={
                <Space>
                  <MethodTag method={h.method} />
                  <Link to={`/apis/${h.id}`} style={{ textDecoration: h.deprecated ? 'line-through' : undefined }}>
                    {h.path}
                  </Link>
                  <span>{h.name}</span>
                  {h.deprecated && <Tag>已废弃</Tag>}
                </Space>
              }
              description={
                <Space direction="vertical" size={0}>
                  <Typography.Text type="secondary">
                    {h.system.name} / {h.group.name}
                  </Typography.Text>
                  {h.description && <Typography.Text ellipsis>{h.description}</Typography.Text>}
                </Space>
              }
            />
          </List.Item>
        )}
      />
    </Card>
  )
}
