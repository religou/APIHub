import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { listSystems, type System } from '../api/catalog'

interface CatalogState {
  systems: System[]
  loading: boolean
  reload: () => Promise<void>
}

const CatalogContext = createContext<CatalogState | null>(null)

export function CatalogProvider({ children }: { children: ReactNode }) {
  const [systems, setSystems] = useState<System[]>([])
  const [loading, setLoading] = useState(true)
  const reload = useCallback(async () => {
    setLoading(true)
    try {
      setSystems(await listSystems())
    } finally {
      setLoading(false)
    }
  }, [])
  useEffect(() => {
    reload()
  }, [reload])
  return <CatalogContext.Provider value={{ systems, loading, reload }}>{children}</CatalogContext.Provider>
}

export function useCatalog(): CatalogState {
  const ctx = useContext(CatalogContext)
  if (!ctx) throw new Error('useCatalog 必须在 CatalogProvider 内使用')
  return ctx
}
