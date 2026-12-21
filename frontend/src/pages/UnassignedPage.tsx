import { useCallback, useEffect, useState } from 'react'
import { Alert, App, Button, Card, Select, Space, Table, Typography } from 'antd'
import { Link } from 'react-router-dom'
import { listSystems, type System } from '../api/catalog'
import { assignDraft, listUnassignedDrafts, type Draft } from '../api/documents'
import { MethodTag } from '../catalog/ApiView'

/** 未归属区：AI 判断不出系统的草稿，由平台管理员指定系统后进入该系统的审核队列。 */
export default function UnassignedPage() {
  const { message } = App.useApp()
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [systems, setSystems] = useState<System[]>([])
  const [choice, setChoice] = useState<Record<number, number>>({})
  const [loading, setLoading] = useState(true)

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      const [ds, ss] = await Promise.all([listUnassignedDrafts(), listSystems()])
      setDrafts(ds)
      setSystems(ss)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    reload()
  }, [reload])

  const assign = async (draft: Draft) => {
    const systemId = choice[draft.id]
    try {
      const updated = await assignDraft(draft.id, systemId)
      message.success(`已归入${updated.system?.name}，${updated.kind === 'update' ? '将更新已有 API' : '为新增 API'}`)
      await reload()
    } catch (e) {
      message.error(e instanceof Error ? e.message : '操作失败')
    }
  }

  return (
    <Card title={`未归属的草稿（${drafts.length}）`}>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="不指定系统上传源文档时，AI 判断不出归属的 API 会放在这里。指定系统后，草稿进入该系统的审核队列，并重新判断是新增还是更新。"
      />
      <Table<Draft>
        rowKey="id"
        loading={loading}
        dataSource={drafts}
        pagination={{ pageSize: 50 }}
        columns={[
          { title: '接口', render: (_, d) => <Space><MethodTag method={d.method} /><code>{d.path}</code></Space> },
          { title: '名称', dataIndex: 'name' },
          {
            title: '来源',
            render: (_, d) => <Link to={`/documents/${d.document_id}`}>源文档 #{d.document_id}</Link>,
          },
          {
            title: '指定系统',
            render: (_, d) => (
              <Space>
                <Select
                  style={{ width: 200 }}
                  placeholder="选择系统"
                  value={choice[d.id]}
                  onChange={(v) => setChoice((c) => ({ ...c, [d.id]: v }))}
                  options={systems.map((s) => ({ value: s.id, label: s.name }))}
                />
                <Button type="primary" disabled={choice[d.id] === undefined} onClick={() => assign(d)}>
                  确定
                </Button>
              </Space>
            ),
          },
        ]}
      />
      {drafts.length === 0 && !loading && <Typography.Text type="secondary">没有未归属的草稿。</Typography.Text>}
    </Card>
  )
}
