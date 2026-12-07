/**
 * 数据访问层（唯一的数据出入口）。
 *
 * 当前阶段所有函数都由本地 mock 实现，页面只依赖这里的函数签名。
 * 后端接口就绪后，逐个把函数体换成 HTTP 调用即可，组件不需要改动。
 * 约定：函数一律返回 Promise，调用方按异步处理；返回对象做浅拷贝，
 * 避免页面修改 mock 常量污染后续请求。
 */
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
  Draft,
  ReviewIssue,
  Role,
  RoleKey,
  SearchParams,
  Source,
  TaskItem,
} from '../types'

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

/** 我的草稿列表。 */
export async function fetchDrafts(): Promise<Draft[]> {
  await delay(80)
  return DRAFTS.map((d) => ({ ...d }))
}

/** 入库任务列表：任务监控页使用。 */
export async function fetchTasks(): Promise<TaskItem[]> {
  await delay(80)
  return TASKS.map((t) => ({ ...t }))
}

/** 审计记录：审计页使用；权限范围由服务端按角色收窄。 */
export async function fetchAudits(): Promise<AuditItem[]> {
  await delay(80)
  return AUDITS.map((a) => ({ ...a }))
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

/** 生成初稿。真实实现会先召回素材再调用大模型，这里直接返回固定样例。 */
export async function generateDraft(points: string, docType: string): Promise<string> {
  void points
  void docType
  await delay(300)
  return SAMPLE_DRAFT
}

/** 格式校验：硬性规则 + 语义建议，只返回问题清单，不改动原文。 */
export async function validateText(text: string): Promise<ReviewIssue[]> {
  void text
  await delay(220)
  return REVIEW_ISSUES.map((i) => ({ ...i }))
}

/** 下线文档：下线后不再进入检索结果，操作需留审计。 */
export async function offlineDocument(id: string): Promise<void> {
  void id
  await delay(120)
}

/** 重建索引：投递异步任务，接口立即返回。 */
export async function reindexDocument(id: string): Promise<void> {
  void id
  await delay(120)
}

/** 上传文档：返回任务号，页面据此提示「已进入解析队列」。 */
export async function uploadDocument(fileName: string, size: number): Promise<{ taskId: string }> {
  void fileName
  void size
  await delay(120)
  return { taskId: 'TSK-8822' }
}

/** 导出文档：水印与审计由服务端完成，这里只返回成功标记。 */
export async function exportDocument(docId: string, fmt: string): Promise<{ watermark: string }> {
  void docId
  void fmt
  await delay(120)
  return { watermark: 'ok' }
}

/** 保存模型与检索参数：写入 app_config 并记录审计。 */
export async function saveConfig(payload: Record<string, unknown>): Promise<void> {
  void payload
  await delay(120)
}

/** 重新投递失败任务：重试计数由服务端累加。 */
export async function retryTask(id: string): Promise<void> {
  void id
  await delay(120)
}

export type { RoleKey }
