import { onBeforeUnmount, onMounted } from 'vue'

// Dynamic viewport units handle normal browser chrome. Only compensate for the part
// of an editor that the browser still covers after resizing/panning its own viewport.
export function useMobileViewport() {
  const viewport = window.visualViewport
  if (!viewport) return
  let target: HTMLElement | null = null
  let frame = 0
  function clear() {
    target?.style.removeProperty('--covered-bottom')
    target?.style.removeProperty('--covered-top')
    target = null
  }
  function measure() {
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
      const field = editor.getBoundingClientRect()
      if (field.bottom > v.offsetTop + v.height + 1 || field.top < v.offsetTop - 1)
        editor.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }
  }
  function update() {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(measure)
  }
  const events: [EventTarget, string][] = [
    [viewport, 'resize'], [viewport, 'scroll'], [window, 'resize'], [window, 'pageshow'],
    [window, 'orientationchange'], [document, 'focusin'], [document, 'focusout'],
    [document, 'visibilitychange'], [document, 'fullscreenchange'],
  ]
  onMounted(() => {
    for (const [node, event] of events) node.addEventListener(event, update)
    update()
  })
  onBeforeUnmount(() => {
    for (const [node, event] of events) node.removeEventListener(event, update)
    cancelAnimationFrame(frame)
    clear()
  })
}
