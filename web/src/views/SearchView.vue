<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>知识检索</h2>
        <p>
          在权限范围内检索政策文件与历史公文，结果附带引用来源 ·
          <a href="javascript:void(0)" style="color:var(--info)" @click.prevent="showForbidden">查看越权拦截示意</a>
        </p>
      </div>
    </div>

    <div class="search-bar">
      <input
        v-model="keyword"
        class="input"
        placeholder="输入关键词，如：专项资金、公务接待、预算编制…"
        @keydown.enter="doSearch"
      />
      <div class="filters">
        <select v-model="dept" class="select">
          <option value="">全部科室</option>
          <option value="dept_A">综合科</option>
          <option value="dept_B">预算科</option>
          <option value="dept_C">审计科</option>
        </select>
        <select v-model="level" class="select">
          <option value="">全部密级</option>
          <option value="2">≤ 内部</option>
          <option value="3">≤ 秘密</option>
          <option value="4">≤ 机密</option>
        </select>
        <select v-model="type" class="select">
          <option value="">全部类型</option>
          <option value="pdf">PDF</option>
          <option value="docx">DOCX</option>
          <option value="xlsx">XLSX</option>
        </select>
      </div>
      <button class="btn btn-primary" :disabled="loading" @click="doSearch">
        {{ loading ? '检索中…' : '检索' }}
      </button>
    </div>

    <div v-if="ui.degraded" class="degraded-bar" style="border-radius:5px;margin-bottom:12px">
      <b>降级检索</b><span>当前为关键词检索（PostgreSQL），结果可能不完整。</span>
    </div>

    <div v-if="!results.length" class="card">
      <div class="empty">
        <span class="big">⌕</span>没有找到符合条件的文件。<br />
        可能是关键词不匹配，或内容不在你的可读范围内。
      </div>
    </div>

    <template v-else>
      <div style="margin-bottom:10px;font-size:12px;color:var(--muted)">
        共 {{ results.length }} 条结果，已按权限过滤
      </div>
      <div v-for="(doc, index) in results" :key="doc.id" class="result" @click="openDoc(doc.id)">
        <h4>
          {{ doc.title }}
          <span class="badge" :class="LEVEL_CLS[doc.level]">{{ LEVEL[doc.level] }}</span>
          <span class="tag">{{ doc.type.toUpperCase() }}</span>
        </h4>
        <div class="excerpt" v-html="highlight(doc.excerpt, keyword)"></div>
        <div class="meta">
          <span>{{ doc.deptName }}</span><span>·</span><span>{{ doc.pages }} 页</span><span>·</span>
          <span>{{ doc.chunks }} 个切片</span>
          <span style="flex:1"></span>
          <span class="score">
            相关度 {{ 96 - index * 7 }}%
            <span class="track"><span class="fill" :style="{ width: 96 - index * 7 + '%' }"></span></span>
          </span>
        </div>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * 知识检索。
 *
 * doSearch 拿到结果后再经过 visibleDocs 收窄。这一步在 mock 阶段模拟
 * 「服务端检索层已按权限过滤」；真实实现中权限条件必须下推到检索层，
 * 前端这份过滤只用于演示，不能当作安全兜底。
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { searchDocs } from '../api'
import { auth } from '../stores/auth'
import { ui } from '../stores/ui'
import type { Doc } from '../types'
import { visibleDocs } from '../utils/access'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

const router = useRouter()
const keyword = ref('')
const dept = ref('')
const level = ref('')
const type = ref('')
const results = ref<Doc[]>([])
const loading = ref(false)
const user = computed(() => auth.user!)

async function doSearch() {
  loading.value = true
  try {
    const params = {
      keyword: keyword.value,
      dept: dept.value || undefined,
      level: level.value ? Number(level.value) : undefined,
      type: type.value || undefined,
    }
    const list = await searchDocs(params)
    // mock 阶段用 visibleDocs 模拟「服务端检索层已按权限过滤」的结果
    results.value = visibleDocs(user.value, list)
  } finally {
    loading.value = false
  }
}

function openDoc(id: string) {
  router.push({ path: `/doc/${id}`, query: { from: 'search' } })
}

function showForbidden() {
  router.push({
    path: '/error',
    query: {
      code: '403',
      title: '无权访问',
      desc: '该文件不在你的可读范围内，或密级超过你的上限。系统已在检索层拦截，未返回任何越权内容。',
    },
  })
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => {
    const map: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
    return map[ch]
  })
}

function highlight(text: string, kw: string): string {
  const safe = escapeHtml(text)
  const word = kw.trim()
  if (!word) return safe
  const pattern = word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return safe.replace(new RegExp(pattern, 'g'), (m) => `<mark>${m}</mark>`)
}

onMounted(doSearch)
</script>
