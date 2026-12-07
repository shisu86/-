export type RoleKey = 'clerk' | 'reviewer' | 'manager' | 'admin'

export interface Role {
  key: RoleKey
  name: string
  short: string
  title: string
  dept: string
  deptName: string
  maxLevel: number
  scope: string[]
  desc: string
}

export interface Doc {
  id: string
  title: string
  dept: string
  deptName: string
  level: number
  type: 'pdf' | 'docx' | 'xlsx'
  pages: number
  chunks: number
  version: number
  status: 'indexed' | 'indexing' | 'offline'
  updated: string
  excerpt: string
}

export type DraftStatus = 'drafting' | 'awaiting_confirm' | 'saved' | 'aborted'

export interface Draft {
  id: string
  title: string
  status: DraftStatus
  updated: string
  owner: string
}

export type TaskStatus = 'parsing' | 'embedding' | 'indexing' | 'success' | 'failed' | 'dead'

export interface TaskItem {
  id: string
  file: string
  status: TaskStatus
  retry: number
  elapsed: string
}

export interface AuditItem {
  time: string
  user: string
  role: string
  action: string
  input: string
  docs: string
  ms: number
  degraded: boolean
  result: 'ok' | 'error'
}

export interface NavItem {
  id: string
  label: string
  ico: string
  roles: RoleKey[]
}

export interface NavGroup {
  group: string
  items: NavItem[]
}

export interface Source {
  n: string
  t: string
}

export interface QaMessage {
  who: 'user' | 'ai'
  text: string
  sources?: Source[]
}

export interface ReviewIssue {
  type: 'err' | 'warn'
  rule: string
  loc: string
  msg: string
}

export interface SearchParams {
  keyword?: string
  dept?: string
  level?: number
  type?: string
}

export interface ToastItem {
  id: number
  msg: string
  type: '' | 'ok' | 'warn' | 'err'
}
