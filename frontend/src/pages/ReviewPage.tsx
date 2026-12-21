import { useCallback, useEffect, useMemo, useState } from 'react'
import {
    Alert,
    App,
    Button,
    Card,
    Checkbox,
    Col,
    Empty,
    Form,
    Input,
    List,
    Modal,
    Row,
    Select,
    Space,
    Tabs,
    Tag,
    Typography,
} from 'antd'
import { Link, useSearchParams } from 'react-router-dom'
import type { ApiContent } from '../api/apis'
import { listSystems, type System } from '../api/catalog'
import {
    approveDraft,
    batchApprove,
    listDrafts,
    rejectDraft,
    type Draft,
} from '../api/documents'
import ApiForm, {
    fromFormValues,
    toFormValues,
    type ApiFormValues,
} from '../catalog/ApiForm'
import ApiView, { MethodTag } from '../catalog/ApiView'
import DraftDiff from '../catalog/DraftDiff'

function KindTag({ kind }: { kind: Draft['kind'] }) {
    return kind === 'new' ? (
        <Tag color="blue">新增</Tag>
    ) : (
        <Tag color="orange">更新</Tag>
    )
}

export default function ReviewPage() {
    const { message, modal } = App.useApp()
    const [params] = useSearchParams()
    const documentId = params.get('document')
        ? Number(params.get('document'))
        : undefined
    const [drafts, setDrafts] = useState<Draft[]>([])
    const [systems, setSystems] = useState<System[]>([])
    const [selectedId, setSelectedId] = useState<number | null>(null)
    const [checked, setChecked] = useState<number[]>([])
    const [groupId, setGroupId] = useState<number | undefined>()
    const [tab, setTab] = useState('diff')
    const [rejecting, setRejecting] = useState(false)
    const [reason, setReason] = useState('')
    const [busy, setBusy] = useState(false)
    const [form] = Form.useForm<ApiFormValues>()

    const reload = useCallback(async () => {
        const [ds, ss] = await Promise.all([
            listDrafts({ status: 'pending', document_id: documentId }),
            listSystems(),
        ])
        const reviewable = ds.filter((d) => d.can_review)
        setDrafts(reviewable)
        setSystems(ss)
        setChecked((cur) =>
            cur.filter((id) => reviewable.some((d) => d.id === id)),
        )
        setSelectedId((cur) =>
            cur && reviewable.some((d) => d.id === cur)
                ? cur
                : (reviewable[0]?.id ?? null),
        )
    }, [documentId])

    useEffect(() => {
        reload()
    }, [reload])

    const draft = drafts.find((d) => d.id === selectedId) ?? null
    const groups = useMemo(
        () => systems.find((s) => s.id === draft?.system?.id)?.groups ?? [],
        [systems, draft],
    )

    useEffect(() => {
        setGroupId(draft?.group?.id)
        setTab(draft?.kind === 'update' ? 'diff' : 'content')
        if (draft) form.setFieldsValue(toFormValues(draft.content))
    }, [draft, form])

    const act = async (action: () => Promise<unknown>, ok: string) => {
        setBusy(true)
        try {
            await action()
            message.success(ok)
            await reload()
            return true
        } catch (e) {
            message.error(e instanceof Error ? e.message : '操作失败')
            return false
        } finally {
            setBusy(false)
        }
    }

    const approveCurrent = async () => {
        if (!draft) return
        let edited: ApiContent | undefined
        if (tab === 'edit') {
            try {
                await form.validateFields()
                edited = fromFormValues(form.getFieldsValue(true))
            } catch (e) {
                message.error(
                    e instanceof Error ? e.message : '请先修正表单中的错误',
                )
                return
            }
        }
        await act(() => approveDraft(draft.id, groupId, edited), '已通过并发布')
    }

    const approveChecked = () =>
        act(async () => {
            const results = await batchApprove(checked)
            const failed = results.filter((r) => !r.ok)
            if (failed.length > 0) {
                modal.warning({
                    title: `${results.length - failed.length} 个已通过，${failed.length} 个未通过`,
                    content: (
                        <List
                            size="small"
                            dataSource={failed}
                            renderItem={(r) => {
                                const d = drafts.find(
                                    (x) => x.id === r.draft_id,
                                )
                                return (
                                    <List.Item>
                                        {d
                                            ? `${d.method} ${d.path}`
                                            : `#${r.draft_id}`}
                                        ：{r.error}
                                    </List.Item>
                                )
                            }}
                        />
                    ),
                })
            }
        }, '批量审核完成')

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
                <Card
                    title={`待审核（${drafts.length}）`}
                    styles={{ body: { padding: 0 } }}
                    extra={
                        <Space>
                            <Checkbox
                                checked={checked.length === drafts.length}
                                indeterminate={
                                    checked.length > 0 &&
                                    checked.length < drafts.length
                                }
                                onChange={(e) =>
                                    setChecked(
                                        e.target.checked
                                            ? drafts.map((d) => d.id)
                                            : [],
                                    )
                                }>
                                全选
                            </Checkbox>
                            <Button
                                size="small"
                                type="primary"
                                disabled={checked.length === 0 || busy}
                                onClick={approveChecked}>
                                批量通过（{checked.length}）
                            </Button>
                        </Space>
                    }>
                    <List
                        dataSource={drafts}
                        renderItem={(d) => (
                            <List.Item
                                onClick={() => setSelectedId(d.id)}
                                style={{
                                    cursor: 'pointer',
                                    padding: '10px 16px',
                                    background:
                                        d.id === selectedId
                                            ? '#e6f4ff'
                                            : undefined,
                                }}>
                                <Checkbox
                                    checked={checked.includes(d.id)}
                                    onClick={(e) => e.stopPropagation()}
                                    onChange={(e) =>
                                        setChecked((cur) =>
                                            e.target.checked
                                                ? [...cur, d.id]
                                                : cur.filter((x) => x !== d.id),
                                        )
                                    }
                                    style={{ marginRight: 12 }}
                                />
                                <List.Item.Meta
                                    title={
                                        <>
                                            <MethodTag method={d.method} />
                                            <code>{d.path}</code>
                                        </>
                                    }
                                    description={
                                        <Space size={4} wrap>
                                            <KindTag kind={d.kind} />
                                            <span>{d.system?.name}</span>
                                            <span>{d.name}</span>
                                            {!d.group && d.proposed_group && (
                                                <Tag color="purple">
                                                    新分组：{d.proposed_group}
                                                </Tag>
                                            )}
                                            {!d.group &&
                                                !d.proposed_group &&
                                                d.kind === 'new' && (
                                                    <Tag color="warning">
                                                        未选分组
                                                    </Tag>
                                                )}
                                        </Space>
                                    }
                                />
                            </List.Item>
                        )}
                    />
                </Card>
                <Typography.Paragraph type="secondary" style={{ marginTop: 8 }}>
                    批量通过时，草稿按原样发布，AI
                    提议的新分组会一并创建；既没有分组也没有提议分组的新增类草稿不会通过。
                </Typography.Paragraph>
            </Col>
            <Col span={16}>
                {draft && (
                    <Card
                        title={
                            <Space>
                                <MethodTag method={draft.method} />
                                <code>{draft.path}</code>
                                <KindTag kind={draft.kind} />
                            </Space>
                        }
                        extra={
                            <Link to={`/documents/${draft.document_id}`}>
                                来源：源文档 #{draft.document_id}
                            </Link>
                        }>
                        <Space
                            direction="vertical"
                            style={{ width: '100%' }}
                            size="middle">
                            {draft.kind === 'update' && draft.api_id && (
                                <Alert
                                    type="info"
                                    showIcon
                                    message={
                                        <>
                                            通过后会覆盖已发布的{' '}
                                            <Link to={`/apis/${draft.api_id}`}>
                                                {draft.current?.name ?? 'API'}
                                            </Link>
                                        </>
                                    }
                                />
                            )}
                            <Tabs
                                activeKey={tab}
                                onChange={setTab}
                                items={[
                                    ...(draft.current
                                        ? [
                                              {
                                                  key: 'diff',
                                                  label: '与已发布内容对比',
                                                  children: (
                                                      <DraftDiff
                                                          current={
                                                              draft.current
                                                          }
                                                          draft={draft.content}
                                                      />
                                                  ),
                                              },
                                          ]
                                        : []),
                                    {
                                        key: 'content',
                                        label: '草稿内容',
                                        children: (
                                            <>
                                                <Typography.Title level={5}>
                                                    {draft.name}
                                                </Typography.Title>
                                                <ApiView
                                                    content={draft.content}
                                                    aiFields={draft.ai_fields}
                                                />
                                            </>
                                        ),
                                    },
                                    {
                                        key: 'edit',
                                        label: '修改后通过',
                                        children: (
                                            <>
                                                <Alert
                                                    type="warning"
                                                    showIcon
                                                    style={{ marginBottom: 12 }}
                                                    message="在这里修改的字段，发布后会去掉 AI 生成标记"
                                                />
                                                <ApiForm
                                                    form={form}
                                                    initialValues={toFormValues(
                                                        draft.content,
                                                    )}
                                                    onFinish={() =>
                                                        approveCurrent()
                                                    }
                                                />
                                            </>
                                        ),
                                    },
                                ]}
                            />
                            <Space wrap>
                                <span>分组：</span>
                                <Select
                                    style={{ width: 200 }}
                                    placeholder={
                                        draft.proposed_group
                                            ? `新建分组：${draft.proposed_group}`
                                            : draft.kind === 'new'
                                              ? '选择分组（必填）'
                                              : '保持原分组'
                                    }
                                    allowClear
                                    value={groupId}
                                    onChange={setGroupId}
                                    options={groups.map((g) => ({
                                        value: g.id,
                                        label: g.name,
                                    }))}
                                />
                                <Button
                                    type="primary"
                                    loading={busy}
                                    disabled={
                                        draft.kind === 'new' &&
                                        groupId === undefined &&
                                        !draft.proposed_group
                                    }
                                    onClick={approveCurrent}>
                                    {tab === 'edit'
                                        ? '保存修改并发布'
                                        : '通过并发布'}
                                </Button>
                                <Button
                                    danger
                                    disabled={busy}
                                    onClick={() => setRejecting(true)}>
                                    驳回
                                </Button>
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
                onOk={async () => {
                    if (
                        draft &&
                        (await act(
                            () => rejectDraft(draft.id, reason.trim()),
                            '已驳回',
                        ))
                    ) {
                        setRejecting(false)
                        setReason('')
                    }
                }}>
                <Input.TextArea
                    rows={3}
                    placeholder="驳回理由（必填）"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                />
            </Modal>
        </Row>
    )
}
