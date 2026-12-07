/**
 * 路由表与访问守卫。
 *
 * 两层控制：
 * 1. 侧边栏按角色隐藏菜单（界面层）；
 * 2. 这里按 meta.roles 拦截直接输入 URL 的访问（路由层）。
 * 后端接口仍会独立校验权限，前端路由只负责体验，不承担安全职责。
 *
 * 使用 hash 模式，静态托管无需配置 history fallback，内网部署更省事。
 */
import { createRouter, createWebHashHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import { auth } from '../stores/auth'
import { toast } from '../stores/ui'
import type { RoleKey } from '../types'

declare module 'vue-router' {
  interface RouteMeta {
    /** 无需登录即可访问（仅登录页）。 */
    public?: boolean
    /** 允许访问的角色；缺省表示登录即可。 */
    roles?: RoleKey[]
    /** 顶栏面包屑标题。 */
    title?: string
  }
}

const ALL_ROLES: RoleKey[] = ['clerk', 'reviewer', 'manager', 'admin']

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/LoginView.vue'),
    meta: { public: true },
  },
  {
    path: '/',
    component: () => import('../layouts/AppLayout.vue'),
    children: [
      { path: '', redirect: '/dashboard' },
      {
        path: 'dashboard',
        name: 'dashboard',
        component: () => import('../views/DashboardView.vue'),
        meta: { roles: ALL_ROLES, title: '工作台' },
      },
      {
        path: 'search',
        name: 'search',
        component: () => import('../views/SearchView.vue'),
        meta: { roles: ALL_ROLES, title: '知识检索' },
      },
      {
        path: 'qa',
        name: 'qa',
        component: () => import('../views/QaView.vue'),
        meta: { roles: ALL_ROLES, title: '知识问答' },
      },
      {
        path: 'draft',
        name: 'draft',
        component: () => import('../views/DraftView.vue'),
        meta: { roles: ALL_ROLES, title: '公文起草' },
      },
      {
        path: 'drafts',
        name: 'drafts',
        component: () => import('../views/DraftsView.vue'),
        meta: { roles: ALL_ROLES, title: '我的草稿' },
      },
      {
        path: 'doc/:id',
        name: 'doc',
        component: () => import('../views/DocDetailView.vue'),
        meta: { roles: ALL_ROLES, title: '文档详情' },
      },
      {
        path: 'review',
        name: 'review',
        component: () => import('../views/ReviewView.vue'),
        meta: { roles: ['reviewer', 'manager', 'admin'], title: '格式校验' },
      },
      {
        path: 'approve',
        name: 'approve',
        component: () => import('../views/ApproveView.vue'),
        meta: { roles: ['manager', 'admin'], title: '审批与导出' },
      },
      {
        path: 'kb',
        name: 'kb',
        component: () => import('../views/KnowledgeBaseView.vue'),
        meta: { roles: ['admin'], title: '知识库管理' },
      },
      {
        path: 'tasks',
        name: 'tasks',
        component: () => import('../views/TasksView.vue'),
        meta: { roles: ['admin'], title: '任务监控' },
      },
      {
        path: 'config',
        name: 'config',
        component: () => import('../views/ConfigView.vue'),
        meta: { roles: ['admin'], title: '模型配置' },
      },
      {
        path: 'audit',
        name: 'audit',
        component: () => import('../views/AuditView.vue'),
        meta: { roles: ['manager', 'admin'], title: '审计日志' },
      },
      {
        path: 'error',
        name: 'error',
        component: () => import('../views/ErrorView.vue'),
        meta: { roles: ALL_ROLES, title: '访问受限' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

router.beforeEach((to) => {
  // 登录页放行
  if (to.meta.public) {
    return true
  }
  // 未登录：统一回登录页
  if (!auth.user) {
    return { path: '/login' }
  }
  // 已登录但角色不匹配：提示并回工作台，避免出现空白页
  if (to.meta.roles && !to.meta.roles.includes(auth.user.key)) {
    toast('当前身份无权访问该页面', 'warn')
    return { path: '/dashboard' }
  }
  return true
})

router.afterEach(() => {
  // 切换页面回到顶部，避免长列表停留在上一页的滚动位置
  window.scrollTo({ top: 0, behavior: 'smooth' })
})

export default router
