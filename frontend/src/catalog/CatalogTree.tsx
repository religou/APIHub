import { Empty, Spin, Tree } from 'antd'
import type { DataNode } from 'antd/es/tree'
import { useNavigate, useParams } from 'react-router-dom'
import { useCatalog } from './CatalogContext'

export default function CatalogTree() {
  const { systems, loading } = useCatalog()
  const navigate = useNavigate()
  const { systemId } = useParams()

  if (loading && systems.length === 0) return <Spin style={{ display: 'block', marginTop: 40 }} />
  if (systems.length === 0) return <Empty description="还没有系统" image={Empty.PRESENTED_IMAGE_SIMPLE} />

  const treeData: DataNode[] = systems.map((s) => ({
    key: `system:${s.id}`,
    title: s.name,
    children: s.groups.map((g) => ({ key: `group:${g.id}:${s.id}`, title: g.name, isLeaf: true })),
  }))

  return (
    <Tree
      treeData={treeData}
      defaultExpandAll
      selectedKeys={systemId ? [`system:${systemId}`] : []}
      onSelect={(keys) => {
        const [kind, id, sys] = String(keys[0] ?? '').split(':')
        if (kind === 'system') navigate(`/systems/${id}`)
        else if (kind === 'group') navigate(`/systems/${sys}?group=${id}`)
      }}
    />
  )
}
