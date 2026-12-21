import { useState } from 'react'
import { App, Button, Card, Form, Result, Space, Spin } from 'antd'
import { useNavigate, useParams } from 'react-router-dom'
import { editApi } from '../api/apis'
import ApiForm, { fromFormValues, toFormValues, type ApiFormValues } from '../catalog/ApiForm'
import { useCatalog } from '../catalog/CatalogContext'
import { useApiDetail } from './ApiPage'

export default function EditApiPage() {
  const apiId = Number(useParams().apiId)
  const { api, error } = useApiDetail(apiId)
  const { reload } = useCatalog()
  const { message } = App.useApp()
  const navigate = useNavigate()
  const [form] = Form.useForm<ApiFormValues>()
  const [saving, setSaving] = useState(false)

  if (error) return <Result status="error" title="加载失败" />
  if (!api) return <Spin style={{ display: 'block', marginTop: 80 }} />
  if (!api.can_manage) return <Result status="403" title="你不是该系统的负责人" />

  const onFinish = async (values: ApiFormValues) => {
    setSaving(true)
    try {
      await editApi(api.id, fromFormValues(values))
      message.success('已保存，修改立即生效')
      await reload()
      navigate(`/apis/${api.id}`)
    } catch (e) {
      message.error(e instanceof Error ? e.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card
      title={`编辑 API：${api.name}`}
      extra={
        <Space>
          <Button onClick={() => navigate(`/apis/${api.id}`)}>取消</Button>
          <Button type="primary" loading={saving} onClick={() => form.submit()}>保存</Button>
        </Space>
      }
    >
      <ApiForm form={form} initialValues={toFormValues(api)} onFinish={onFinish} />
    </Card>
  )
}
