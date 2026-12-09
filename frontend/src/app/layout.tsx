import { useQuery } from '@tanstack/react-query'
import { ChevronDown, CornerDownLeft, LogOut, Menu, Search, Settings as SettingsIcon, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '@/app/auth'
import { NAV, type NavItem } from '@/app/nav'
import { Logo } from '@/components/brand/logo'
import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { api, type Organization } from '@/lib/api/client'
import { cn } from '@/lib/utils'

function useVisibleNav() {
  const { user } = useAuth()
  return useMemo(
    () => NAV.map((g) => ({ ...g, items: g.items.filter((i) => !i.adminOnly || user?.role === 'admin') })).filter((g) => g.items.length > 0),
    [user?.role],
  )
}

function initialsOf(name: string | undefined) {
  return (name ?? '?').split(' ').map((p) => p[0]).slice(0, 2).join('').toUpperCase()
}

function WorkspaceCard() {
  const org = useQuery({ queryKey: ['org'], queryFn: () => api<Organization>('/org') })
  const name = org.data?.name ?? '…'
  return (
    <div className="flex items-center gap-3 rounded-xl border border-border/80 bg-muted/60 p-2.5">
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white text-[13px] font-semibold text-foreground shadow-soft ring-1 ring-border">
        {name.charAt(0)}
      </div>
      <div className="min-w-0">
        <p className="truncate text-[13px] font-medium leading-tight">{name}</p>
        <p className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">{org.data?.workspace_code ?? ''}</p>
      </div>
    </div>
  )
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { user } = useAuth()
  const groups = useVisibleNav()
  return (
    <div className="flex h-full flex-col gap-5 p-4">
      <div className="px-1 pt-1"><Logo /></div>
      <WorkspaceCard />
      <nav className="-mx-1 flex-1 space-y-5 overflow-y-auto px-1" aria-label="Main">
        {groups.map((group) => (
          <div key={group.label}>
            <div className="eyebrow px-3 pb-1.5 text-muted-foreground/80">{group.label}</div>
            <ul className="space-y-0.5">
              {group.items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === '/'}
                    onClick={onNavigate}
                    className={({ isActive }) => cn(
                      'group flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] transition-all duration-150',
                      isActive
                        ? 'surface-obsidian font-medium text-white shadow-[0_8px_20px_-10px_rgba(15,18,34,0.8)]'
                        : 'text-muted-foreground hover:bg-foreground/[0.04] hover:text-foreground',
                    )}
                  >
                    {({ isActive }) => (
                      <>
                        <item.icon className={cn('h-4 w-4 transition-colors', isActive ? 'text-[#A9B6F2]' : 'text-muted-foreground/80 group-hover:text-foreground')} />
                        <span className="flex-1">{item.label}</span>
                        {isActive && <span className="h-1.5 w-1.5 rounded-full bg-[#A9B6F2] shadow-[0_0_8px_#A9B6F2]" aria-hidden />}
                      </>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
      <div className="flex items-center gap-3 border-t border-border/80 pt-4">
        <Avatar><AvatarFallback>{initialsOf(user?.full_name)}</AvatarFallback></Avatar>
        <div className="min-w-0 flex-1 leading-tight">
          <p className="truncate text-[13px] font-medium">{user?.full_name}</p>
          <p className="truncate text-[11px] capitalize text-muted-foreground">{user?.role}</p>
        </div>
      </div>
    </div>
  )
}

/** Quick page finder in the top bar. Filters the pages the user can open; Enter opens the first match. */
function PageSearch() {
  const groups = useVisibleNav()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const items: (NavItem & { group: string })[] = groups.flatMap((g) => g.items.map((i) => ({ ...i, group: g.label })))
  const matches = items.filter((i) => i.label.toLowerCase().includes(query.trim().toLowerCase()))

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); inputRef.current?.focus() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  function go(to: string) { setQuery(''); setOpen(false); inputRef.current?.blur(); navigate(to) }

  return (
    <div className="relative hidden md:block">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
      <input
        ref={inputRef}
        type="search"
        value={query}
        onChange={(e) => { setQuery(e.target.value); setOpen(true) }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => { if (e.key === 'Enter' && matches[0]) go(matches[0].to); if (e.key === 'Escape') inputRef.current?.blur() }}
        placeholder="Jump to page…"
        aria-label="Jump to page"
        className="h-9 w-64 rounded-full border border-border bg-white/80 pl-9 pr-12 text-[13px] shadow-[inset_0_1px_2px_rgba(18,21,42,0.04)] transition-all placeholder:text-muted-foreground focus:w-72 focus:border-primary/40 focus:outline-none focus:ring-4 focus:ring-primary/15"
      />
      <kbd className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 rounded border border-border bg-muted px-1.5 font-mono text-[10px] text-muted-foreground">⌘K</kbd>
      {open && (
        <div className="absolute right-0 top-11 z-50 w-72 overflow-hidden rounded-xl border border-white/70 bg-popover/95 p-1.5 shadow-lift backdrop-blur-md animate-fade-up">
          {matches.length === 0 && <p className="px-3 py-2.5 text-[13px] text-muted-foreground">No pages match “{query}”.</p>}
          {matches.map((m, i) => (
            <button
              key={m.to}
              type="button"
              onMouseDown={(e) => { e.preventDefault(); go(m.to) }}
              className={cn('flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-[13px] hover:bg-accent', i === 0 && query && 'bg-accent')}
            >
              <m.icon className="h-4 w-4 text-muted-foreground" />
              <span className="flex-1">{m.label}</span>
              <span className="text-[11px] text-muted-foreground">{m.group}</span>
              {i === 0 && query && <CornerDownLeft className="h-3.5 w-3.5 text-muted-foreground" />}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

const TITLES: Record<string, string> = Object.fromEntries(NAV.flatMap((g) => g.items.map((i) => [i.to, i.label])))

export function AppLayout() {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const [open, setOpen] = useState(false)
  const section = NAV.find((g) => g.items.some((i) => i.to === pathname))?.label

  return (
    <div className="flex min-h-screen">
      <aside className="fixed inset-y-0 left-0 hidden w-[17rem] p-3 lg:block">
        <div className="surface-glass h-full rounded-2xl border border-white/80 shadow-lift ring-1 ring-foreground/[0.04]"><Sidebar /></div>
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-obsidian/40 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 p-3 animate-fade-up">
            <div className="relative h-full rounded-2xl border border-white/80 bg-white shadow-lift">
              <Button variant="ghost" size="icon" className="absolute right-3 top-3" onClick={() => setOpen(false)} aria-label="Close menu"><X /></Button>
              <Sidebar onNavigate={() => setOpen(false)} />
            </div>
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-[17rem]">
        <div className="sticky top-0 z-30 px-3 pt-3 lg:pl-0">
          <header className="surface-glass flex h-14 items-center gap-3 rounded-2xl border border-white/80 px-3 shadow-soft ring-1 ring-foreground/[0.04] sm:px-5">
            <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu /></Button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-2 text-[13px]">
              {section && <span className="hidden text-muted-foreground sm:inline">{section}</span>}
              {section && <span className="hidden text-muted-foreground/50 sm:inline">/</span>}
              <span className="truncate font-medium">{TITLES[pathname] ?? ''}</span>
            </nav>
            <div className="ml-auto flex items-center gap-3">
              <PageSearch />
              <Badge variant="warning" className="hidden sm:inline-flex">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" aria-hidden />Development
              </Badge>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button className="flex items-center gap-2 rounded-full border border-transparent py-1 pl-1 pr-2 transition-colors hover:border-border hover:bg-white/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    <Avatar><AvatarFallback>{initialsOf(user?.full_name)}</AvatarFallback></Avatar>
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
        </div>
        <main key={pathname} className="mx-auto w-full max-w-[1320px] flex-1 px-4 py-8 animate-fade-up sm:px-8"><Outlet /></main>
      </div>
    </div>
  )
}
