import { ref } from 'vue'

export const readingSizes = [100, 115, 130, 150] as const
export type ReadingSize = typeof readingSizes[number]
const key = 'wendeng-reading-size'
const size = ref<ReadingSize>(100)
const stored = ref(true)
function apply(value: ReadingSize) {
  size.value = value
  document.documentElement.style.setProperty('--reading-scale', value + '%')
}
try {
  const saved = Number(localStorage.getItem(key))
  apply(readingSizes.find(n => n === saved) ?? 100)
} catch {
  stored.value = false
}

export function useReadingSize() {
  function choose(value: ReadingSize) {
    apply(value)
    try {
      localStorage.setItem(key, String(value))
      stored.value = true
    } catch {
      stored.value = false
    }
  }
  return { size, stored, choose }
}
