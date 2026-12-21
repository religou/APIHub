import { useEffect, useState } from 'react'
import { App, Form, Input, Modal, Select } from 'antd'
import type { System, SystemInput } from '../api/catalog'
import { listUsers } from '../api/users'
import type { User } from '../api/auth'

interface Props {
  open: boolean
  system?: System
  onSubmit: (values: SystemInput) => Promise<void>
  onClose: () => void
}

export default function SystemFormModal({ open, system, onSubmit, onClose }: Props) {
  const { message } = App.useApp()
  const [form] = Form.useForm<SystemInput>()
  const [owners, setOwners] = useState<User[]>([])

  useEffect(() => {
    if (open) listUsers().then((us) => setOwners(us.filter((u) => u.role === 'system_owner' && u.is_active)))
  }, [open])

  return (
    <Modal title={system ? '编辑系统' : '新建系统'} open={open} destroyOnHidden onCancel={onClose} onOk={() => form.submit()}>
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={{
          name: system?.name ?? '',
          description: system?.description ?? '',
          owner_ids: system?.owners.map((o) => o.id) ?? [],
        }}
        onFinish={async (values) => {
          try {
            await onSubmit(values)
            onClose()
          } catch (e) {
            message.error(e instanceof Error ? e.message : '保存失败')
          }
        }}
      >
        <Form.Item name="name" label="系统名称" rules={[{ required: true, whitespace: true }]}>
          <Input />
        </Form.Item>
        <Form.Item name="description" label="描述">
          <Input.TextArea rows={3} />
        </Form.Item>
        <Form.Item name="owner_ids" label="系统负责人">
          <Select
            mode="multiple"
            optionFilterProp="label"
            options={owners.map((u) => ({ value: u.id, label: `${u.display_name}（${u.username}）` }))}
          />
        </Form.Item>
      </Form>
    </Modal>
  )
}
