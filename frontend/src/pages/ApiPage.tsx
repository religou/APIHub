import { useCallback, useEffect, useState } from 'react'
import {
    Alert,
    App,
    Breadcrumb,
    Button,
    Card,
    Collapse,
    Popconfirm,
    Result,
    Select,
    Space,
    Spin,
    Tabs,
    Tag,
    Timeline,
    Typography,
} from 'antd'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
    fieldLabels,
    getApi,
    listRevisions,
    moveApi,
    setDeprecated,
    type ApiDetail,
    type FieldChange,
    type Revision,
} from '../api/apis'
import { ApiError } from '../api/client'
import ApiView, { AiMark, MethodTag } from '../catalog/ApiView'
import { useCatalog } from '../catalog/CatalogContext'
import ExportButton from '../catalog/ExportButton'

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
            const [a, r] = await Promise.all([
                getApi(apiId),
                listRevisions(apiId),
            ])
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

function show(
    value: unknown,
    groupNames: Map<number, string>,
    field: string,
): string {
    if (field === 'group_id' && typeof value === 'number')
        return groupNames.get(value) ?? `#${value}`
    if (field === 'deprecated') return value ? '已废弃' : '正常'
    if (value === null || value === undefined || value === '') return '（空）'
    return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}

function Changes({
    changes,
    groupNames,
}: {
    changes: FieldChange[]
    groupNames: Map<number, string>
}) {
    if (changes.length === 0) return null
    return (
        <Collapse
            size="small"
            style={{ marginTop: 4 }}
            items={[
                {
                    key: 'c',
                    label: `改动：${changes.map((c) => fieldLabels[c.field] ?? c.field).join('、')}`,
                    children: changes.map((c) => (
                        <div key={c.field} style={{ marginBottom: 8 }}>
                            <Typography.Text strong>
                                {fieldLabels[c.field] ?? c.field}
                            </Typography.Text>
                            <div
                                style={{
                                    display: 'grid',
                                    gridTemplateColumns: '1fr 1fr',
                                    gap: 8,
                                }}>
                                <pre
                                    style={{
                                        background: '#fff1f0',
                                        padding: 8,
                                        margin: 0,
                                        whiteSpace: 'pre-wrap',
                                    }}>
                                    {show(c.before, groupNames, c.field)}
                                </pre>
                                <pre
                                    style={{
                                        background: '#f6ffed',
                                        padding: 8,
                                        margin: 0,
                                        whiteSpace: 'pre-wrap',
                                    }}>
                                    {show(c.after, groupNames, c.field)}
                                </pre>
                            </div>
                        </div>
                    )),
                },
            ]}
        />
    )
}

export function RevisionTimeline({
    revisions,
    groupNames = new Map(),
}: {
    revisions: Revision[]
    groupNames?: Map<number, string>
}) {
    return (
        <Timeline
            items={revisions.map((r) => ({
                key: r.id,
                children: (
                    <Space
                        direction="vertical"
                        size={0}
                        style={{ width: '100%' }}>
                        <span>
                            <Tag>{revisionLabels[r.kind]}</Tag>
                            {new Date(r.created_at).toLocaleString('zh-CN')}
                        </span>
                        <Typography.Text type="secondary">
                            {r.actor ? r.actor.display_name : '系统'}
                            {r.source_document_id ? (
                                <>
                                    ，来自
                                    <Link
                                        to={`/documents/${r.source_document_id}`}>
                                        源文档 #{r.source_document_id}
                                    </Link>
                                </>
                            ) : (
                                '，手工操作'
                            )}
                        </Typography.Text>
                        <Changes changes={r.changes} groupNames={groupNames} />
                    </Space>
                ),
            }))}
        />
    )
}

export default function ApiPage() {
    const apiId = Number(useParams().apiId)
    const { api, revisions, error, reload } = useApiDetail(apiId)
    const { systems, reload: reloadTree } = useCatalog()
    const { message } = App.useApp()
    const navigate = useNavigate()

    if (error === 404) return <Result status="404" title="API 不存在" />
    if (error) return <Result status="error" title="加载失败" />
    if (!api) return <Spin style={{ display: 'block', marginTop: 80 }} />

    const groups = systems.find((s) => s.id === api.system.id)?.groups ?? []
    const groupNames = new Map(groups.map((g) => [g.id, g.name]))

    const run = async (action: () => Promise<unknown>, ok: string) => {
        try {
            await action()
            message.success(ok)
            await Promise.all([reload(), reloadTree()])
        } catch (e) {
            message.error(e instanceof Error ? e.message : '操作失败')
        }
    }

    return (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Breadcrumb
                items={[
                    {
                        title: (
                            <Link to={`/systems/${api.system.id}`}>
                                {api.system.name}
                            </Link>
                        ),
                    },
                    { title: api.group.name },
                    { title: api.name },
                ]}
            />
            <Card
                extra={
                    <Space>
                        <ExportButton scope="api" id={api.id} />
                        {api.can_manage && (
                            <Space>
                                <Select
                                    style={{ width: 160 }}
                                    value={api.group.id}
                                    options={groups.map((g) => ({
                                        value: g.id,
                                        label: `分组：${g.name}`,
                                    }))}
                                    onChange={(groupId) =>
                                        run(
                                            () => moveApi(api.id, groupId),
                                            '已移动到新分组',
                                        )
                                    }
                                />
                                <Button
                                    onClick={() =>
                                        navigate(`/apis/${api.id}/edit`)
                                    }>
                                    编辑
                                </Button>
                                {api.deprecated ? (
                                    <Button
                                        onClick={() =>
                                            run(
                                                () =>
                                                    setDeprecated(
                                                        api.id,
                                                        false,
                                                    ),
                                                '已取消废弃',
                                            )
                                        }>
                                        取消废弃
                                    </Button>
                                ) : (
                                    <Popconfirm
                                        title="确定把这个 API 设为已废弃吗？"
                                        onConfirm={() =>
                                            run(
                                                () =>
                                                    setDeprecated(api.id, true),
                                                '已设为废弃',
                                            )
                                        }>
                                        <Button danger>设为已废弃</Button>
                                    </Popconfirm>
                                )}
                            </Space>
                        )}
                    </Space>
                }>
                <Space direction="vertical" size={4}>
                    <Typography.Title level={4} style={{ margin: 0 }}>
                        {api.name}
                        <AiMark field="name" aiFields={api.ai_fields} />
                        {api.deprecated && (
                            <Tag style={{ marginLeft: 8 }}>已废弃</Tag>
                        )}
                    </Typography.Title>
                    <span>
                        <MethodTag method={api.method} />
                        <Typography.Text code copyable style={{ fontSize: 15 }}>
                            {api.path}
                        </Typography.Text>
                    </span>
                </Space>
                {api.deprecated && (
                    <Alert
                        type="warning"
                        showIcon
                        message="这个 API 已废弃，不应再被调用"
                        style={{ marginTop: 16 }}
                    />
                )}
            </Card>
            <Tabs
                items={[
                    {
                        key: 'doc',
                        label: '文档',
                        children: (
                            <ApiView content={api} aiFields={api.ai_fields} />
                        ),
                    },
                    {
                        key: 'history',
                        label: `修订历史（${revisions.length}）`,
                        children: (
                            <Card>
                                <RevisionTimeline
                                    revisions={revisions}
                                    groupNames={groupNames}
                                />
                            </Card>
                        ),
                    },
                ]}
            />
        </Space>
    )
}
