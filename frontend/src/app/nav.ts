import { Activity, Bot, Boxes, Database, LayoutDashboard, Network, PlugZap, ScrollText, Settings, Workflow } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

export type NavItem = { to: string; label: string; icon: LucideIcon; adminOnly?: boolean }
export type NavGroup = { label: string; items: NavItem[] }

export const NAV: NavGroup[] = [
  { label: 'Overview', items: [{ to: '/', label: 'Dashboard', icon: LayoutDashboard }] },
  {
    label: 'Data',
    items: [
      { to: '/integrations', label: 'Integrations', icon: PlugZap },
      { to: '/data-sources', label: 'Data Sources', icon: Database },
      { to: '/ontology', label: 'Ontology Studio', icon: Network },
    ],
  },
  {
    label: 'Intelligence',
    items: [
      { to: '/agent', label: 'AI Agent', icon: Bot },
      { to: '/workflows', label: 'Workflows', icon: Workflow },
    ],
  },
  {
    label: 'Governance',
    items: [
      { to: '/audit', label: 'Audit Logs', icon: ScrollText, adminOnly: true },
      { to: '/settings', label: 'Settings', icon: Settings },
    ],
  },
]

export const BRAND_ICON = Boxes
export const ACTIVITY_ICON = Activity
