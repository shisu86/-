/**
 * 前端权限判断（仅用于界面展示）。
 *
 * 真正的权限过滤在服务端检索层完成，前端这份判断只决定「能不能点开」，
 * 不构成安全边界。
 */
import type { Doc, Role } from '../types'

/**
 * 是否可读某篇文档。
 * 条件：密级不超过本人上限，且文档科室在可读范围内（'*' 表示全局）。
 * 管理员同样受密级上限约束，只放开部门。
 */
export function canSeeDoc(user: Role, doc: Doc): boolean {
  const inScope = user.scope.includes('*') || user.scope.includes(doc.dept)
  return doc.level <= user.maxLevel && inScope
}

/** 从文档列表中筛出当前用户可读的部分。 */
export function visibleDocs(user: Role, docs: Doc[]): Doc[] {
  return docs.filter((d) => canSeeDoc(user, d))
}
