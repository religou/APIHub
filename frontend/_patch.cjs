const fs = require('fs')
const edit = (f, pairs) => {
  let s = fs.readFileSync(f, 'utf8')
  for (const [a, b] of pairs) {
    if (!s.includes(a)) throw new Error(`${f}: missing ${a.slice(0, 60)}`)
    s = s.replace(a, b)
  }
  fs.writeFileSync(f, s)
}
edit('src/api/catalog.ts', [[
`export interface Group {
  id: number
  system_id: number
  name: string
}`,
`export interface ApiSummary {
  id: number
  method: string
  path: string
  name: string
  deprecated: boolean
}

export interface Group {
  id: number
  system_id: number
  name: string
  apis: ApiSummary[]
}`]])
edit('src/pages/SystemPage.tsx', [
  [`            <Space>
              <Button onClick={() => setEditing(true)}>编辑</Button>`,
   `            <Space>
              <Button onClick={() => setEditing(true)}>编辑</Button>`],
  [`        extra={
          isAdmin && (`,
   `        extra={
          <Space>
            {system.can_manage && (
              <Button type="primary" onClick={() => navigate(\`/systems/\${system.id}/apis/new\`)}>新建 API</Button>
            )}
            {isAdmin && (`],
  [`              </Popconfirm>
            </Space>
          )
        }`,
   `              </Popconfirm>
            </Space>
            )}
          </Space>
        }`],
  [`                {g.name}
              </List.Item>`,
   `                {g.name}（{g.apis.length} 个 API）
              </List.Item>`],
])
edit('src/App.tsx', [
  [`import SystemPage from './pages/SystemPage'\n`,
   `import SystemPage from './pages/SystemPage'\nimport ApiPage from './pages/ApiPage'\nimport NewApiPage from './pages/NewApiPage'\n`],
  [`                <Route path="/systems/:systemId" element={<SystemPage />} />`,
   `                <Route path="/systems/:systemId" element={<SystemPage />} />
                <Route path="/systems/:systemId/apis/new" element={<NewApiPage />} />
                <Route path="/apis/:apiId" element={<ApiPage />} />`],
])
