/**
 * 全局界面状态：降级开关、toast、确认弹窗。
 * 放在模块级单例里，任何页面都能直接读写，不需要逐层传 props。
 */
import { reactive } from 'vue'
import type { ToastItem } from '../types'

/** 降级模式：模拟向量库故障，检索与问答切换到关键词降级路径。 */
export const ui = reactive({
  degraded: false,

  toggleDegraded() {
    this.degraded = !this.degraded
  },
})

/** toast 队列，2.6 秒后自动移除。 */
export const toasts = reactive<ToastItem[]>([])
let toastSeq = 0

export function toast(msg: string, type: ToastItem['type'] = '') {
  const id = ++toastSeq
  toasts.push({ id, msg, type })
  setTimeout(() => {
    const index = toasts.findIndex((t) => t.id === id)
    if (index >= 0) toasts.splice(index, 1)
  }, 2600)
}

/** 确认弹窗配置。 */
export interface ModalOptions {
  title: string
  /** 允许 HTML 片段，仅用于代码内固定的文案，禁止拼接用户输入。 */
  body: string
  ok?: string
  cancel?: string | null
  danger?: boolean
  onOk?: () => void
}

export const modal = reactive<{ options: ModalOptions | null }>({ options: null })

export function openModal(options: ModalOptions) {
  modal.options = options
}

export function closeModal() {
  modal.options = null
}
