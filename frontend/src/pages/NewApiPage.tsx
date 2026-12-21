import { useState } from 'react'
import { App, Button, Card, Form, Result, Space } from 'antd'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { createApi } from '../api/apis'
import ApiForm, { emptyFormValues, fromFormValues, type ApiFormValues } from '../catalog/ApiForm'
import { useCatalog } from '../catalog/CatalogContext'

export default function NewApiPage() {
  const { systemId } = useParams()
  const [search] = useSearchParams()
  const { systems, reload } = useCatalog()
  const { message } = App.useApp()
  const navigate = useNavigate()
  const [form] = Form.useForm<ApiFormValues>()
  const [saving, setSaving] = useState(false)
  const system = systems.find((s) => String(s.id) === systemId)

  if (!system) return null
  if (!system.can_manage) return <Result status="403" title="你不是该系统的负责人" />
  if (system.groups.length === 0) return <Result status="info" title="请先在系统中创建分组" />

  const groupParam = Number(search.get('group'))
  const initialGroup = system.groups.some((g) => g.id === groupParam) ? groupParam : system.groups[0].id

  const onFinish = async (values: ApiFormValues) => {
    setSaving(true)
    try {
      const created = await createApi(system.id, { ...fromFormValues(values), group_id: values.group_id! })
      message.success('API 已创建')
      await reload()
      navigate(`/apis/${created.id}`)
    } catch (e) {
      message.error(e instanceof Error ? e.message : '保存失败')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card
      title={`新建 API：${system.name}`}
      extra={
        <Space>
          <Button onClick={() => navigate(-1)}>取消</Button>
          <Button type="primary" loading={saving} onClick={() => form.submit()}>保存</Button>
        </Space>
      }
    >
      <ApiForm form={form} initialValues={emptyFormValues(initialGroup)} groups={system.groups} onFinish={onFinish} />
    </Card>
  )
}
