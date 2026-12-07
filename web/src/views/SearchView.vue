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
      <div
        v-for="(item, index) in results"
        :key="item.docId + '-' + (item.seq ?? index)"
        class="result"
        @click="openDoc(item.docId)"
      >
        <h4>
          {{ item.title }}
          <span class="badge" :class="LEVEL_CLS[item.level]">{{ LEVEL[item.level] }}</span>
          <span v-if="item.seq" class="tag">片段 {{ item.seq }}</span>
        </h4>
        <div class="excerpt" v-html="highlight(item.snippet, keyword)"></div>
        <div class="meta">
          <span>{{ item.deptName }}</span>
          <span style="flex:1"></span>
          <span class="score">
            相关度 {{ scorePercent(item.score) }}%
            <span class="track"><span class="fill" :style="{ width: scorePercent(item.score) + '%' }"></span></span>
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
 * 有关键词时调用后端 /v1/kb/search，权限由服务端下推；
 * 空关键词或后端不可用时回退 mock，保证没有后端也能演示页面。
 * 真实接口返回的是片段级命中，因此列表按片段展示。
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchDocs, searchChunks, searchDocs, toMockSearchItem } from '../api'
import { ApiError } from '../api/http'
import { auth } from '../stores/auth'
import { ui } from '../stores/ui'
import type { SearchResultItem } from '../types'
import { visibleDocs } from '../utils/access'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

const router = useRouter()
const keyword = ref('')
const dept = ref('')
const level = ref('')
const type = ref('')
const results = ref<SearchResultItem[]>([])
const loading = ref(false)
const user = computed(() => auth.user!)

async function doSearch() {
  const word = keyword.value.trim()

  // 空关键词：展示可读范围内的全部文档，与原型行为一致
  if (!word) {
    const docs = visibleDocs(user.value, await fetchDocs())
    results.value = docs.map(toMockSearchItem)
    return
  }

  loading.value = true
  const params = {
    keyword: word,
    dept: dept.value || undefined,
    level: level.value ? Number(level.value) : undefined,
    type: type.value || undefined,
  }
  try {
    const response = await searchChunks(params)
    results.value = response.hits
  } catch (error) {
    // 越权参数：直接进 403 页，不回退
    if (error instanceof ApiError && error.status === 403) {
      router.push({
        path: '/error',
        query: { code: '403', title: '无权访问', desc: error.message },
      })
      return
    }
    // 无 Token 或后端不可用：回退 mock 演示
    const docs = visibleDocs(user.value, await searchDocs(params))
    results.value = docs.map(toMockSearchItem)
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

/** 后端 score 是 0-1 的相似度，mock 是 0-100，这里统一成百分比。 */
function scorePercent(score: number): number {
  return Math.round(score <= 1 ? score * 100 : score)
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
