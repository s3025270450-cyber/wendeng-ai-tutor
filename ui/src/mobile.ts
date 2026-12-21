import { onBeforeUnmount, onMounted } from 'vue'

// Dynamic viewport units handle normal browser chrome. Only compensate for the part
// of an editor that the browser still covers after resizing/panning its own viewport.
export function useMobileViewport() {
  const viewport = window.visualViewport
  if (!viewport) return
  let target: HTMLElement | null = null
  let frame = 0
  let pressing = false
  function clear() {
    target?.style.removeProperty('--covered-bottom')
    target?.style.removeProperty('--covered-top')
    target = null
  }
  function measure() {
    // A button press can blur the editor before click. Do not move the button
    // between pointerdown and pointerup as the keyboard begins to retract.
    if (pressing && !document.hidden) return
    const editor = document.activeElement
    if (document.hidden || Math.abs(viewport!.scale - 1) > 0.01 ||
        !(editor instanceof HTMLElement) ||
        !editor.matches('textarea, input:not([type=range]):not([type=checkbox]), [contenteditable=true]')) {
      clear()
      return
    }
    const pane = editor.closest<HTMLElement>('.composer, .overlay, .entry, .studio')
    const surface = pane?.closest<HTMLElement>('.overlay, .layout, .entry')
    if (!surface || !pane) return clear()
    if (target !== surface) clear()
    target = surface
    const v = viewport!
    const rect = surface.getBoundingClientRect()
    const top = Math.max(0, v.offsetTop - rect.top)
    const bottom = Math.max(0, rect.bottom - v.height - v.offsetTop)
    // An entry form is a normal scrolling document. Give it extra scroll room
    // without feeding its increased height back into the next measurement.
    const space = surface.matches('.entry') ? Math.max(0, innerHeight - v.height - v.offsetTop) : bottom
    surface.style.setProperty('--covered-top', Math.round(surface.matches('.entry') ? 0 : top) + 'px')
    surface.style.setProperty('--covered-bottom', Math.round(space) + 'px')
    if (space > 1 || top > 1) {
      const active = pane.matches('.composer') && pane.clientHeight <= v.height ? pane : editor
      const field = active.getBoundingClientRect()
      if (field.bottom > v.offsetTop + v.height + 1 || field.top < v.offsetTop - 1)
        active.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  }
  function update() {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(measure)
  }
  function hold(event: PointerEvent) {
    pressing = !!target && event.target instanceof Element && !!event.target.closest('button')
  }
  function release() {
    if (!pressing) return
    pressing = false
    update()
  }
  const releaseEvents = ['pointerup', 'pointercancel', 'blur', 'pageshow']
  const events: [EventTarget, string][] = [
    [viewport, 'resize'], [viewport, 'scroll'], [window, 'resize'], [window, 'pageshow'],
    [window, 'orientationchange'], [document, 'focusin'], [document, 'focusout'],
    [document, 'visibilitychange'], [document, 'fullscreenchange'],
  ]
  onMounted(() => {
    document.addEventListener('pointerdown', hold, true)
    for (const event of releaseEvents) window.addEventListener(event, release)
    for (const [node, event] of events) node.addEventListener(event, update)
    update()
  })
  onBeforeUnmount(() => {
    document.removeEventListener('pointerdown', hold, true)
    for (const event of releaseEvents) window.removeEventListener(event, release)
    for (const [node, event] of events) node.removeEventListener(event, update)
    cancelAnimationFrame(frame)
    clear()
  })
}
