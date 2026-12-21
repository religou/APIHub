import { useCallback, useEffect, useState } from 'react'
import { App, Button, Form, Input, Modal, Select, Space, Switch, Table, Tag, Typography } from 'antd'
import { roleLabels, type Role, type User } from '../api/auth'
import { createUser, listUsers, resetPassword, updateUser } from '../api/users'
import { useAuth } from '../auth'

const roleOptions = (Object.keys(roleLabels) as Role[]).map((r) => ({ value: r, label: roleLabels[r] }))

export default function UsersPage() {
  const { message } = App.useApp()
  const { user: me } = useAuth()
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [resetting, setResetting] = useState<User | null>(null)
  const [createForm] = Form.useForm()
  const [resetForm] = Form.useForm()

  const reload = useCallback(() => {
    setLoading(true)
    listUsers().then(setUsers).finally(() => setLoading(false))
  }, [])
  useEffect(reload, [reload])

  const run = async (action: () => Promise<unknown>, ok: string) => {
    try {
      await action()
      message.success(ok)
      reload()
      return true
    } catch (e) {
      message.error(e instanceof Error ? e.message : '操作失败')
      return false
    }
  }

  return (
    <>
      <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 16 }}>
        <Typography.Title level={4} style={{ margin: 0 }}>用户管理</Typography.Title>
        <Button type="primary" onClick={() => setCreating(true)}>新建用户</Button>
      </Space>
      <Table<User>
        rowKey="id"
        loading={loading}
        dataSource={users}
        pagination={false}
        columns={[
          { title: '用户名', dataIndex: 'username' },
          { title: '姓名', dataIndex: 'display_name' },
          {
            title: '角色',
            dataIndex: 'role',
            render: (role: Role, u) => (
              <Select
                value={role}
                options={roleOptions}
                style={{ width: 140 }}
                disabled={u.id === me?.id}
                onChange={(value) => run(() => updateUser(u.id, { role: value }), '角色已修改')}
              />
            ),
          },
          {
            title: '状态',
            dataIndex: 'is_active',
            render: (active: boolean, u) =>
              u.id === me?.id ? (
                <Tag color="green">启用</Tag>
              ) : (
                <Switch
                  checked={active}
                  checkedChildren="启用"
                  unCheckedChildren="停用"
                  onChange={(value) => run(() => updateUser(u.id, { is_active: value }), value ? '已启用' : '已停用')}
                />
              ),
          },
          {
            title: '操作',
            render: (_, u) => <Button size="small" onClick={() => setResetting(u)}>重置密码</Button>,
          },
        ]}
      />
      <Modal
        title="新建用户"
        open={creating}
        destroyOnHidden
        onCancel={() => setCreating(false)}
        onOk={() => createForm.submit()}
      >
        <Form
          form={createForm}
          layout="vertical"
          preserve={false}
          initialValues={{ role: 'viewer' }}
          onFinish={async (values) => {
            if (await run(() => createUser(values), '用户已创建')) setCreating(false)
          }}
        >
          <Form.Item name="username" label="用户名" rules={[{ required: true, whitespace: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="display_name" label="姓名" rules={[{ required: true, whitespace: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="password" label="初始密码" rules={[{ required: true, min: 6 }]}>
            <Input.Password />
          </Form.Item>
          <Form.Item name="role" label="角色" rules={[{ required: true }]}>
            <Select options={roleOptions} />
          </Form.Item>
        </Form>
      </Modal>
      <Modal
        title={`重置密码：${resetting?.display_name ?? ''}`}
        open={resetting !== null}
        destroyOnHidden
        onCancel={() => setResetting(null)}
        onOk={() => resetForm.submit()}
      >
        <Form
          form={resetForm}
          layout="vertical"
          preserve={false}
          onFinish={async ({ password }) => {
            if (resetting && (await run(() => resetPassword(resetting.id, password), '密码已重置'))) setResetting(null)
          }}
        >
          <Form.Item name="password" label="新密码" rules={[{ required: true, min: 6 }]}>
            <Input.Password />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}
