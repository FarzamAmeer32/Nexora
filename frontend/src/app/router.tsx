import { createBrowserRouter } from 'react-router-dom'
import { NotFound, RequireAuth, RequirePermission } from '@/app/guards'
import { AppLayout } from '@/app/layout'
import { AgentPage } from '@/features/agent/agent-page'
import { GovernancePage } from '@/features/governance/governance-page'
import { AuditPageView } from '@/features/audit/audit-page'
import { LoginPage } from '@/features/auth/login-page'
import { DashboardPage } from '@/features/dashboard/dashboard-page'
import { DataSourcesPage } from '@/features/data-sources/data-sources-page'
import { IntegrationsPage } from '@/features/integrations/integrations-page'
import { OntologyPage } from '@/features/ontology/ontology-page'
import { SettingsPage } from '@/features/settings/settings-page'
import { WorkflowsPage } from '@/features/workflows/workflows-page'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    path: '/',
    element: <RequireAuth><AppLayout /></RequireAuth>,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'integrations', element: <IntegrationsPage /> },
      { path: 'data-sources', element: <DataSourcesPage /> },
      { path: 'ontology', element: <OntologyPage /> },
      { path: 'agent', element: <AgentPage /> },
      { path: 'workflows', element: <WorkflowsPage /> },
      { path: 'governance', element: <RequirePermission permission="tools:govern"><GovernancePage /></RequirePermission> },
      { path: 'audit', element: <RequirePermission permission="audit:read"><AuditPageView /></RequirePermission> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])
