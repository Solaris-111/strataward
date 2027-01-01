import { useEffect, useId, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { Trash2 } from 'lucide-react'

const clamp = (n: number, min: number, max: number) => Math.min(Math.max(n, min), Math.max(min, max))

// Both popups use viewport coordinates, even when the trigger is inside a clipping container.
function place(anchor: HTMLElement, bubble: HTMLElement, wrap?: HTMLElement | null) {
  const rect = anchor.getBoundingClientRect()
  const bounds = wrap?.getBoundingClientRect()
  const left = Math.max(8, bounds?.left ?? 0)
  const right = Math.min(innerWidth - 8, bounds?.right ?? innerWidth)
  const target = (rect.left + rect.right) / 2
  bubble.style.maxWidth = Math.max(0, right - left) + 'px'
  const w = bubble.offsetWidth,
    h = bubble.offsetHeight
  const x = clamp(target - w / 2, left, right - w)
  const below = rect.top - h < 16 && rect.bottom + h + 16 < innerHeight
  bubble.style.left = x + 'px'
  bubble.style.top = clamp(below ? rect.bottom + 9 : rect.top - h - 9, 8, innerHeight - h - 8) + 'px'
  bubble.style.setProperty('--arrow-x', clamp(target - x, 12, w - 12) + 'px')
  bubble.dataset.below = String(below)
}

export function Tooltips() {
  const id = useId()
  useEffect(() => {
    const tip = document.createElement('div')
    tip.className = 'pointerTip'
    tip.id = id
    tip.setAttribute('role', 'tooltip')
    let target: HTMLElement | null = null,
      timer: number | undefined
    function hide() {
      clearTimeout(timer)
      if (target?.getAttribute('aria-describedby') === id) target.removeAttribute('aria-describedby')
      target = null
      tip.classList.remove('visible')
      tip.remove()
    }
    function candidate(node: EventTarget | null) {
      if (!(node instanceof Element)) return null
      const anchor = node.closest<HTMLElement>('[data-tip]')
      if (!anchor || anchor.matches(':disabled') || anchor.closest('[inert]')) return null
      return anchor
    }
    function start(el: HTMLElement | null) {
      if (target === el) return
      hide()
      if (!el) return
      target = el
      timer = window.setTimeout(() => {
        if (!el.isConnected || el.closest('[inert]')) return
        const clipped = el.hasAttribute('data-clip') ? el : el.querySelector<HTMLElement>('[data-clip]')
        if (clipped && clipped.scrollWidth <= clipped.clientWidth + 1) return
        const text = el.dataset.tip
        if (!text) return
        tip.textContent = text
        const host = el.closest('dialog') || document.body
        host.append(tip)
        place(el, tip)
        if (!el.hasAttribute('aria-describedby')) el.setAttribute('aria-describedby', id)
        void tip.offsetHeight
        tip.classList.add('visible')
      }, 400)
    }
    function over(e: PointerEvent) {
      if (e.pointerType === 'touch' || !matchMedia('(any-hover:hover)').matches) return
      start(candidate(e.target))
    }
    function out(e: PointerEvent) {
      if (target && candidate(e.relatedTarget) !== target) hide()
    }
    function focus(e: FocusEvent) {
      const el = candidate(e.target)
      if (el?.matches(':focus-visible')) start(el)
      else hide()
    }
    function key(e: KeyboardEvent) {
      if (e.key === 'Escape') hide()
    }
    const observer = new MutationObserver(() => {
      if (target && (!target.isConnected || target.closest('[inert]'))) hide()
    })
    observer.observe(document.body, { childList: true, subtree: true })
    const ctrl = new AbortController(),
      options = { capture: true, signal: ctrl.signal }
    document.addEventListener('pointerover', over, options)
    document.addEventListener('pointerout', out, options)
    document.addEventListener('focusin', focus, options)
    document.addEventListener('keydown', key, options)
    for (const event of ['focusout', 'pointerdown', 'scroll', 'click'])
      document.addEventListener(event, hide, options)
    window.addEventListener('resize', hide, options)
    window.addEventListener('blur', hide, options)
    return () => {
      observer.disconnect()
      ctrl.abort()
      hide()
    }
  }, [id])
  return null
}

type Removal = { name: string; active: boolean; toggle: (on: boolean) => void; remove: () => void }

function useConfirmPosition(
  active: boolean,
  trigger: RefObject<HTMLButtonElement | null>,
  bubble: RefObject<HTMLDivElement | null>,
  cancel: () => void,
) {
  const close = useRef(cancel)
  useLayoutEffect(() => {
    close.current = cancel
  })
  useLayoutEffect(() => {
    if (!active) return
    const button = trigger.current!,
      pop = bubble.current!
    const parent = button.closest<HTMLElement>('.docs')
    function position() {
      place(button, pop, parent)
    }
    function outside(e: Event) {
      if (!pop.contains(e.target as Node) && !button.contains(e.target as Node)) close.current()
    }
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        e.stopPropagation()
        e.preventDefault()
        close.current()
        button.focus({ preventScroll: true })
      }
    }
    position()
    pop.querySelector('button')?.focus({ preventScroll: true })
    const observer = new ResizeObserver(position)
    observer.observe(pop)
    if (parent) observer.observe(parent)
    const ctrl = new AbortController(),
      options = { capture: true, signal: ctrl.signal }
    window.addEventListener('resize', position, options)
    document.addEventListener('scroll', position, options)
    document.addEventListener('pointerdown', outside, options)
    document.addEventListener('focusin', outside, options)
    document.addEventListener('keydown', escape, options)
    return () => {
      observer.disconnect()
      ctrl.abort()
    }
  }, [active, trigger, bubble])
}

export function RemoveDocument({ name, active, toggle, remove }: Removal) {
  const trigger = useRef<HTMLButtonElement>(null),
    bubble = useRef<HTMLDivElement>(null)
  const id = useId()
  const [pressed, setPressed] = useState(false)
  useConfirmPosition(active, trigger, bubble, () => toggle(false))
  return (
    <>
      <button
        className={'removeDoc' + (pressed ? ' pressing' : '')}
        ref={trigger}
        type="button"
        aria-label={'移出 ' + name}
        data-tip="从本地资料库移出"
        aria-haspopup="dialog"
        aria-expanded={active}
        aria-controls={id}
        onPointerDown={() => setPressed(true)}
        onPointerLeave={() => setPressed(false)}
        onPointerUp={() => setPressed(false)}
        onPointerCancel={() => setPressed(false)}
        onClick={(e) => {
          e.stopPropagation()
          toggle(!active)
        }}
      >
        <Trash2 size={17} />
        <span>移出</span>
      </button>
      {createPortal(
        <div
          id={id}
          ref={bubble}
          role="dialog"
          className={'confirmPop' + (active ? ' visible' : '')}
          aria-labelledby={id + '-q'}
          inert={!active}
          aria-hidden={!active}
          onClick={(e) => e.stopPropagation()}
        >
          <b id={id + '-q'}>
            确定移出？<span className="assistive">{name}</span>
          </b>
          <button
            type="button"
            onClick={() => {
              toggle(false)
              trigger.current?.focus({ preventScroll: true })
            }}
          >
            取消
          </button>
          <button
            type="button"
            className="confirmRemove"
            onClick={() => {
              if (!active) return
              const row = trigger.current?.closest('.docRow')
              const adjacent = row?.nextElementSibling || row?.previousElementSibling
              const next =
                adjacent?.querySelector('button') ||
                document.querySelector<HTMLButtonElement>('.library .action')
              toggle(false)
              remove()
              next?.focus({ preventScroll: true })
            }}
          >
            移出
          </button>
        </div>,
        document.body,
      )}
    </>
  )
}
