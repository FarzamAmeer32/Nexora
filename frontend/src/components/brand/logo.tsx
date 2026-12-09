import { useId } from 'react'
import { cn } from '@/lib/utils'

/** Nexora mark: an "N" stroke on a brand gradient tile. */
export function LogoMark({ className }: { className?: string }) {
  const id = useId()
  return (
    <svg viewBox="0 0 32 32" className={cn('h-8 w-8 shrink-0', className)} aria-hidden>
      <defs>
        <linearGradient id={`${id}-bg`} x1="0" y1="0" x2="32" y2="32" gradientUnits="userSpaceOnUse">
          <stop stopColor="#202641" />
          <stop offset="1" stopColor="#0F1222" />
        </linearGradient>
        <linearGradient id={`${id}-fg`} x1="8" y1="8" x2="24" y2="24" gradientUnits="userSpaceOnUse">
          <stop stopColor="#A9B6F2" />
          <stop offset="0.55" stopColor="#ffffff" />
          <stop offset="1" stopColor="#C3BBFF" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill={`url(#${id}-bg)`} />
      <rect x="0.5" y="0.5" width="31" height="31" rx="8.5" fill="none" stroke="#5065B5" strokeOpacity="0.55" />
      <path d="M10 22V10l12 12V10" fill="none" stroke={`url(#${id}-fg)`} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function Logo({ tone = 'dark', subtitle = 'AI Context & Integration' }: { tone?: 'dark' | 'light'; subtitle?: string | null }) {
  return (
    <div className="flex items-center gap-2.5">
      <LogoMark />
      <div className="leading-tight">
        <div className={cn('text-[15px] font-semibold tracking-tight', tone === 'light' ? 'text-white' : 'text-foreground')}>Nexora</div>
        {subtitle && <div className={cn('text-[11px]', tone === 'light' ? 'text-obsidian-muted' : 'text-muted-foreground')}>{subtitle}</div>}
      </div>
    </div>
  )
}
