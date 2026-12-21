import { useState } from 'react'
import {
    App,
    Button,
    Card,
    Descriptions,
    Empty,
    Input,
    List,
    Popconfirm,
    Result,
    Space,
    Tag,
    Typography,
} from 'antd'
import { useNavigate, useParams } from 'react-router-dom'
import {
    createGroup,
    deleteGroup,
    deleteSystem,
    renameGroup,
    updateSystem,
} from '../api/catalog'
import { useAuth } from '../auth'
import { useCatalog } from '../catalog/CatalogContext'
import SystemFormModal from '../catalog/SystemFormModal'
import ExportButton from '../catalog/ExportButton'

export default function SystemPage() {
    const { systemId } = useParams()
    const { systems, loading, reload } = useCatalog()
    const { user } = useAuth()
    const { message } = App.useApp()
    const navigate = useNavigate()
    const [editing, setEditing] = useState(false)
    const [newGroup, setNewGroup] = useState('')
    const system = systems.find((s) => String(s.id) === systemId)

    if (!system)
        return loading ? null : <Result status="404" title="系统不存在" />

    const run = async (action: () => Promise<unknown>, ok: string) => {
        try {
            await action()
            message.success(ok)
            await reload()
        } catch (e) {
            message.error(e instanceof Error ? e.message : '操作失败')
        }
    }
    const isAdmin = user?.role === 'platform_admin'

    return (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Card
                title={
                    <Typography.Title level={4} style={{ margin: 0 }}>
                        {system.name}
                    </Typography.Title>
                }
                extra={
                    <Space>
                        <ExportButton scope="system" id={system.id} />
                        {system.can_manage && (
                            <Button
                                type="primary"
                                onClick={() =>
                                    navigate(`/systems/${system.id}/apis/new`)
                                }>
                                新建 API
                            </Button>
                        )}
                        {isAdmin && (
                            <Space>
                                <Button onClick={() => setEditing(true)}>
                                    编辑
                                </Button>
                                <Popconfirm
                                    title="确定删除这个系统吗？"
                                    onConfirm={() =>
                                        run(
                                            () => deleteSystem(system.id),
                                            '系统已删除',
                                        ).then(() => navigate('/'))
                                    }>
                                    <Button danger>删除</Button>
                                </Popconfirm>
                            </Space>
                        )}
                    </Space>
                }>
                <Descriptions column={1}>
                    <Descriptions.Item label="描述">
                        {system.description || '—'}
                    </Descriptions.Item>
                    <Descriptions.Item label="系统负责人">
                        {system.owners.length
                            ? system.owners.map((o) => (
                                  <Tag key={o.id}>{o.display_name}</Tag>
                              ))
                            : '—'}
                    </Descriptions.Item>
                </Descriptions>
            </Card>
            <Card title="分组">
                {system.can_manage && (
                    <Space.Compact style={{ width: 360, marginBottom: 16 }}>
                        <Input
                            placeholder="新分组名称"
                            value={newGroup}
                            onChange={(e) => setNewGroup(e.target.value)}
                        />
                        <Button
                            type="primary"
                            disabled={!newGroup.trim()}
                            onClick={() =>
                                run(
                                    () =>
                                        createGroup(system.id, newGroup.trim()),
                                    '分组已创建',
                                ).then(() => setNewGroup(''))
                            }>
                            添加
                        </Button>
                    </Space.Compact>
                )}
                {system.groups.length === 0 ? (
                    <Empty
                        description="还没有分组"
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                    />
                ) : (
                    <List
                        dataSource={system.groups}
                        renderItem={(g) => (
                            <List.Item
                                actions={[
                                    <ExportButton
                                        key="export"
                                        scope="group"
                                        id={g.id}
                                        size="small"
                                    />,
                                    ...(system.can_manage
                                        ? [
                                              <Typography.Link
                                                  key="rename"
                                                  onClick={() => {
                                                      const name = window
                                                          .prompt(
                                                              '新的分组名称',
                                                              g.name,
                                                          )
                                                          ?.trim()
                                                      if (
                                                          name &&
                                                          name !== g.name
                                                      )
                                                          run(
                                                              () =>
                                                                  renameGroup(
                                                                      g.id,
                                                                      name,
                                                                  ),
                                                              '分组已重命名',
                                                          )
                                                  }}>
                                                  重命名
                                              </Typography.Link>,
                                              <Popconfirm
                                                  key="delete"
                                                  title="确定删除这个分组吗？"
                                                  onConfirm={() =>
                                                      run(
                                                          () =>
                                                              deleteGroup(g.id),
                                                          '分组已删除',
                                                      )
                                                  }>
                                                  <Typography.Link type="danger">
                                                      删除
                                                  </Typography.Link>
                                              </Popconfirm>,
                                          ]
                                        : []),
                                ]}>
                                {g.name}（{g.apis.length} 个 API）
                            </List.Item>
                        )}
                    />
                )}
            </Card>
            <SystemFormModal
                open={editing}
                system={system}
                onClose={() => setEditing(false)}
                onSubmit={async (values) => {
                    await updateSystem(system.id, values)
                    message.success('系统已更新')
                    await reload()
                }}
            />
        </Space>
    )
}
