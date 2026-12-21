import { Empty, Spin, Tree } from 'antd'
import type { DataNode } from 'antd/es/tree'
import { useLocation, useNavigate } from 'react-router-dom'
import { useCatalog } from './CatalogContext'
import { MethodTag } from './ApiView'

export default function CatalogTree() {
    const { systems, loading } = useCatalog()
    const navigate = useNavigate()
    const { pathname } = useLocation()

    if (loading && systems.length === 0)
        return <Spin style={{ display: 'block', marginTop: 40 }} />
    if (systems.length === 0)
        return (
            <Empty
                description="还没有系统"
                image={Empty.PRESENTED_IMAGE_SIMPLE}
            />
        )

    const treeData: DataNode[] = systems.map((s) => ({
        key: `/systems/${s.id}`,
        title: s.name,
        children: s.groups.map((g) => ({
            key: `group:${g.id}`,
            title: `${g.name}（${g.apis.length}）`,
            selectable: false,
            children: g.apis.map((a) => ({
                key: `/apis/${a.id}`,
                isLeaf: true,
                title: (
                    <span
                        style={{
                            opacity: a.deprecated ? 0.5 : 1,
                            textDecoration: a.deprecated
                                ? 'line-through'
                                : undefined,
                        }}>
                        <MethodTag method={a.method} />
                        {a.name}
                    </span>
                ),
            })),
        })),
    }))

    return (
        <Tree
            treeData={treeData}
            defaultExpandAll
            blockNode
            selectedKeys={[pathname]}
            onSelect={(keys) => {
                const key = String(keys[0] ?? '')
                if (key.startsWith('/')) navigate(key)
            }}
        />
    )
}
