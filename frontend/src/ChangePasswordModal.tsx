import { App, Form, Input, Modal } from 'antd'
import { changeOwnPassword } from './api/users'

export default function ChangePasswordModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { message } = App.useApp()
  const [form] = Form.useForm()
  return (
    <Modal title="修改密码" open={open} destroyOnHidden onCancel={onClose} onOk={() => form.submit()}>
      <Form
        form={form}
        layout="vertical"
        preserve={false}
        onFinish={async ({ old_password, new_password }) => {
          try {
            await changeOwnPassword(old_password, new_password)
            message.success('密码已修改')
            onClose()
          } catch (e) {
            message.error(e instanceof Error ? e.message : '修改失败')
          }
        }}
      >
        <Form.Item name="old_password" label="原密码" rules={[{ required: true }]}>
          <Input.Password />
        </Form.Item>
        <Form.Item name="new_password" label="新密码" rules={[{ required: true, min: 6 }]}>
          <Input.Password />
        </Form.Item>
        <Form.Item
          name="confirm"
          label="确认新密码"
          dependencies={['new_password']}
          rules={[
            { required: true },
            ({ getFieldValue }) => ({
              validator: (_, v) =>
                v === getFieldValue('new_password') ? Promise.resolve() : Promise.reject(new Error('两次输入不一致')),
            }),
          ]}
        >
          <Input.Password />
        </Form.Item>
      </Form>
    </Modal>
  )
}
