import { useState } from 'react'
import { App, Button, Card, Empty, Input, Layout, Space } from 'antd'
import { Outlet, useNavigate, useSearchParams } from 'react-router-dom'
import { createSystem } from '../api/catalog'
import { useAuth } from '../auth'
import { CatalogProvider, useCatalog } from '../catalog/CatalogContext'
import CatalogTree from '../catalog/CatalogTree'
import SystemFormModal from '../catalog/SystemFormModal'

function CatalogShell() {
    const { user } = useAuth()
    const { reload } = useCatalog()
    const { message } = App.useApp()
    const navigate = useNavigate()
    const [params] = useSearchParams()
    const [creating, setCreating] = useState(false)
    return (
        <Layout style={{ background: 'transparent', gap: 16 }} hasSider>
            <Layout.Sider
                width={300}
                theme="light"
                style={{ padding: 12, borderRadius: 8 }}>
                <Space direction="vertical" style={{ width: '100%' }}>
                    <Input.Search
                        placeholder="搜索路径、名称或描述"
                        allowClear
                        defaultValue={params.get('q') ?? ''}
                        onSearch={(q) =>
                            q.trim() &&
                            navigate(
                                `/search?q=${encodeURIComponent(q.trim())}`,
                            )
                        }
                    />
                    {user?.role === 'platform_admin' && (
                        <Button block onClick={() => setCreating(true)}>
                            新建系统
                        </Button>
                    )}
                    <CatalogTree />
                </Space>
            </Layout.Sider>
            <Layout.Content>
                <Outlet />
            </Layout.Content>
            <SystemFormModal
                open={creating}
                onClose={() => setCreating(false)}
                onSubmit={async (values) => {
                    await createSystem(values)
                    message.success('系统已创建')
                    await reload()
                }}
            />
        </Layout>
    )
}

export default function CatalogPage() {
    return (
        <CatalogProvider>
            <CatalogShell />
        </CatalogProvider>
    )
}

export function CatalogWelcome() {
    return (
        <Card>
            <Empty description="从左侧选择一个系统，或者搜索 API" />
        </Card>
    )
}
