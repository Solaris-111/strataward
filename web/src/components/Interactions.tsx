import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { X } from 'lucide-react'

export function Chevron() {
  return (
    <svg className="menuArrow" viewBox="0 0 12 12" width="13" height="13" fill="none" aria-hidden="true">
      <path
        d="M3 4.6 L6 7.4 L9 4.6"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

type MenuProps = {
  kind: 'team' | 'route' | 'layers'
  tip?: string
  glass?: boolean
  label: string
  trigger: ReactNode
  children: ReactNode
}
export function DropMenu({ kind, label, tip, trigger, children, glass }: MenuProps) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const host = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const initial = useRef(0)
  function items() {
    return Array.from(panel.current?.querySelectorAll<HTMLButtonElement>('button:enabled') ?? [])
  }
  function close(restore: boolean) {
    if (restore) button.current?.focus({ preventScroll: true })
    setOpen(false)
  }
  useLayoutEffect(() => {
    if (!open) return
    function place() {
      const menu = panel.current!,
        anchor = button.current!.getBoundingClientRect()
      const width = menu.offsetWidth
      const preferred =
        kind === 'team' || (kind === 'layers' && innerWidth <= 850) ? anchor.right - width : anchor.left
      const x = Math.max(10, Math.min(preferred, document.documentElement.clientWidth - width - 10))
      const above = innerHeight - anchor.bottom < 180 && anchor.top > innerHeight - anchor.bottom
      menu.style.right = 'auto'
      menu.style.left = x - host.current!.getBoundingClientRect().left + 'px'
      menu.style.setProperty(
        '--available',
        Math.max(84, (above ? anchor.top : innerHeight - anchor.bottom) - 20) + 'px',
      )
      menu.dataset.above = String(above)
    }
    place()
    if (initial.current) {
      items()[initial.current > 0 ? 0 : items().length - 1]?.focus()
      initial.current = 0
    }
    function outside(e: Event) {
      if (!host.current?.contains(e.target as Node)) close(false)
    }
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.stopPropagation()
        e.preventDefault()
        close(true)
      }
    }
    window.addEventListener('resize', place)
    document.addEventListener('pointerdown', outside, true)
    document.addEventListener('focusin', outside, true)
    document.addEventListener('keydown', escape, true)
    return () => {
      window.removeEventListener('resize', place)
      document.removeEventListener('pointerdown', outside, true)
      document.removeEventListener('focusin', outside, true)
      document.removeEventListener('keydown', escape, true)
    }
  }, [open, kind])
  return (
    <div
      className={'menuHost menu-' + kind + (open ? ' open' : '')}
      ref={host}
      onKeyDown={(e) => {
        if (e.key === 'Tab' || !['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return
        e.preventDefault()
        const direction = e.key === 'ArrowDown' || e.key === 'Home' ? 1 : -1
        if (!open) {
          initial.current = direction
          setOpen(true)
          return
        }
        const list = items(),
          at = list.indexOf(e.target as HTMLButtonElement)
        const next =
          e.key === 'Home'
            ? 0
            : e.key === 'End'
              ? list.length - 1
              : at < 0
                ? direction === 1
                  ? 0
                  : list.length - 1
                : (at + direction + list.length) % list.length
        list[next]?.focus()
      }}
    >
      <button
        type="button"
        ref={button}
        className={'trigger' + (kind === 'route' ? ' chooser' : '') + (glass ? ' glass' : '')}
        data-tip={open ? undefined : tip}
        aria-label={label}
        aria-controls={id}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {trigger}
        <Chevron />
      </button>
      <div
        ref={panel}
        className="dropPanel"
        id={id}
        role="menu"
        aria-label={label}
        inert={!open}
        aria-hidden={!open}
        onClick={(e) => {
          const choice = (e.target as Element).closest('button')
          if (choice && choice.getAttribute('role') !== 'menuitemcheckbox') close(true)
        }}
      >
        {children}
      </div>
    </div>
  )
}

type PreviewProps = {
  open: boolean
  label: string
  close: () => void
  children: ReactNode
  identity?: string
}
export function Preview({ open, label, close, children, identity }: PreviewProps) {
  const rail = useRef<HTMLElement>(null)
  const exit = useRef<HTMLButtonElement>(null)
  const closeRef = useRef(close)
  useLayoutEffect(() => {
    closeRef.current = close
  })
  useLayoutEffect(() => {
    const panel = rail.current!
    if (!open) return
    const media = matchMedia('(max-width:899px)')
    const list = panel.previousElementSibling as HTMLElement
    const header = document.querySelector('header')!
    const main = panel.closest('main')!
    const nearby = [
      list,
      header,
      ...Array.from(main.children).filter(
        (el): el is HTMLElement => el instanceof HTMLElement && !el.contains(panel),
      ),
    ]
    function sync() {
      for (const element of nearby) element.inert = media.matches
      if (media.matches) exit.current?.focus({ preventScroll: true })
    }
    sync()
    media.addEventListener('change', sync)
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('dialog[open]')) {
        e.preventDefault()
        closeRef.current()
      }
    }
    window.addEventListener('keydown', escape)
    return () => {
      media.removeEventListener('change', sync)
      for (const element of nearby) element.inert = false
    }
  }, [open])
  useEffect(() => {
    if (open && rail.current) rail.current.scrollTop = 0
  }, [identity, open])
  return (
    <aside
      className={'previewRail' + (open ? ' revealed' : '')}
      role="region"
      aria-label={label}
      aria-hidden={!open}
      inert={!open}
      ref={rail}
    >
      <div className="previewInner">
        <div className="between previewTop">
          <b>{label}</b>
          <button ref={exit} aria-label="关闭" data-tip="关闭预览" onClick={close}>
            <X size={20} />
          </button>
        </div>
        <div className="previewContent" key={identity} aria-live="polite">
          {children}
        </div>
      </div>
    </aside>
  )
}
