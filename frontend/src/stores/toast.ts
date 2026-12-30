import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface Toast {
  id: number
  tone: 'success' | 'danger' | 'info'
  text: string
}

export const useToastStore = defineStore('toast', () => {
  const toasts = ref<Toast[]>([])
  let seq = 0

  function dismiss(id: number): void {
    toasts.value = toasts.value.filter((t) => t.id !== id)
  }

  function push(tone: Toast['tone'], text: string, ms = 4000): void {
    const id = ++seq
    toasts.value.push({ id, tone, text })
    window.setTimeout(() => dismiss(id), ms)
  }

  return { toasts, push, dismiss }
})
