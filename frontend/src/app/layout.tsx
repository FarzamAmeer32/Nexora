import { useQuery } from '@tanstack/react-query'
import { ChevronDown, LogOut, Menu, Settings as SettingsIcon, X } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '@/app/auth'
import { NAV } from '@/app/nav'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { api, type Organization } from '@/lib/api/client'
import { cn } from '@/lib/utils'

function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden>
        <rect width="32" height="32" rx="8" fill="#5065B5" />
        <path d="M9 22V10l14 12V10" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div className="leading-tight">
        <div className="text-[15px] font-semibold tracking-tight text-white">Nexora</div>
        <div className="text-[11px] text-sidebar-foreground/80">AI Context &amp; Integration</div>
      </div>
    </div>
  )
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { user } = useAuth()
  const org = useQuery({ queryKey: ['org'], queryFn: () => api<Organization>('/org') })
  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="px-5 py-5"><Logo /></div>
      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-2" aria-label="Main">
        {NAV.map((group) => (
          <div key={group.label}>
            <div className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-sidebar-foreground/60">{group.label}</div>
            <ul className="space-y-0.5">
              {group.items.filter((i) => !i.adminOnly || user?.role === 'admin').map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === '/'}
                    onClick={onNavigate}
                    className={({ isActive }) => cn(
                      'flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors',
                      isActive ? 'bg-sidebar-active font-medium text-white shadow-[inset_2px_0_0_#8FA0E0]' : 'hover:bg-white/5 hover:text-white',
                    )}
                  >
                    <item.icon className="h-4 w-4" />
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="border-t border-white/10 px-5 py-4 text-xs">
        <div className="truncate font-medium text-white">{org.data?.name ?? '…'}</div>
        <div className="mt-0.5 font-mono text-[11px] text-sidebar-foreground/70">{org.data?.workspace_code ?? ''}</div>
      </div>
    </div>
  )
}

const TITLES: Record<string, string> = Object.fromEntries(NAV.flatMap((g) => g.items.map((i) => [i.to, i.label])))

export function AppLayout() {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const section = NAV.find((g) => g.items.some((i) => i.to === pathname))?.label
  const initials = (user?.full_name ?? '?').split(' ').map((p) => p[0]).slice(0, 2).join('')

  return (
    <div className="flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 hidden w-64 lg:block"><Sidebar /></aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-foreground/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 shadow-xl">
            <Button variant="ghost" size="icon" className="absolute right-2 top-4 text-white hover:bg-white/10" onClick={() => setOpen(false)} aria-label="Close menu"><X /></Button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur sm:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu /></Button>
          <div className="flex min-w-0 items-center gap-2 text-sm">
            {section && <span className="hidden text-muted-foreground sm:inline">{section}</span>}
            {section && <span className="hidden text-muted-foreground/60 sm:inline">/</span>}
            <span className="truncate font-medium">{TITLES[pathname] ?? ''}</span>
          </div>
          <div className="ml-auto flex items-center gap-3">
            <Badge variant="warning" className="hidden sm:inline-flex">Development environment</Badge>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button className="flex items-center gap-2 rounded-md px-1.5 py-1 hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  <Avatar><AvatarFallback>{initials}</AvatarFallback></Avatar>
                  <div className="hidden text-left leading-tight sm:block">
                    <div className="text-sm font-medium">{user?.full_name}</div>
                    <div className="text-xs capitalize text-muted-foreground">{user?.role}</div>
                  </div>
                  <ChevronDown className="h-4 w-4 text-muted-foreground" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuLabel>
                  <div className="font-medium">{user?.full_name}</div>
                  <div className="text-xs text-muted-foreground">{user?.email}</div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild><Link to="/settings"><SettingsIcon />Settings</Link></DropdownMenuItem>
                <DropdownMenuItem onSelect={() => void logout()}><LogOut />Sign out</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-8"><Outlet /></main>
      </div>
    </div>
  )
}
