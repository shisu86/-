/**
 * 数据访问层（唯一的数据出入口）。
 *
 * 当前阶段所有函数都由本地 mock 实现，页面只依赖这里的函数签名。
 * 后端接口就绪后，逐个把函数体换成 HTTP 调用即可，组件不需要改动。
 * 约定：函数一律返回 Promise，调用方按异步处理；返回对象做浅拷贝，
 * 避免页面修改 mock 常量污染后续请求。
 */
import { DEPT_NAME } from '../utils/labels'
import {
  AUDITS,
  DOCS,
  DRAFTS,
  REVIEW_ISSUES,
  ROLES,
  SAMPLE_DRAFT,
  TASKS,
} from '../mock/data'
import type {
  AuditItem,
  Doc,
  DocDetail,
  Draft,
  ReviewIssue,
  Role,
  RoleKey,
  SearchParams,
  SearchResultItem,
  Source,
  TaskItem,
  TaskStatus,
} from '../types'
import { BASE_URL, request } from './http'
import { auth } from '../stores/auth'

/** 模拟网络延迟，让加载态、打字机等交互在开发时可见。 */
const delay = (ms = 150) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/** 角色列表：登录页的身份卡片。 */
export async function fetchRoles(): Promise<Role[]> {
  await delay(60)
  return Object.values(ROLES).map((r) => ({ ...r, scope: [...r.scope] }))
}

/** 全部文档：知识库管理端使用；检索场景请用 searchDocs。 */
export async function fetchDocs(): Promise<Doc[]> {
  await delay()
  return DOCS.map((d) => ({ ...d }))
}

/** 按 ID 取单篇文档；不存在返回 undefined，由页面决定是否转 404/403。 */
export async function fetchDoc(id: string): Promise<Doc | undefined> {
  await delay(80)
  const doc = DOCS.find((d) => d.id === id)
  return doc ? { ...doc } : undefined
}

/**
 * 条件检索。
 * mock 阶段只做字段匹配；真实实现中，权限条件必须下推到检索层（Milvus/ES），
 * 不能在这里召回后再过滤。
 */
export async function searchDocs(params: SearchParams): Promise<Doc[]> {
  await delay(180)
  const keyword = (params.keyword ?? '').trim()
  let list = [...DOCS]
  if (keyword) {
    list = list.filter((d) => (d.title + d.excerpt).includes(keyword))
  }
  if (params.dept) {
    list = list.filter((d) => d.dept === params.dept)
  }
  if (params.level != null) {
    list = list.filter((d) => d.level <= params.level!)
  }
  if (params.type) {
    list = list.filter((d) => d.type === params.type)
  }
  return list.map((d) => ({ ...d }))
}

interface BackendKbStats {
  documents_total: number
  documents_indexed: number
  documents_failed: number
  chunks_total: number
  tasks_active: number
  tasks_failed: number
  tasks_dead: number
  drafts_total: number
  drafts_awaiting_confirm: number
  week_usage: number
}

export interface KbStats {
  documentsTotal: number
  documentsIndexed: number
  documentsFailed: number
  chunksTotal: number
  tasksActive: number
  tasksFailed: number
  tasksDead: number
  draftsTotal: number
  draftsAwaitingConfirm: number
  weekUsage: number
}

/**
 * 工作台统计：服务端按调用者可见范围计算，前端不再自行过滤。
 * 失败直接抛出，由页面决定回退到占位数字。
 */
export async function fetchKbStats(): Promise<KbStats> {
  const body = await request<BackendKbStats>('/v1/kb/stats')
  return {
    documentsTotal: body.documents_total,
    documentsIndexed: body.documents_indexed,
    documentsFailed: body.documents_failed,
    chunksTotal: body.chunks_total,
    tasksActive: body.tasks_active,
    tasksFailed: body.tasks_failed,
    tasksDead: body.tasks_dead,
    draftsTotal: body.drafts_total,
    draftsAwaitingConfirm: body.drafts_awaiting_confirm,
    weekUsage: body.week_usage,
  }
}

/** 我的草稿列表：真实接口优先，失败回退 mock。 */
export async function fetchMyDrafts(): Promise<Draft[]> {
  try {
    const body = await request<{
      items: { thread_id: string; title: string | null; status: string; updated_at: string }[]
    }>('/v1/draft')
    return body.items.map((item) => ({
      id: item.thread_id,
      title: item.title ?? '（未命名草稿）',
      status: item.status as Draft['status'],
      updated: item.updated_at.slice(0, 19).replace('T', ' '),
      owner: '我',
    }))
  } catch {
    await delay(80)
    return DRAFTS.map((d) => ({ ...d }))
  }
}

/** mock 草稿列表，起草页从 query 恢复时兜底使用。 */
export async function fetchDrafts(): Promise<Draft[]> {
  await delay(80)
  return DRAFTS.map((d) => ({ ...d }))
}

/** 把两个时间点换算成「耗时」展示文本。 */
function elapsedText(start: string, end: string | null): string {
  const seconds = Math.max(
    0,
    Math.round(((end ? new Date(end) : new Date()).getTime() - new Date(start).getTime()) / 1000),
  )
  if (seconds < 60) return `${seconds}s`
  return `${Math.floor(seconds / 60)}m${seconds % 60}s`
}

/** 入库任务列表：优先真实接口，失败回退 mock。 */
export async function fetchTasks(): Promise<TaskItem[]> {
  try {
    const body = await request<{ items: BackendTask[] }>('/v1/kb/tasks?size=100')
    return body.items.map((task) => ({
      id: task.task_id,
      file: task.file_name ?? task.task_id.slice(0, 8),
      status: task.status as TaskStatus,
      retry: task.retry_count,
      elapsed: elapsedText(task.created_at, task.finished_at),
    }))
  } catch {
    await delay(80)
    return TASKS.map((t) => ({ ...t }))
  }
}

interface BackendAudit {
  user_id: string
  role: string | null
  dept_id: string | null
  action: string
  request_id: string | null
  retrieved_doc_ids: string[] | null
  latency_ms: number | null
  degraded: boolean
  result_status: string
  created_at: string
}

/** 审计记录：服务端按角色收窄范围；后端不可用时回退 mock。 */
export async function fetchAudits(): Promise<AuditItem[]> {
  try {
    const body = await request<{ items: BackendAudit[] }>('/v1/audit?size=100')
    return body.items.map((item) => ({
      time: item.created_at.slice(0, 19).replace('T', ' '),
      user: item.user_id,
      role: item.role ?? '',
      action: item.action,
      input: item.request_id ?? '',
      docs: item.retrieved_doc_ids?.length ? `${item.retrieved_doc_ids.length} 篇` : '—',
      ms: item.latency_ms ?? 0,
      degraded: item.degraded,
      result: item.result_status === 'ok' ? 'ok' : 'error',
    }))
  } catch {
    await delay(80)
    return AUDITS.map((a) => ({ ...a }))
  }
}

/**
 * 知识问答。
 * degraded=true 表示向量检索不可用，走关键词降级，回答里必须提示结果可能不完整。
 */
export async function askQuestion(
  question: string,
  degraded: boolean,
): Promise<{ answer: string; sources: Source[] }> {
  await delay(200)
  if (degraded) {
    return {
      answer: `当前向量检索不可用，已使用关键词检索。根据可读范围内的材料，「${question}」相关要点如下：专项资金应当专款专用、单独核算，严格履行审批程序[1]。降级结果可能不完整，建议稍后重试完整检索。`,
      sources: [{ n: 'D-2026-001', t: '市财政局专项资金管理办法' }],
    }
  }
  return {
    answer: `根据检索到的材料，「${question}」的要点如下：专项资金实行专款专用、单独核算，任何单位和个人不得挤占、挪用[1]；涉及资金使用须履行审批程序并留存凭证[2]。具体范围以《市财政局专项资金管理办法》为准。`,
    sources: [
      { n: 'D-2026-001', t: '市财政局专项资金管理办法' },
      { n: 'D-2026-004', t: '政府采购项目履约验收细则' },
    ],
  }
}

/** 生成初稿（本地样例，仅在流式接口不可用时兜底）。 */
export async function generateDraft(points: string, docType: string): Promise<string> {
  void points
  void docType
  await delay(300)
  return SAMPLE_DRAFT
}

/** 确认保存定稿：服务端记录 AI 初稿与人工修改差异。 */
export async function confirmDraft(
  threadId: string,
  editedContent: string,
): Promise<void> {
  const requestId =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `confirm-${Date.now()}`
  await request(`/v1/draft/${threadId}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ request_id: requestId, edited_content: editedContent }),
  })
}

interface BackendReviewIssue {
  rule_id: string | null
  level: string
  location: string
  message: string
}

/**
 * 格式校验：真实接口优先，后端不可用时回退 mock。
 * 后端的 hard_issues / suggestions 统一映射成页面的 ReviewIssue。
 */
export async function validateText(text: string): Promise<ReviewIssue[]> {
  try {
    const body = await request<{
      hard_issues: BackendReviewIssue[]
      suggestions: BackendReviewIssue[]
    }>('/v1/review/check', {
      method: 'POST',
      body: JSON.stringify({ content: text }),
    })

    const toIssue = (item: BackendReviewIssue, type: 'err' | 'warn'): ReviewIssue => ({
      type: item.level === 'error' ? 'err' : type,
      rule: item.rule_id ?? '规则',
      loc: item.location,
      msg: item.message,
    })

    return [
      ...body.hard_issues.map((item) => toIssue(item, 'err')),
      ...body.suggestions.map((item) => toIssue(item, 'warn')),
    ]
  } catch {
    await delay(120)
    return REVIEW_ISSUES.map((i) => ({ ...i }))
  }
}

/** 下线文档：删除索引并置 offline，操作留审计。 */
export async function offlineDocument(id: string): Promise<void> {
  await request(`/v1/kb/documents/${id}`, { method: 'DELETE' })
}

/** 重建索引：异步任务，接口立即返回任务号。 */
export async function reindexDocument(id: string): Promise<string | null> {
  const body = await request<{ task_id?: string }>(`/v1/kb/documents/${id}/reindex`, {
    method: 'POST',
  })
  return body.task_id ?? null
}

/** 上传文档：multipart 直传，后端只建任务，解析由 Worker 异步完成。 */
export async function uploadDocument(
  form: FormData,
): Promise<{ taskId: string; docId: string | null; dedup: boolean }> {
  const body = await request<{ task_id: string; doc_id: string | null; dedup: boolean }>(
    '/v1/kb/upload',
    { method: 'POST', body: form },
  )
  return { taskId: body.task_id, docId: body.doc_id, dedup: body.dedup }
}

interface BackendTask {
  task_id: string
  status: string
  parser_engine: string | null
  retry_count: number
  doc_id: string | null
  error: string | null
  created_at: string
  finished_at: string | null
  file_name?: string | null
}

export interface TaskState {
  taskId: string
  status: string
  parserEngine: string | null
  retryCount: number
  docId: string | null
  error: string | null
  createdAt: string
  finishedAt: string | null
}

/** 查询入库任务；上传后轮询，终态为 success / failed / dead。 */
export async function getTask(taskId: string): Promise<TaskState> {
  const body = await request<BackendTask>(`/v1/kb/tasks/${taskId}`)
  return {
    taskId: body.task_id,
    status: body.status,
    parserEngine: body.parser_engine,
    retryCount: body.retry_count,
    docId: body.doc_id,
    error: body.error,
    createdAt: body.created_at,
    finishedAt: body.finished_at,
  }
}

/** 导出文档：服务端加水印并写审计，前端触发浏览器下载。 */
export async function exportDocument(
  docId: string,
  fmt: string,
  filename?: string,
): Promise<void> {
  const response = await fetch(`${BASE_URL}/v1/export`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(auth.token ? { Authorization: `Bearer ${auth.token}` } : {}),
    },
    body: JSON.stringify({ doc_id: docId, format: fmt.toLowerCase() }),
  })
  if (!response.ok) {
    throw new Error(`导出失败（${response.status}）`)
  }

  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `${filename ?? docId}.pdf`
  link.click()
  URL.revokeObjectURL(url)
}

/** 读取运行时配置；后端不可用时返回 null，页面保留默认值。 */
export async function readConfig(): Promise<Record<string, unknown> | null> {
  try {
    return await request<Record<string, unknown>>('/v1/admin/config')
  } catch {
    return null
  }
}

/** 保存模型与检索参数：写入 app_config 并记录审计。 */
export async function saveConfig(payload: Record<string, unknown>): Promise<void> {
  await request('/v1/admin/config', {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

/** 重新投递失败任务；服务端校验状态与权限。 */
export async function retryTask(id: string): Promise<void> {
  await request(`/v1/kb/tasks/${id}/retry`, { method: 'POST' })
}

// ---------------------------------------------------------------- 真实接口
// 以下函数直接调用 Python 服务；失败抛 ApiError，由页面决定是否回退 mock。

interface BackendSearchHit {
  doc_id: string
  title: string
  chunk_id: string
  seq: number
  page_no: number | null
  snippet: string
  dept_id: string
  security_level: number
  score: number
}

interface BackendDocument {
  doc_id: string
  title: string
  dept_id: string
  security_level: number
  doc_type: string | null
  page_count: number | null
  chunk_count: number
  index_status: string
  version: number
  created_at: string
}

/** 权限感知检索。 */
export async function searchChunks(
  params: SearchParams,
): Promise<{ degraded: boolean; total: number; hits: SearchResultItem[] }> {
  const body = await request<{ degraded: boolean; total: number; hits: BackendSearchHit[] }>(
    '/v1/kb/search',
    {
      method: 'POST',
      body: JSON.stringify({
        query: params.keyword ?? '',
        dept_id: params.dept || undefined,
        security_level: params.level ?? undefined,
        doc_type: params.type || undefined,
        top_k: 20,
      }),
    },
  )
  return {
    degraded: body.degraded,
    total: body.total,
    hits: body.hits.map((hit) => ({
      docId: hit.doc_id,
      title: hit.title,
      snippet: hit.snippet,
      deptId: hit.dept_id,
      deptName: DEPT_NAME[hit.dept_id] ?? hit.dept_id,
      level: hit.security_level,
      score: hit.score,
      seq: hit.seq,
    })),
  }
}

/** 后端文档对象转统一详情结构。 */
function toDocDetail(doc: BackendDocument): DocDetail {
  return {
    docId: doc.doc_id,
    title: doc.title,
    deptId: doc.dept_id,
    deptName: DEPT_NAME[doc.dept_id] ?? doc.dept_id,
    level: doc.security_level,
    docType: doc.doc_type,
    pageCount: doc.page_count,
    chunkCount: doc.chunk_count,
    indexStatus: doc.index_status,
    version: doc.version,
    createdAt: doc.created_at.slice(0, 10),
    fragments: [],
  }
}

/** 文档列表：权限由服务端按 JWT 收窄。 */
export async function listDocuments(
  params: {
    page?: number
    size?: number
    status?: string
    keyword?: string
    dept?: string
    level?: number
  } = {},
): Promise<{ total: number; items: DocDetail[] }> {
  const query = new URLSearchParams()
  if (params.page) query.set('page', String(params.page))
  if (params.size) query.set('size', String(params.size))
  if (params.status) query.set('status', params.status)
  if (params.keyword) query.set('q', params.keyword)
  if (params.dept) query.set('dept_id', params.dept)
  if (params.level) query.set('security_level', String(params.level))
  const suffix = query.toString()

  const body = await request<{ total: number; items: BackendDocument[] }>(
    `/v1/kb/documents${suffix ? '?' + suffix : ''}`,
  )
  return { total: body.total, items: body.items.map(toDocDetail) }
}

/** 文档详情：元数据 + 前 3 个切片。 */
export async function fetchDocumentDetail(docId: string): Promise<DocDetail> {
  const doc = await request<BackendDocument>(`/v1/kb/documents/${docId}`)
  const chunks = await request<{ items: { content: string }[] }>(
    `/v1/kb/documents/${docId}/chunks?page=1&size=3`,
  )
  return {
    ...toDocDetail(doc),
    fragments: chunks.items.map((item) => item.content),
  }
}

/** mock 文档转统一详情结构，供后端不可用时回退。 */
export function toMockDocDetail(doc: Doc): DocDetail {
  return {
    docId: doc.id,
    title: doc.title,
    deptId: doc.dept,
    deptName: doc.deptName,
    level: doc.level,
    docType: doc.type,
    pageCount: doc.pages,
    chunkCount: doc.chunks,
    indexStatus: doc.status,
    version: doc.version,
    createdAt: doc.updated,
    fragments: [
      doc.excerpt,
      '相关工作要求应当严格按照文件规定执行，涉及资金使用的，须履行审批程序并留存凭证。',
      `本文件由${doc.deptName}负责解释，自印发之日起施行。`,
    ],
  }
}

/** mock 文档转检索结果，供空关键词或后端不可用时展示。 */
export function toMockSearchItem(doc: Doc, index: number): SearchResultItem {
  return {
    docId: doc.id,
    title: doc.title,
    snippet: doc.excerpt,
    deptId: doc.dept,
    deptName: doc.deptName,
    level: doc.level,
    score: Math.max(0.1, (96 - index * 7) / 100),
  }
}

export type { RoleKey }
