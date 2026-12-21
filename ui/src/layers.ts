import { nextTick, watch, type Ref } from 'vue'

export function cycleFocus(event: KeyboardEvent) {
  const layer = event.currentTarget as HTMLElement
  const items = Array.from(layer.querySelectorAll<HTMLElement>(
    'button, a[href], input, select, textarea, [tabindex]',
  )).filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert]') &&
    el.getClientRects().length && getComputedStyle(el).visibility === 'visible')
  const first = items.at(0)
  const last = items.at(-1)
  if (!first || !last) return event.preventDefault()
  if (!items.includes(document.activeElement as HTMLElement) ||
      document.activeElement === (event.shiftKey ? first : last)) {
    event.preventDefault()
    ;(event.shiftKey ? last : first).focus()
  }
}

// Keep a single return point when the drawer opens a form or a form changes steps.
// Pointer activation of a button does not always move document.activeElement.
export function useLayers(menu: Ref<boolean>, modal: Ref<string>, opener: Ref<HTMLElement | null>) {
  let origin: HTMLElement | undefined
  function remember(event: MouseEvent) {
    if (menu.value || modal.value) return
    origin = (event.target as Element).closest<HTMLElement>('button') ?? undefined
  }
  watch(opener, (el, _, cleanup) => {
    if (!el) return
    const observer = new ResizeObserver(() => {
      if (!el.getClientRects().length) menu.value = false
    })
    observer.observe(el)
    cleanup(() => observer.disconnect())
  }, { flush: 'post' })
  watch([menu, modal], async ([drawer, form], [wasDrawer, wasForm]) => {
    if (drawer || form) {
      if (!wasDrawer && !wasForm && !origin && document.activeElement instanceof HTMLElement)
        origin = document.activeElement
      if (drawer) {
        await nextTick()
        document.querySelector<HTMLElement>('aside.reveal .mobile')?.focus()
      }
      return
    }
    const trigger = origin
    origin = undefined
    await nextTick()
    if (modal.value || menu.value) return
    const visible = trigger?.isConnected && trigger.getClientRects().length &&
      getComputedStyle(trigger).visibility === 'visible' && !trigger.matches(':disabled')
    const fallback = opener.value?.getClientRects().length ? opener.value :
      document.querySelector<HTMLElement>('aside .lesson.on')
    ;(visible ? trigger : fallback)?.focus({ preventScroll: true })
  })
  return { remember }
}
