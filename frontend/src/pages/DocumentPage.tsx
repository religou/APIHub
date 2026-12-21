import { useCallback, useEffect, useState } from 'react'
import { Alert, Button, Card, Descriptions, List, Result, Space, Spin, Table, Tag } from 'antd'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import {
  documentFileUrl,
  documentStatusLabels,
  draftStatusLabels,
  getDocument,
  listDrafts,
  type Draft,
  type SourceDocument,
} from '../api/documents'
import { useAuth } from '../auth'
import { MethodTag } from '../catalog/ApiView'

export default function DocumentPage() {
  const id = Number(useParams().documentId)
  const { user } = useAuth()
  const [doc, setDoc] = useState<SourceDocument | null>(null)
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [error, setError] = useState<number | null>(null)

  const reload = useCallback(async () => {
    try {
      const d = await getDocument(id)
      setDoc(d)
      if (user?.role !== 'viewer') setDrafts(await listDrafts({ document_id: id }))
    } catch (e) {
      setError(e instanceof ApiError ? e.status : 500)
    }
  }, [id, user])

  useEffect(() => {
    reload()
  }, [reload])

  useEffect(() => {
    if (doc?.status !== 'processing') return
    const timer = setInterval(reload, 3000)
    return () => clearInterval(timer)
  }, [doc, reload])

  if (error === 404) return <Result status="404" title="源文档不存在" />
  if (error) return <Result status="error" title="加载失败" />
  if (!doc) return <Spin style={{ display: 'block', marginTop: 80 }} />

  const s = documentStatusLabels[doc.status]
  return (
    <Space direction="vertical" style={{ width: '100%' }} size="middle">
      <Card title={`源文档：${doc.filename}`} extra={<Button href={documentFileUrl(doc.id)}>下载原件</Button>}>
        <Descriptions column={2}>
          <Descriptions.Item label="系统">{doc.system?.name ?? '未指定'}</Descriptions.Item>
          <Descriptions.Item label="状态"><Tag color={s.color}>{s.text}</Tag></Descriptions.Item>
          <Descriptions.Item label="上传人">{doc.uploader?.display_name ?? '—'}</Descriptions.Item>
          <Descriptions.Item label="上传时间">{new Date(doc.created_at).toLocaleString('zh-CN')}</Descriptions.Item>
          <Descriptions.Item label="大小">{(doc.size / 1024).toFixed(1)} KB</Descriptions.Item>
          <Descriptions.Item label="草稿">{doc.pending_count} 待审 / 共 {doc.draft_count}</Descriptions.Item>
        </Descriptions>
        {doc.error && <Alert type="error" showIcon message="整理失败" description={doc.error} />}
        {doc.item_errors.length > 0 && (
          <Alert
            type="warning"
            showIcon
            style={{ marginTop: 12 }}
            message={`${doc.item_errors.length} 个条目无法解析，其余条目已正常生成草稿`}
            description={<List size="small" dataSource={doc.item_errors} renderItem={(e) => <List.Item>{e}</List.Item>} />}
          />
        )}
      </Card>
      {user?.role !== 'viewer' && (
        <Card title="产出的草稿">
          <Table<Draft>
            rowKey="id"
            dataSource={drafts}
            pagination={false}
            columns={[
              { title: '接口', render: (_, d) => <><MethodTag method={d.method} /><code>{d.path}</code></> },
              { title: '名称', dataIndex: 'name' },
              { title: '类型', render: (_, d) => (d.kind === 'new' ? <Tag color="blue">新增</Tag> : <Tag color="orange">更新</Tag>) },
              {
                title: '状态',
                render: (_, d) => {
                  const st = draftStatusLabels[d.status]
                  return (
                    <Space direction="vertical" size={0}>
                      <Tag color={st.color}>{st.text}</Tag>
                      {d.reject_reason && <span style={{ color: '#cf1322' }}>理由：{d.reject_reason}</span>}
                    </Space>
                  )
                },
              },
              {
                title: '',
                render: (_, d) =>
                  d.status === 'approved' && d.api_id ? (
                    <Link to={`/apis/${d.api_id}`}>查看已发布</Link>
                  ) : d.status === 'pending' && d.can_review ? (
                    <Link to={`/review?document=${d.document_id}`}>去审核</Link>
                  ) : null,
              },
            ]}
          />
        </Card>
      )}
    </Space>
  )
}
