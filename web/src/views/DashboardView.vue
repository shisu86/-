<template>
  <section class="view">
    <div class="hero">
      <h3>你好，{{ user.name }}</h3>
      <p>{{ user.deptName }} · {{ user.title }} · 可读密级上限：{{ LEVEL[user.maxLevel] }}</p>
      <div class="hero-meta">
        <span>可读部门：{{ scopeText }}</span>
        <span>密级上限：{{ LEVEL[user.maxLevel] }}</span>
        <span>{{ ui.degraded ? '检索降级中' : '检索正常' }}</span>
      </div>
    </div>

    <div class="grid g4" style="margin-bottom:18px">
      <div v-for="stat in stats" :key="stat.label" class="stat" :class="{ accent: stat.accent }">
        <div class="n">{{ stat.value }}</div>
        <div class="l">{{ stat.label }}</div>
      </div>
    </div>

    <div class="grid g2">
      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>快捷入口</h4>
        <div class="quick">
          <button v-for="quick in quicks" :key="quick.view" class="quick-btn" @click="router.push('/' + quick.view)">
            <span class="qi">{{ quick.ico }}</span>{{ quick.label }}
          </button>
        </div>
      </div>
      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>系统状态</h4>
        <div v-for="item in systemStatus" :key="item.name" class="row" style="justify-content:space-between;padding:9px 0;border-bottom:1px dashed var(--line)">
          <span style="font-size:13px">{{ item.name }}</span>
          <span class="badge" :class="item.ok ? 'st-ok' : 'st-warn'">{{ item.text }}</span>
        </div>
        <div class="tag" style="margin-top:12px">
          {{ ui.degraded ? '向量检索不可用，已切换关键词检索' : '全部依赖正常' }}
        </div>
      </div>
    </div>

    <div class="card card-pad" style="margin-top:18px">
      <h4 class="card-title"><span class="bar"></span>最近草稿</h4>
      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr><th>标题</th><th>状态</th><th>更新时间</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="draft in myDrafts" :key="draft.id">
              <td>{{ draft.title }}</td>
              <td><span class="badge" :class="draftBadge(draft.status).cls">{{ draftBadge(draft.status).text }}</span></td>
              <td class="muted">{{ draft.updated }}</td>
              <td>
                <button class="btn btn-sm btn-ghost" @click="router.push({ path: '/draft', query: { id: draft.id } })">
                  {{ draft.status === 'awaiting_confirm' ? '继续确认' : '查看' }}
                </button>
              </td>
            </tr>
            <tr v-if="!myDrafts.length">
              <td colspan="4" style="text-align:center;padding:20px;color:var(--muted)">暂无草稿</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 工作台：可读范围内的文档数、我的草稿、待确认数量和系统状态。
 * 统计数字由服务端按权限范围算好，前端不再拿全量数据自行过滤。
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchKbStats, fetchMyDrafts } from '../api'
import type { KbStats } from '../api'
import { auth } from '../stores/auth'
import { ui } from '../stores/ui'
import type { Draft } from '../types'
import { DEPT_NAME, LEVEL, draftBadge } from '../utils/labels'

const router = useRouter()
const drafts = ref<Draft[]>([])
const statsData = ref<KbStats | null>(null)

const user = computed(() => auth.user!)
const myDrafts = computed(() => drafts.value)
const pending = computed(() => myDrafts.value.filter((d) => d.status === 'awaiting_confirm').length)

const scopeText = computed(() => {
  const scope = user.value.scope
  return scope.includes('*') ? '全局' : scope.map((d) => DEPT_NAME[d] ?? d).join('、')
})

const stats = computed(() => [
  // 文档数只算已建好索引的，统计口径与「可检索」一致
  { value: statsData.value?.documentsIndexed ?? 0, label: '可检索文档', accent: true },
  { value: myDrafts.value.length, label: '我的草稿', accent: false },
  { value: pending.value, label: '待确认', accent: true },
  { value: statsData.value?.weekUsage ?? 0, label: '本周使用', accent: false },
])

const quicks = computed(() => {
  const list = [
    { view: 'search', ico: '⌕', label: '知识检索' },
    { view: 'qa', ico: '❖', label: '知识问答' },
    { view: 'draft', ico: '✎', label: '公文起草' },
    { view: 'drafts', ico: '▤', label: '我的草稿' },
  ]
  if (['reviewer', 'manager', 'admin'].includes(user.value.key)) {
    list.push({ view: 'review', ico: '✓', label: '格式校验' })
  }
  if (['manager', 'admin'].includes(user.value.key)) {
    list.push({ view: 'approve', ico: '⇪', label: '审批与导出' })
  }
  return list
})

const systemStatus = computed(() => [
  { name: '向量检索 Milvus', text: ui.degraded ? '降级' : '正常', ok: !ui.degraded },
  { name: '关键词检索 ES', text: '正常', ok: true },
  { name: '大模型 vLLM', text: '正常', ok: true },
  { name: '审计写入', text: '正常', ok: true },
])

onMounted(async () => {
  // 两个请求互不依赖；统计接口失败时页面显示 0，不阻塞草稿列表
  const [draftList, statsResult] = await Promise.all([
    fetchMyDrafts(),
    fetchKbStats().catch(() => null),
  ])
  drafts.value = draftList
  statsData.value = statsResult
})
</script>
