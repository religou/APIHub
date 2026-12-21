import { useState } from 'react'
import { Button, Dropdown, Layout, Menu } from 'antd'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from './auth'
import { roleLabels } from './api/auth'
import ChangePasswordModal from './ChangePasswordModal'

export default function AppLayout() {
    const { user, logout } = useAuth()
    const navigate = useNavigate()
    const location = useLocation()
    const [changingPassword, setChangingPassword] = useState(false)

    const menuItems = [
        { key: '/', label: 'API 目录' },
        { key: '/qa', label: 'AI 问答' },
        ...(user && user.role !== 'viewer'
            ? [
                  { key: '/documents', label: '源文档' },
                  { key: '/review', label: '审核' },
                  { key: '/deprecation-hints', label: '废弃提示' },
              ]
            : []),
        ...(user?.role === 'platform_admin'
            ? [
                  { key: '/admin/users', label: '用户管理' },
                  { key: '/admin/unassigned', label: '未归属' },
                  { key: '/admin/llm', label: '模型配置' },
              ]
            : []),
    ]
    const selected = menuItems
        .filter((i) => i.key !== '/' && location.pathname.startsWith(i.key))
        .map((i) => i.key)

    return (
        <Layout style={{ minHeight: '100vh' }}>
            <Layout.Header
                style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
                <div
                    style={{
                        color: '#fff',
                        fontSize: 18,
                        fontWeight: 600,
                        cursor: 'pointer',
                    }}
                    onClick={() => navigate('/')}>
                    APIHub
                </div>
                <Menu
                    theme="dark"
                    mode="horizontal"
                    items={menuItems}
                    selectedKeys={selected.length ? selected : ['/']}
                    onClick={({ key }) => navigate(key)}
                    style={{ flex: 1, minWidth: 0 }}
                />
                <Dropdown
                    menu={{
                        items: [
                            { key: 'password', label: '修改密码' },
                            { key: 'logout', label: '退出登录' },
                        ],
                        onClick: ({ key }) => {
                            if (key === 'password') setChangingPassword(true)
                            else logout().then(() => navigate('/login'))
                        },
                    }}>
                    <Button type="text" style={{ color: '#fff' }}>
                        {user?.display_name}（
                        {user ? roleLabels[user.role] : ''}）
                    </Button>
                </Dropdown>
            </Layout.Header>
            <Layout.Content style={{ padding: 24 }}>
                <Outlet />
            </Layout.Content>
            <ChangePasswordModal
                open={changingPassword}
                onClose={() => setChangingPassword(false)}
            />
        </Layout>
    )
}
