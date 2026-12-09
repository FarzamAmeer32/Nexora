import { cn } from '@/lib/utils'

export function JsonView({ value, className }: { value: unknown; className?: string }) {
  return (
    <pre className={cn('max-h-80 overflow-auto rounded-lg bg-obsidian p-3 font-mono text-[11.5px] leading-relaxed text-[#D6DCF5]', className)}>
      {JSON.stringify(value, null, 2)}
    </pre>
  )
}
