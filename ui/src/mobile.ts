import { onBeforeUnmount, onMounted } from 'vue'

// Browser UI and the soft keyboard can change the visible height without resizing 100dvh.
export function useMobileViewport() {
  const viewport = window.visualViewport
  if (!viewport) return
  const root = document.documentElement
  const sync = () => {
    if (viewport.scale !== 1) return
    root.style.setProperty('--visible-height', viewport.height + 'px')
    root.style.setProperty('--visible-top', viewport.offsetTop + 'px')
    root.classList.toggle('short-view', viewport.height < 490)
  }
  onMounted(() => {
    sync()
    viewport.addEventListener('resize', sync)
    viewport.addEventListener('scroll', sync)
  })
  onBeforeUnmount(() => {
    viewport.removeEventListener('resize', sync)
    viewport.removeEventListener('scroll', sync)
    root.style.removeProperty('--visible-height')
    root.style.removeProperty('--visible-top')
    root.classList.remove('short-view')
  })
}
