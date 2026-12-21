import { useEffect, useState } from 'react'
import {
    Alert,
    App,
    Button,
    Card,
    Col,
    Form,
    Input,
    Row,
    Space,
    Tag,
    Typography,
} from 'antd'
import {
    listLlmConfig,
    saveLlmConfig,
    testLlmConfig,
    type LlmConfig,
    type LlmConfigInput,
    type LlmKind,
} from '../api/llm'
import { rebuildIndex } from '../api/qa'

const meta: Record<
    LlmKind,
    { title: string; help: string; placeholder: string }
> = {
    chat: {
        title: '对话模型',
        help: '用于 AI 整理源文档和 AI 问答，需要支持 JSON 输出。',
        placeholder: 'qwen-max、deepseek-chat、gpt-4o 等',
    },
    embedding: {
        title: '向量化模型',
        help: '用于 AI 问答检索相关 API。更换后需要重建向量索引。',
        placeholder: 'bge-m3、text-embedding-3-small 等',
    },
}

function cleanInput(values: LlmConfigInput): LlmConfigInput {
    const body: LlmConfigInput = {
        base_url: values.base_url.trim(),
        model: values.model.trim(),
    }
    // 密钥留空表示不修改
    if (values.api_key) body.api_key = values.api_key
    return body
}

function ConfigCard({
    config,
    onSaved,
}: {
    config: LlmConfig
    onSaved: () => void
}) {
    const { message } = App.useApp()
    const [form] = Form.useForm<LlmConfigInput>()
    const [testing, setTesting] = useState(false)
    const [saving, setSaving] = useState(false)
    const [result, setResult] = useState<{
        ok: boolean
        error: string | null
    } | null>(null)
    const m = meta[config.kind]

    useEffect(() => {
        form.setFieldsValue({
            base_url: config.base_url,
            model: config.model,
            api_key: '',
        })
    }, [config, form])

    const test = async () => {
        const values = await form.validateFields()
        setTesting(true)
        setResult(null)
        try {
            setResult(await testLlmConfig(config.kind, cleanInput(values)))
        } catch (e) {
            setResult({
                ok: false,
                error: e instanceof Error ? e.message : '测试失败',
            })
        } finally {
            setTesting(false)
        }
    }

    const save = async (values: LlmConfigInput) => {
        setSaving(true)
        try {
            await saveLlmConfig(config.kind, cleanInput(values))
            message.success(`${m.title}已保存`)
            onSaved()
        } catch (e) {
            message.error(e instanceof Error ? e.message : '保存失败')
        } finally {
            setSaving(false)
        }
    }

    return (
        <Card
            title={m.title}
            extra={
                config.base_url ? (
                    <Tag color="green">已配置</Tag>
                ) : (
                    <Tag>未配置</Tag>
                )
            }>
            <Typography.Paragraph type="secondary">
                {m.help}
            </Typography.Paragraph>
            <Form form={form} layout="vertical" onFinish={save}>
                <Form.Item
                    name="base_url"
                    label="接口地址（兼容 OpenAI 格式）"
                    rules={[
                        {
                            required: true,
                            type: 'url',
                            message:
                                '请输入完整的地址，例如 https://api.example.com/v1',
                        },
                    ]}>
                    <Input placeholder="https://api.example.com/v1" />
                </Form.Item>
                <Form.Item
                    name="model"
                    label="模型名"
                    rules={[{ required: true, whitespace: true }]}>
                    <Input placeholder={m.placeholder} />
                </Form.Item>
                <Form.Item
                    name="api_key"
                    label="密钥"
                    extra={
                        config.has_api_key
                            ? '已设置密钥，留空表示不修改'
                            : '内网部署不需要密钥时可以留空'
                    }>
                    <Input.Password
                        placeholder={
                            config.has_api_key ? '••••••••（已设置）' : 'sk-...'
                        }
                        autoComplete="new-password"
                    />
                </Form.Item>
                {result && (
                    <Alert
                        style={{ marginBottom: 16 }}
                        type={result.ok ? 'success' : 'error'}
                        showIcon
                        message={result.ok ? '连接成功' : '连接失败'}
                        description={result.error}
                    />
                )}
                <Space>
                    <Button onClick={test} loading={testing}>
                        测试连通性
                    </Button>
                    <Button type="primary" htmlType="submit" loading={saving}>
                        保存
                    </Button>
                </Space>
            </Form>
        </Card>
    )
}

export default function LlmSettingsPage() {
    const [configs, setConfigs] = useState<LlmConfig[]>([])
    const reload = () => {
        listLlmConfig().then(setConfigs)
    }
    useEffect(reload, [])

    return (
        <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                <Typography.Title level={4} style={{ margin: 0 }}>
                    模型配置
                </Typography.Title>
                <RebuildIndexButton />
            </Space>
            <Alert
                type="info"
                showIcon
                message="密钥加密后保存，保存后页面上不再显示。没有配置对话模型时，上传结构化规范仍可正常解析，只是没有 AI 分组和补全。"
            />
            <Row gutter={16}>
                {configs.map((c) => (
                    <Col span={12} key={c.kind}>
                        <ConfigCard config={c} onSaved={reload} />
                    </Col>
                ))}
            </Row>
        </Space>
    )
}

/** 重建全部已发布 API 的向量索引，用于更换向量化模型之后。 */
function RebuildIndexButton() {
    const { message, modal } = App.useApp()
    const [busy, setBusy] = useState(false)
    const run = () =>
        modal.confirm({
            title: '重建向量索引',
            content:
                '会重新向量化所有已发布的 API，API 较多时需要几分钟。更换向量化模型后需要执行一次。',
            onOk: async () => {
                setBusy(true)
                try {
                    const { indexed } = await rebuildIndex()
                    message.success(`已重建，共 ${indexed} 个 API`)
                } catch (e) {
                    message.error(e instanceof Error ? e.message : '重建失败')
                } finally {
                    setBusy(false)
                }
            },
        })
    return (
        <Button loading={busy} onClick={run}>
            重建向量索引
        </Button>
    )
}
