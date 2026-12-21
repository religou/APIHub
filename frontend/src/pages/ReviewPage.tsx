import { useCallback, useEffect, useMemo, useState } from 'react'
import { Alert, App, Button, Card, Col, Empty, Input, List, Modal, Row, Select, Space, Tag, Typography } from 'antd'
import { Link, useSearchParams } from 'react-router-dom'
import { listSystems, type System } from '../api/catalog'
import { approveDraft, listDrafts, rejectDraft, type Draft } from '../api/documents'
import ApiView, { MethodTag } from '../catalog/ApiView'

export default function ReviewPage() {
  const { message } = App.useApp()
  const [params] = useSearchParams()
  const documentId = params.get('document') ? Number(params.get('document')) : undefined
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [systems, setSystems] = useState<System[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [groupId, setGroupId] = useState<number | undefined>()
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const reload = useCallback(async () => {
    const [ds, ss] = await Promise.all([listDrafts({ status: 'pending', document_id: documentId }), listSystems()])
    const reviewable = ds.filter((d) => d.can_review)
    setDrafts(reviewable)
    setSystems(ss)
    setSelectedId((cur) => (cur && reviewable.some((d) => d.id === cur) ? cur : (reviewable[0]?.id ?? null)))
  }, [documentId])

  useEffect(() => {
    reload()
  }, [reload])

  const draft = drafts.find((d) => d.id === selectedId) ?? null
  const groups = useMemo(() => systems.find((s) => s.id === draft?.system?.id)?.groups ?? [], [systems, draft])

  useEffect(() => {
    setGroupId(draft?.group?.id)
  }, [draft])

  const act = async (action: () => Promise<unknown>, ok: string) => {
    setBusy(true)
    try {
      await action()
      message.success(ok)
      await reload()
    } catch (e) {
      message.error(e instanceof Error ? e.message : '操作失败')
    } finally {
      setBusy(false)
    }
  }

  if (drafts.length === 0) {
    return (
      <Card title="审核">
        <Empty description="没有待审核的草稿" />
      </Card>
    )
  }

  return (
    <Row gutter={16}>
      <Col span={8}>
        <Card title={`待审核（${drafts.length}）`} styles={{ body: { padding: 0 } }}>
          <List
            dataSource={drafts}
            renderItem={(d) => (
              <List.Item
                onClick={() => setSelectedId(d.id)}
                style={{ cursor: 'pointer', padding: '10px 16px', background: d.id === selectedId ? '#e6f4ff' : undefined }}
              >
                <List.Item.Meta
                  title={<><MethodTag method={d.method} /><code>{d.path}</code></>}
                  description={
                    <Space size={4}>
                      {d.kind === 'new' ? <Tag color="blue">新增</Tag> : <Tag color="orange">更新</Tag>}
                      <span>{d.system?.name}</span>
                      <span>{d.name}</span>
                    </Space>
                  }
                />
              </List.Item>
            )}
          />
        </Card>
      </Col>
      <Col span={16}>
        {draft && (
          <Card
            title={
              <Space>
                <MethodTag method={draft.method} />
                <code>{draft.path}</code>
                {draft.kind === 'new' ? <Tag color="blue">新增</Tag> : <Tag color="orange">更新</Tag>}
              </Space>
            }
            extra={<Link to={`/documents/${draft.document_id}`}>来源：源文档 #{draft.document_id}</Link>}
          >
            <Space direction="vertical" style={{ width: '100%' }} size="middle">
              {draft.kind === 'update' && draft.api_id && (
                <Alert
                  type="info"
                  showIcon
                  message={<>通过后会覆盖已发布的 <Link to={`/apis/${draft.api_id}`}>{draft.current?.name ?? 'API'}</Link></>}
                />
              )}
              <Typography.Title level={5} style={{ margin: 0 }}>{draft.name}</Typography.Title>
              <ApiView content={draft.content} aiFields={draft.ai_fields} />
              <Space wrap>
                <span>分组：</span>
                <Select
                  style={{ width: 200 }}
                  placeholder={draft.kind === 'new' ? '选择分组（必填）' : '保持原分组'}
                  value={groupId}
                  allowClear={draft.kind === 'update'}
                  onChange={setGroupId}
                  options={groups.map((g) => ({ value: g.id, label: g.name }))}
                />
                <Button
                  type="primary"
                  loading={busy}
                  disabled={draft.kind === 'new' && groupId === undefined}
                  onClick={() => act(() => approveDraft(draft.id, groupId), '已通过并发布')}
                >
                  通过并发布
                </Button>
                <Button danger disabled={busy} onClick={() => setRejecting(true)}>驳回</Button>
              </Space>
            </Space>
          </Card>
        )}
      </Col>
      <Modal
        title="驳回草稿"
        open={rejecting}
        okText="驳回"
        okButtonProps={{ danger: true, disabled: !reason.trim() }}
        onCancel={() => setRejecting(false)}
        onOk={() =>
          draft &&
          act(() => rejectDraft(draft.id, reason.trim()), '已驳回').then(() => {
            setRejecting(false)
            setReason('')
          })
        }
      >
        <Input.TextArea rows={3} placeholder="驳回理由（必填）" value={reason} onChange={(e) => setReason(e.target.value)} />
      </Modal>
    </Row>
  )
}
