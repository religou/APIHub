import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { Alert, Avatar, Button, Card, Empty, Input, List, Space, Tag, Typography } from 'antd'
import { RobotOutlined, UserOutlined } from '@ant-design/icons'
import { Link } from 'react-router-dom'
import { getLlmStatus } from '../api/llm'
import { askQuestion, type Citation, type Turn } from '../api/qa'
import { MethodTag } from '../catalog/ApiView'

interface Message extends Turn {
  citations?: Citation[]
  error?: boolean
}

/** 把回答里的 [[id]] 换成指向 API 详情的链接。 */
export function renderAnswer(text: string, citations: Citation[]): ReactNode[] {
  const byId = new Map(citations.map((c) => [c.id, c]))
  return text.split(/(\[\[\d+\]\])/).map((part, i) => {
    const m = part.match(/^\[\[(\d+)\]\]$/)
    const c = m ? byId.get(Number(m[1])) : undefined
    if (m && c) {
      return (
        <Link key={i} to={`/apis/${c.id}`}>
          <code>{c.method} {c.path}</code>
        </Link>
      )
    }
    return m ? null : <Fragment key={i}>{part}</Fragment>
  })
}

export default function QaPage() {
  const [messages, setMessages] = useState<Message[]>([])
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [configured, setConfigured] = useState<boolean | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    getLlmStatus()
      .then((s) => setConfigured(s.chat && s.embedding))
      .catch(() => setConfigured(false))
  }, [])

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ behavior: 'smooth' })
  }, [messages])

  const send = async () => {
    const q = question.trim()
    if (!q || asking) return
    // 对话只保存在页面里，每次把之前的对话一起发给服务端
    const history: Turn[] = messages.filter((m) => !m.error).map(({ role, content }) => ({ role, content }))
    setMessages((ms) => [...ms, { role: 'user', content: q }])
    setQuestion('')
    setAsking(true)
    try {
      const reply = await askQuestion(q, history)
      setMessages((ms) => [...ms, { role: 'assistant', content: reply.answer, citations: reply.citations }])
    } catch (e) {
      setMessages((ms) => [...ms, { role: 'assistant', content: e instanceof Error ? e.message : '提问失败', error: true }])
    } finally {
      setAsking(false)
    }
  }

  return (
    <Card
      title="AI 问答"
      extra={messages.length > 0 && <Button onClick={() => setMessages([])}>清空对话</Button>}
      styles={{ body: { display: 'flex', flexDirection: 'column', gap: 16 } }}
    >
      {configured === false && (
        <Alert type="warning" showIcon message="AI 问答还没有配置，请联系平台管理员配置对话模型和向量化模型。" />
      )}
      <div style={{ minHeight: 320, maxHeight: 'calc(100vh - 360px)', overflowY: 'auto' }}>
        {messages.length === 0 ? (
          <Empty description="用自然语言提问，例如“怎么查询订单状态？”。AI 只根据已发布的 API 回答。" />
        ) : (
          <List
            dataSource={messages}
            split={false}
            renderItem={(m) => (
              <List.Item style={{ alignItems: 'flex-start' }}>
                <Space align="start" style={{ width: '100%' }}>
                  <Avatar icon={m.role === 'user' ? <UserOutlined /> : <RobotOutlined />} />
                  <div style={{ flex: 1 }}>
                    <Typography.Paragraph
                      type={m.error ? 'danger' : undefined}
                      style={{ whiteSpace: 'pre-wrap', marginBottom: 8 }}
                    >
                      {m.role === 'assistant' && m.citations ? renderAnswer(m.content, m.citations) : m.content}
                    </Typography.Paragraph>
                    {m.citations && m.citations.length > 0 && (
                      <Space direction="vertical" size={4}>
                        <Typography.Text type="secondary">引用的 API：</Typography.Text>
                        {m.citations.map((c) => (
                          <Space key={c.id} size={4}>
                            <MethodTag method={c.method} />
                            <Link to={`/apis/${c.id}`}>{c.path}</Link>
                            <span>{c.name}</span>
                            <Typography.Text type="secondary">
                              {c.system.name} / {c.group.name}
                            </Typography.Text>
                            {c.deprecated && <Tag>已废弃</Tag>}
                          </Space>
                        ))}
                      </Space>
                    )}
                  </div>
                </Space>
              </List.Item>
            )}
          />
        )}
        <div ref={bottom} />
      </div>
      <Space.Compact style={{ width: '100%' }}>
        <Input.TextArea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="输入问题，Enter 发送，Shift+Enter 换行"
          autoSize={{ minRows: 1, maxRows: 4 }}
          disabled={configured === false}
          onPressEnter={(e) => {
            if (!e.shiftKey) {
              e.preventDefault()
              send()
            }
          }}
        />
        <Button type="primary" loading={asking} disabled={!question.trim() || configured === false} onClick={send}>
          发送
        </Button>
      </Space.Compact>
    </Card>
  )
}
