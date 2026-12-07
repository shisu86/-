/**
 * 展示文案与状态徽标映射。
 * 集中在这里，避免各页面各写一套，出现「内部 / 秘密」叫法不一致。
 */
import type { DraftStatus, TaskStatus } from '../types'

/** 密级数值越小越公开。 */
export const LEVEL: Record<number, string> = { 1: '公开', 2: '内部', 3: '秘密', 4: '机密' }

/** 密级对应的徽标样式类（定义在 global.css）。 */
export const LEVEL_CLS: Record<number, string> = { 1: 'lv1', 2: 'lv2', 3: 'lv3', 4: 'lv4' }

export const DEPT_NAME: Record<string, string> = {
  dept_A: '综合科',
  dept_B: '预算科',
  dept_C: '审计科',
}

/** 草稿状态 → 徽标样式与中文名。 */
export function draftBadge(status: DraftStatus): { cls: string; text: string } {
  const map: Record<DraftStatus, [string, string]> = {
    drafting: ['st-run', '生成中'],
    awaiting_confirm: ['st-warn', '待确认'],
    saved: ['st-ok', '已保存'],
    aborted: ['st-idle', '已取消'],
  }
  const [cls, text] = map[status] ?? ['st-idle', status]
  return { cls, text }
}

/** 入库任务状态 → 徽标样式与中文名。 */
export function taskBadge(status: TaskStatus): { cls: string; text: string } {
  const map: Record<TaskStatus, [string, string]> = {
    parsing: ['st-run', '解析中'],
    embedding: ['st-run', '向量化'],
    indexing: ['st-run', '索引中'],
    success: ['st-ok', '成功'],
    failed: ['st-warn', '失败'],
    dead: ['st-err', '死信'],
  }
  const [cls, text] = map[status] ?? ['st-idle', status]
  return { cls, text }
}
