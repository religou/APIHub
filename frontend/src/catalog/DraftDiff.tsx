import { Empty, Space, Tag, Typography } from 'antd'
import type { ApiContent } from '../api/apis'
import { diffContent, formatValue } from './diff'

const box = { padding: 8, margin: 0, whiteSpace: 'pre-wrap' as const, borderRadius: 4, fontSize: 12, overflow: 'auto', maxHeight: 320 }

/** 更新类草稿：逐字段对比当前已发布内容和草稿内容。 */
export default function DraftDiff({ current, draft }: { current: ApiContent; draft: ApiContent }) {
  const diffs = diffContent(current, draft)
  const changed = diffs.filter((d) => d.changed)
  const unchanged = diffs.filter((d) => !d.changed)

  return (
    <Space direction="vertical" style={{ width: '100%' }}>
      {changed.length === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="草稿与已发布内容完全相同" />
      ) : (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: '120px 1fr 1fr', gap: 8, fontWeight: 600 }}>
            <span>字段</span>
            <span>当前已发布</span>
            <span>草稿</span>
          </div>
          {changed.map((d) => (
            <div
              key={d.field}
              data-testid={`diff-${d.field}`}
              style={{ display: 'grid', gridTemplateColumns: '120px 1fr 1fr', gap: 8 }}
            >
              <Typography.Text strong>{d.label}</Typography.Text>
              <pre style={{ ...box, background: '#fff1f0' }}>{formatValue(d.before)}</pre>
              <pre style={{ ...box, background: '#f6ffed' }}>{formatValue(d.after)}</pre>
            </div>
          ))}
        </>
      )}
      {unchanged.length > 0 && (
        <Typography.Text type="secondary">
          未变化：
          {unchanged.map((d) => (
            <Tag key={d.field}>{d.label}</Tag>
          ))}
        </Typography.Text>
      )}
    </Space>
  )
}
