import { nextTick, ref, useTemplateRef, watch } from 'vue'

// Keep a reading anchor inside the message, even when an earlier formula or
// illustration changes height. One controller owns both streaming and resize.
export function useConversationScroll() {
  const scroller = ref<HTMLElement>()
  const list = useTemplateRef<HTMLElement>('messageList')
  const unread = ref(false)
  let following = true
  let anchor: { el: Element; offset: number } | undefined
  function remember() {
    const box = scroller.value
    if (!box || !list.value) return
    const top = box.getBoundingClientRect().top
    const message = Array.from(list.value.children).find(el => el.getBoundingClientRect().bottom > top)
    if (!message) return
    const part = Array.from(message.querySelectorAll('.rich > *, .player, .bubble, .callout'))
      .find(el => el.getBoundingClientRect().bottom > top && el.getBoundingClientRect().top < top + box.clientHeight)
    const el = part || message
    anchor = { el, offset: el.getBoundingClientRect().top - top }
  }
  function onScroll() {
    const box = scroller.value
    if (!box || !list.value) return
    following = box.scrollHeight - box.clientHeight - box.scrollTop < 20
    if (following) {
      unread.value = false
      anchor = undefined
    } else remember()
  }
  function position() {
    const box = scroller.value
    if (!box || !list.value) return
    if (following) box.scrollTop = box.scrollHeight
    else if (anchor && box.contains(anchor.el)) {
      const delta = anchor.el.getBoundingClientRect().top - box.getBoundingClientRect().top - anchor.offset
      if (Math.abs(delta) > 0.5) box.scrollTop += delta
    }
  }
  function bottom() {
    following = true
    anchor = undefined
    unread.value = false
    return nextTick(position)
  }
  function appended() {
    if (!following) unread.value = true
    return nextTick(position)
  }
  function showScene() {
    if (!following) return
    const player = list.value?.querySelector('.assistant:last-of-type .player')
    if (player) {
      const explanation = player.classList.contains('lab') && player.closest('.assistant')?.querySelector('.rich')
      const start = explanation || player
      start.scrollIntoView({ block: 'start', inline: 'nearest' })
      onScroll()
    }
  }
  watch([scroller, list], ([box, content], _, cleanup) => {
    if (!box || !content) return
    const observer = new ResizeObserver(position)
    observer.observe(box)
    observer.observe(content)
    box.addEventListener('scroll', onScroll, { passive: true })
    cleanup(() => {
      observer.disconnect()
      box.removeEventListener('scroll', onScroll)
      anchor = undefined
    })
  }, { flush: 'post' })
  return { scroller, bottom, appended, unread, showScene }
}
