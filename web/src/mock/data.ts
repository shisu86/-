import type {
  AuditItem,
  Doc,
  Draft,
  NavGroup,
  QaMessage,
  ReviewIssue,
  Role,
  RoleKey,
  TaskItem,
} from '../types'

export const ROLES: Record<RoleKey, Role> = {
  clerk: {
    key: 'clerk',
    name: '王小明',
    short: '王',
    title: '经办人',
    dept: 'dept_A',
    deptName: '综合科',
    maxLevel: 2,
    scope: ['dept_A'],
    desc: '检索本科室文件，使用辅助起草。',
  },
  reviewer: {
    key: 'reviewer',
    name: '李静',
    short: '李',
    title: '核稿人',
    dept: 'dept_A',
    deptName: '综合科',
    maxLevel: 3,
    scope: ['dept_A', 'dept_B', 'dept_C'],
    desc: '检索本科室及下级科室，格式校验与人工批注。',
  },
  manager: {
    key: 'manager',
    name: '张建国',
    short: '张',
    title: '科室负责人',
    dept: 'dept_A',
    deptName: '综合科',
    maxLevel: 3,
    scope: ['dept_A', 'dept_B', 'dept_C'],
    desc: '检索本部门全部文件，审批与导出。',
  },
  admin: {
    key: 'admin',
    name: '赵系统',
    short: '赵',
    title: '管理员',
    dept: 'sys',
    deptName: '信息中心',
    maxLevel: 4,
    scope: ['*'],
    desc: '管理知识库、配置模型、查看全局审计。',
  },
}

export const DOCS: Doc[] = [
  {
    id: 'D-2026-001',
    title: '市财政局专项资金管理办法',
    dept: 'dept_A',
    deptName: '综合科',
    level: 2,
    type: 'pdf',
    pages: 12,
    chunks: 38,
    version: 1,
    status: 'indexed',
    updated: '2026-12-05',
    excerpt:
      '为规范专项资金管理，提高资金使用效益，根据《预算法》等有关规定，专项资金实行专款专用、单独核算，任何单位和个人不得挤占、挪用。',
  },
  {
    id: 'D-2026-002',
    title: '关于进一步规范公务接待工作的通知',
    dept: 'dept_A',
    deptName: '综合科',
    level: 2,
    type: 'docx',
    pages: 5,
    chunks: 16,
    version: 2,
    status: 'indexed',
    updated: '2026-12-03',
    excerpt:
      '公务接待应当坚持有利公务、务实节俭、严格标准、简化礼仪、高效透明的原则，严格控制陪同人数和用餐标准。',
  },
  {
    id: 'D-2026-003',
    title: '2026年度部门预算编制说明',
    dept: 'dept_B',
    deptName: '预算科',
    level: 3,
    type: 'pdf',
    pages: 28,
    chunks: 92,
    version: 1,
    status: 'indexed',
    updated: '2026-11-28',
    excerpt: '预算编制坚持量入为出、收支平衡，按照零基预算要求，逐项审核各项支出的必要性和合理性。',
  },
  {
    id: 'D-2026-004',
    title: '政府采购项目履约验收细则',
    dept: 'dept_A',
    deptName: '综合科',
    level: 3,
    type: 'pdf',
    pages: 9,
    chunks: 30,
    version: 1,
    status: 'indexed',
    updated: '2026-11-20',
    excerpt: '采购人应当在项目完成后组织履约验收，验收小组应当由三人以上单数组成，并形成书面验收报告。',
  },
  {
    id: 'D-2026-005',
    title: '内部审计工作底稿模板',
    dept: 'dept_C',
    deptName: '审计科',
    level: 2,
    type: 'xlsx',
    pages: 3,
    chunks: 12,
    version: 1,
    status: 'indexed',
    updated: '2026-11-15',
    excerpt: '工作底稿应当记录审计程序、审计证据、审计结论，做到内容完整、记录清晰、结论明确。',
  },
  {
    id: 'D-2026-006',
    title: '涉密载体管理暂行规定',
    dept: 'dept_C',
    deptName: '审计科',
    level: 4,
    type: 'pdf',
    pages: 7,
    chunks: 22,
    version: 1,
    status: 'indexed',
    updated: '2026-11-10',
    excerpt: '涉密载体应当指定专人管理，建立登记台账，严格控制知悉范围，不得擅自复制、转发。',
  },
]

export const DRAFTS: Draft[] = [
  { id: 'DR-001', title: '关于开展专项资金检查的通知', status: 'awaiting_confirm', updated: '2026-12-07 09:42', owner: '王小明' },
  { id: 'DR-002', title: '2026年度工作总结', status: 'saved', updated: '2026-12-05 16:10', owner: '王小明' },
  { id: 'DR-003', title: '公务接待自查报告', status: 'drafting', updated: '2026-12-04 11:05', owner: '王小明' },
  { id: 'DR-004', title: '预算编制说明（草稿）', status: 'aborted', updated: '2026-12-02 15:30', owner: '王小明' },
]

export const TASKS: TaskItem[] = [
  { id: 'TSK-8821', file: '市财政局专项资金管理办法.pdf', status: 'indexing', retry: 0, elapsed: '38s' },
  { id: 'TSK-8820', file: '公务接待通知.docx', status: 'success', retry: 0, elapsed: '21s' },
  { id: 'TSK-8819', file: '内部审计底稿模板.xlsx', status: 'parsing', retry: 0, elapsed: '1m12s' },
  { id: 'TSK-8818', file: '涉密载体管理暂行规定.pdf', status: 'dead', retry: 6, elapsed: '—' },
  { id: 'TSK-8817', file: '预算编制说明.pdf', status: 'failed', retry: 2, elapsed: '—' },
]

export const AUDITS: AuditItem[] = [
  { time: '2026-12-07 09:42', user: '王小明', role: '经办人', action: 'draft', input: '草拟专项资金检查通知', docs: 'D-2026-001, D-2026-004', ms: 1830, degraded: false, result: 'ok' },
  { time: '2026-12-07 09:31', user: '王小明', role: '经办人', action: 'search', input: '专项资金 使用范围', docs: 'D-2026-001', ms: 640, degraded: true, result: 'ok' },
  { time: '2026-12-07 09:20', user: '李静', role: '核稿人', action: 'confirm', input: '核稿：公务接待自查报告', docs: '—', ms: 0, degraded: false, result: 'ok' },
  { time: '2026-12-06 17:02', user: '张建国', role: '负责人', action: 'export', input: '导出：部门预算编制说明', docs: 'D-2026-003', ms: 0, degraded: false, result: 'ok' },
  { time: '2026-12-06 16:48', user: '赵系统', role: '管理员', action: 'admin_config', input: '调整检索 TopK', docs: '—', ms: 0, degraded: false, result: 'ok' },
  { time: '2026-12-06 15:31', user: '系统', role: '—', action: 'index_dead', input: 'target=es chunk=…', docs: 'D-2026-006', ms: 0, degraded: false, result: 'error' },
  { time: '2026-12-06 14:12', user: '王小明', role: '经办人', action: 'upload', input: '上传：公务接待通知.docx', docs: 'D-2026-002', ms: 0, degraded: false, result: 'ok' },
]

export const NAV: NavGroup[] = [
  {
    group: '概览',
    items: [{ id: 'dashboard', label: '工作台', ico: '◈', roles: ['clerk', 'reviewer', 'manager', 'admin'] }],
  },
  {
    group: '业务',
    items: [
      { id: 'search', label: '知识检索', ico: '⌕', roles: ['clerk', 'reviewer', 'manager', 'admin'] },
      { id: 'qa', label: '知识问答', ico: '❖', roles: ['clerk', 'reviewer', 'manager', 'admin'] },
      { id: 'draft', label: '公文起草', ico: '✎', roles: ['clerk', 'reviewer', 'manager', 'admin'] },
      { id: 'drafts', label: '我的草稿', ico: '▤', roles: ['clerk', 'reviewer', 'manager', 'admin'] },
      { id: 'review', label: '格式校验', ico: '✓', roles: ['reviewer', 'manager', 'admin'] },
      { id: 'approve', label: '审批与导出', ico: '⇪', roles: ['manager', 'admin'] },
    ],
  },
  {
    group: '管理',
    items: [
      { id: 'kb', label: '知识库管理', ico: '▦', roles: ['admin'] },
      { id: 'tasks', label: '任务监控', ico: '◷', roles: ['admin'] },
      { id: 'config', label: '模型配置', ico: '⚙', roles: ['admin'] },
      { id: 'audit', label: '审计日志', ico: '☰', roles: ['manager', 'admin'] },
    ],
  },
]

export const QA_SEED: QaMessage[] = [
  { who: 'user', text: '专项资金的使用范围有哪些？' },
  {
    who: 'ai',
    text: '根据《市财政局专项资金管理办法》[1]，专项资金应当专款专用、单独核算，主要用于经批准的专项业务支出。任何单位和个人不得挤占、挪用，也不得用于与项目无关的支出。',
    sources: [{ n: 'D-2026-001', t: '市财政局专项资金管理办法' }],
  },
]

export const SAMPLE_DRAFT = `关于开展专项资金检查的通知

各有关科室：

为进一步规范专项资金管理，提高资金使用效益，根据《市财政局专项资金管理办法》有关规定，经研究，决定开展专项资金使用情况检查。现将有关事项通知如下：

一、检查目的
全面掌握专项资金使用情况，查找和纠正资金管理中的问题，确保专款专用、安全规范。

二、检查范围
本次检查覆盖近一年度立项的各类专项资金项目，重点检查资金拨付、使用和核算情况。

三、时间安排
自查阶段为即日起至本月底；集中检查阶段由综合科牵头组织，具体时间另行通知。

四、工作要求
各科室要高度重视，如实提供资料，对发现的问题立行立改。检查结果将作为后续资金安排的重要依据。

特此通知。`

export const REVIEW_SAMPLE = `关于开展专项资金检查的通知

各有关科室：

为进一步规范专项资金管理，经研究决定开展专项资金检查。

一、检查目的
全面掌握专项资金使用情况。

二、检查范围
覆盖近一年度立项的各类专项资金项目。

三、时间安排
自查阶段为即日起至本月底。

四、工作要求
各科室要高度重视，如实提供资料。

特此通知。`

export const REVIEW_ISSUES: ReviewIssue[] = [
  { type: 'err', rule: 'FMT-001', loc: '标题', msg: '标题缺少发文机关，应为「XX市财政局关于开展专项资金检查的通知」。' },
  { type: 'err', rule: 'FMT-004', loc: '正文', msg: '缺少成文日期与发文机关署名。' },
  { type: 'warn', rule: 'SEM-012', loc: '第一段', msg: '建议补充发文依据，如「根据《…》有关规定」。' },
  { type: 'warn', rule: 'SEM-020', loc: '一、检查目的', msg: '表述偏简，建议补充检查目标与预期成效。' },
  { type: 'warn', rule: 'SEM-031', loc: '四、工作要求', msg: '建议明确责任分工与整改时限。' },
]
