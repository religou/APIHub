import { useState } from 'react'
import { Button, Checkbox, Dropdown, Space } from 'antd'
import { DownloadOutlined } from '@ant-design/icons'

type Scope = 'api' | 'group' | 'system'

const formats = [
  { key: 'openapi-json', label: 'OpenAPI 3.0（JSON）' },
  { key: 'openapi-yaml', label: 'OpenAPI 3.0（YAML）' },
  { key: 'markdown', label: 'Markdown' },
]

export function exportUrl(scope: Scope, id: number, format: string, includeDeprecated: boolean): string {
  const params = new URLSearchParams({ scope, id: String(id), format, include_deprecated: String(includeDeprecated) })
  return `/api/export?${params}`
}

/** 导出按钮。单个 API 导出时不需要"包含已废弃"选项。 */
export default function ExportButton({ scope, id, size }: { scope: Scope; id: number; size?: 'small' | 'middle' }) {
  const [includeDeprecated, setIncludeDeprecated] = useState(false)
  return (
    <Dropdown
      trigger={['click']}
      menu={{
        items: formats,
        onClick: ({ key }) => {
          window.location.href = exportUrl(scope, id, key, includeDeprecated)
        },
      }}
      popupRender={(menu) => (
        <div style={{ background: '#fff', borderRadius: 8, boxShadow: '0 6px 16px rgba(0,0,0,.12)' }}>
          {menu}
          {scope !== 'api' && (
            <Space style={{ padding: '4px 12px 8px' }}>
              <Checkbox checked={includeDeprecated} onChange={(e) => setIncludeDeprecated(e.target.checked)}>
                包含已废弃的 API
              </Checkbox>
            </Space>
          )}
        </div>
      )}
    >
      <Button size={size} icon={<DownloadOutlined />}>导出</Button>
    </Dropdown>
  )
}
