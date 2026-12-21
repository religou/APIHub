import { useCallback, useEffect, useState } from 'react'
import { Alert, App, Button, Card, Popconfirm, Segmented, Space, Table, Tag } from 'antd'
import { Link } from 'react-router-dom'
import { acceptHint, dismissHint, listHints, type DeprecationHint, type HintStatus } from '../api/documents'
import { MethodTag } from '../catalog/ApiView'

const statusLabels: Record<HintStatus, { text: string; color: string }> = {
  pending: { text: '待处理', color: 'gold' },
  accepted: { text: '已设为废弃', color: 'default' },
  dismissed: { text: '已忽略', color: 'blue' },
}

/** 废弃提示：完整文档里缺少的已发布 API，由系统负责人决定是否设为已废弃。 */
export default function HintsPage() {
  const { message } = App.useApp()
  const [filter, setFilter] = useState<HintStatus | 'all'>('pending')
  const [hints, setHints] = useState<DeprecationHint[]>([])
  const [loading, setLoading] = useState(true)

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      setHints(await listHints(filter === 'all' ? undefined : filter))
    } finally {
      setLoading(false)
    }
  }, [filter])

  useEffect(() => {
    reload()
  }, [reload])

  const act = async (action: () => Promise<unknown>, ok: string) => {
    try {
      await action()
      message.success(ok)
      await reload()
    } catch (e) {
      message.error(e instanceof Error ? e.message : '操作失败')
    }
  }

  return (
    <Card
      title="废弃提示"
      extra={
        <Segmented
          value={filter}
          onChange={(v) => setFilter(v as HintStatus | 'all')}
          options={[
            { value: 'pending', label: '待处理' },
            { value: 'all', label: '全部' },
          ]}
        />
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="上传源文档时标明为完整文档，文档里缺少的已发布 API 会出现在这里。API 不会被自动废弃，也不会被删除。"
      />
      <Table<DeprecationHint>
        rowKey="id"
        loading={loading}
        dataSource={hints}
        pagination={{ pageSize: 50 }}
        columns={[
          {
            title: 'API',
            render: (_, h) => (
              <Space>
                <MethodTag method={h.api.method} />
                <Link to={`/apis/${h.api.id}`}>{h.api.path}</Link>
                <span>{h.api.name}</span>
              </Space>
            ),
          },
          { title: '系统', render: (_, h) => h.system.name },
          { title: '来源', render: (_, h) => <Link to={`/documents/${h.document_id}`}>源文档 #{h.document_id}</Link> },
          {
            title: '状态',
            render: (_, h) => (
              <Space direction="vertical" size={0}>
                <Tag color={statusLabels[h.status].color}>{statusLabels[h.status].text}</Tag>
                {h.handled_by && <span style={{ color: '#888' }}>{h.handled_by.display_name}</span>}
              </Space>
            ),
          },
          {
            title: '操作',
            render: (_, h) =>
              h.status === 'pending' && h.can_handle ? (
                <Space>
                  <Popconfirm title="确定把这个 API 设为已废弃吗？" onConfirm={() => act(() => acceptHint(h.id), '已设为废弃')}>
                    <Button danger size="small">设为已废弃</Button>
                  </Popconfirm>
                  <Button size="small" onClick={() => act(() => dismissHint(h.id), '已忽略')}>忽略</Button>
                </Space>
              ) : null,
          },
        ]}
      />
    </Card>
  )
}
