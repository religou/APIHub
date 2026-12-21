import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { App as AntApp, ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import { AuthProvider, RequireAuth, RequireManager, RequireRole } from './auth'
import AppLayout from './AppLayout'
import LoginPage from './pages/LoginPage'
import CatalogPage, { CatalogWelcome } from './pages/CatalogPage'
import SystemPage from './pages/SystemPage'
import ApiPage from './pages/ApiPage'
import NewApiPage from './pages/NewApiPage'
import EditApiPage from './pages/EditApiPage'
import SearchPage from './pages/SearchPage'
import UsersPage from './pages/UsersPage'
import DocumentsPage from './pages/DocumentsPage'
import DocumentPage from './pages/DocumentPage'
import ReviewPage from './pages/ReviewPage'
import LlmSettingsPage from './pages/LlmSettingsPage'
import UnassignedPage from './pages/UnassignedPage'
import HintsPage from './pages/HintsPage'
import QaPage from './pages/QaPage'

export default function App() {
    return (
        <ConfigProvider locale={zhCN}>
            <AntApp>
                <BrowserRouter>
                    <AuthProvider>
                        <Routes>
                            <Route path="/login" element={<LoginPage />} />
                            <Route
                                element={
                                    <RequireAuth>
                                        <AppLayout />
                                    </RequireAuth>
                                }>
                                <Route element={<CatalogPage />}>
                                    <Route
                                        path="/"
                                        element={<CatalogWelcome />}
                                    />
                                    <Route
                                        path="/systems/:systemId"
                                        element={<SystemPage />}
                                    />
                                    <Route
                                        path="/systems/:systemId/apis/new"
                                        element={<NewApiPage />}
                                    />
                                    <Route
                                        path="/apis/:apiId"
                                        element={<ApiPage />}
                                    />
                                    <Route
                                        path="/apis/:apiId/edit"
                                        element={<EditApiPage />}
                                    />
                                    <Route
                                        path="/search"
                                        element={<SearchPage />}
                                    />
                                    <Route path="/qa" element={<QaPage />} />
                                </Route>
                                <Route
                                    path="/admin/unassigned"
                                    element={
                                        <RequireRole role="platform_admin">
                                            <UnassignedPage />
                                        </RequireRole>
                                    }
                                />
                                <Route
                                    path="/admin/llm"
                                    element={
                                        <RequireRole role="platform_admin">
                                            <LlmSettingsPage />
                                        </RequireRole>
                                    }
                                />
                                <Route
                                    path="/admin/users"
                                    element={
                                        <RequireRole role="platform_admin">
                                            <UsersPage />
                                        </RequireRole>
                                    }
                                />
                                <Route
                                    path="/documents"
                                    element={
                                        <RequireManager>
                                            <DocumentsPage />
                                        </RequireManager>
                                    }
                                />
                                <Route
                                    path="/documents/:documentId"
                                    element={<DocumentPage />}
                                />
                                <Route
                                    path="/review"
                                    element={
                                        <RequireManager>
                                            <ReviewPage />
                                        </RequireManager>
                                    }
                                />
                                <Route
                                    path="/deprecation-hints"
                                    element={
                                        <RequireManager>
                                            <HintsPage />
                                        </RequireManager>
                                    }
                                />
                                <Route path="*" element={<CatalogWelcome />} />
                            </Route>
                        </Routes>
                    </AuthProvider>
                </BrowserRouter>
            </AntApp>
        </ConfigProvider>
    )
}
