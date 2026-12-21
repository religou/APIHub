import { useCallback, useEffect, useState } from 'react'
import {
    App,
    Button,
    Card,
    Checkbox,
    Form,
    Select,
    Space,
    Table,
    Tag,
    Tooltip,
    Typography,
    Upload,
} from 'antd'
import { UploadOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { listSystems, type System } from '../api/catalog'
import { useAuth } from '../auth'

/** 下拉框里"不指定系统"的取值 */
const AUTO = 0
import {
    documentFileUrl,
    documentStatusLabels,
    listDocuments,
    reprocessDocument,
    uploadDocument,
    type SourceDocument,
} from '../api/documents'

export const ACCEPTED = '.json,.yaml,.yml,.md,.markdown,.docx,.pdf'

export default function DocumentsPage() {
    const { message } = App.useApp()
    const [docs, setDocs] = useState<SourceDocument[]>([])
    const [systems, setSystems] = useState<System[]>([])
    const [loading, setLoading] = useState(true)
    const [file, setFile] = useState<File | null>(null)
    const [systemId, setSystemId] = useState<number | null>(null)
    const isAdmin = useAuth().user?.role === 'platform_admin'
    const [uploading, setUploading] = useState(false)
    const [isComplete, setIsComplete] = useState(false)

    const reload = useCallback(async () => {
        setLoading(true)
        try {
            setDocs(await listDocuments())
        } finally {
            setLoading(false)
        }
    }, [])

    useEffect(() => {
        reload()
        listSystems().then((all) => setSystems(all.filter((s) => s.can_manage)))
    }, [reload])

    // 有整理中的源文档时定时刷新
    useEffect(() => {
        if (!docs.some((d) => d.status === 'processing')) return
        const timer = setInterval(reload, 3000)
        return () => clearInterval(timer)
    }, [docs, reload])

    const submit = async () => {
        if (!file) return
        setUploading(true)
        try {
            await uploadDocument(
                file,
                systemId === AUTO ? null : systemId,
                isComplete && systemId !== AUTO,
            )
            message.success('已上传，正在后台整理')
            setFile(null)
            await reload()
        } catch (e) {
            message.error(e instanceof Error ? e.message : '上传失败')
        } finally {
            setUploading(false)
        }
    }

    return (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Card title="上传源文档">
                <Form layout="inline" onFinish={submit}>
                    <Form.Item label="系统" required>
                        <Select
                            style={{ width: 220 }}
                            placeholder="选择你负责的系统"
                            value={systemId ?? undefined}
                            onChange={setSystemId}
                            options={[
                                ...(isAdmin
                                    ? [
                                          {
                                              value: AUTO,
                                              label: '不指定（由 AI 判断归属）',
                                          },
                                      ]
                                    : []),
                                ...systems.map((s) => ({
                                    value: s.id,
                                    label: s.name,
                                })),
                            ]}
                        />
                    </Form.Item>
                    <Form.Item>
                        <Upload
                            accept={ACCEPTED}
                            maxCount={1}
                            beforeUpload={(f) => {
                                setFile(f)
                                return false
                            }}
                            onRemove={() => setFile(null)}
                            fileList={
                                file
                                    ? [
                                          {
                                              uid: '1',
                                              name: file.name,
                                              status: 'done',
                                          },
                                      ]
                                    : []
                            }>
                            <Button icon={<UploadOutlined />}>选择文件</Button>
                        </Upload>
                    </Form.Item>
                    <Form.Item>
                        <Tooltip title="勾选后，平台会对比这份文档和系统里已发布的 API，文档里缺少的 API 会生成废弃提示">
                            <Checkbox
                                checked={isComplete && systemId !== AUTO}
                                disabled={
                                    systemId === null || systemId === AUTO
                                }
                                onChange={(e) =>
                                    setIsComplete(e.target.checked)
                                }>
                                这是该系统的完整文档
                            </Checkbox>
                        </Tooltip>
                    </Form.Item>
                    <Form.Item>
                        <Button
                            type="primary"
                            htmlType="submit"
                            disabled={!file || systemId === null}
                            loading={uploading}>
                            上传并整理
                        </Button>
                    </Form.Item>
                </Form>
                <Typography.Paragraph
                    type="secondary"
                    style={{ marginTop: 12, marginBottom: 0 }}>
                    结构化规范：OpenAPI 3.x、Swagger 2.0（JSON/YAML）、Postman
                    Collection
                    v2.1，由程序直接解析。非结构化文档：Word（.docx）、
                    带文字层的 PDF、Markdown，由 AI
                    提取，需要先配置对话模型；扫描版 PDF
                    暂不支持。整理结果会生成草稿，审核通过后才会发布。
                </Typography.Paragraph>
            </Card>
            <Card title="源文档">
                <Table<SourceDocument>
                    rowKey="id"
                    loading={loading}
                    dataSource={docs}
                    pagination={{ pageSize: 20 }}
                    columns={[
                        {
                            title: '文件',
                            dataIndex: 'filename',
                            render: (v: string, d) => (
                                <Link to={`/documents/${d.id}`}>{v}</Link>
                            ),
                        },
                        {
                            title: '系统',
                            render: (_, d) =>
                                d.system?.name ?? <Tag>未指定</Tag>,
                        },
                        {
                            title: '状态',
                            render: (_, d) => {
                                const s = documentStatusLabels[d.status]
                                const tag = <Tag color={s.color}>{s.text}</Tag>
                                return d.error ? (
                                    <Tooltip title={d.error}>{tag}</Tooltip>
                                ) : (
                                    tag
                                )
                            },
                        },
                        {
                            title: '草稿',
                            render: (_, d) =>
                                `${d.pending_count} 待审 / 共 ${d.draft_count}`,
                        },
                        {
                            title: '上传人',
                            render: (_, d) => d.uploader?.display_name ?? '—',
                        },
                        {
                            title: '上传时间',
                            dataIndex: 'created_at',
                            render: (v: string) =>
                                new Date(v).toLocaleString('zh-CN'),
                        },
                        {
                            title: '操作',
                            render: (_, d) => (
                                <Space>
                                    <a href={documentFileUrl(d.id)}>下载原件</a>
                                    {d.can_manage &&
                                        d.status !== 'processing' && (
                                            <Typography.Link
                                                onClick={() =>
                                                    reprocessDocument(d.id)
                                                        .then(() =>
                                                            message.success(
                                                                '已重新开始整理',
                                                            ),
                                                        )
                                                        .then(reload)
                                                        .catch((e) =>
                                                            message.error(
                                                                e.message,
                                                            ),
                                                        )
                                                }>
                                                重新整理
                                            </Typography.Link>
                                        )}
                                </Space>
                            ),
                        },
                    ]}
                />
            </Card>
        </Space>
    )
}
