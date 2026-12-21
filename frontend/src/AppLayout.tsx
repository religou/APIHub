import { Button, Layout, Space, Typography } from 'antd'
import { Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from './auth'
import { roleLabels } from './api/auth'

export default function AppLayout() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Header style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <Typography.Title level={4} style={{ color: '#fff', margin: 0, cursor: 'pointer' }} onClick={() => navigate('/')}>
          APIHub
        </Typography.Title>
        <Space>
          <span style={{ color: '#fff' }}>
            {user?.display_name}（{user ? roleLabels[user.role] : ''}）
          </span>
          <Button size="small" onClick={() => logout().then(() => navigate('/login'))}>退出登录</Button>
        </Space>
      </Layout.Header>
      <Layout.Content style={{ padding: 24 }}>
        <Outlet />
      </Layout.Content>
    </Layout>
  )
}
