<template>
  <section v-if="doc" class="view">
    <div class="page-head">
      <div>
        <h2>{{ doc.title }}</h2>
        <p>{{ doc.docId }} · {{ doc.deptName }} · 更新于 {{ doc.createdAt }}</p>
      </div>
      <button class="btn btn-ghost" @click="goBack">返回检索</button>
    </div>

    <div class="card card-pad">
      <div>
        <span class="badge" :class="LEVEL_CLS[doc.level]">{{ LEVEL[doc.level] }}</span>
        <span v-if="doc.docType" class="tag">{{ doc.docType.toUpperCase() }}</span>
        <span class="badge st-ok" style="margin-left:6px">{{ statusText }}</span>
      </div>

      <div class="meta-grid">
        <div v-for="item in meta" :key="item.k">
          <div class="k">{{ item.k }}</div>
          <div class="v">{{ item.v }}</div>
        </div>
      </div>

      <h4 class="card-title"><span class="bar"></span>引用片段</h4>
      <div v-for="(frag, index) in doc.fragments" :key="index" class="frag">
        <div class="fh"><span>片段 {{ index + 1 }}</span><span>·</span><span>第 {{ index + 1 }} 段</span></div>
        <p>{{ frag }}</p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 文档详情。
 *
 * 优先走后端接口：权限由服务端校验，403 直接转异常页。
 * 没有 Token 或后端不可用时回退 mock，便于单独演示前端。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchDoc, fetchDocumentDetail, toMockDocDetail } from '../api'
import { ApiError } from '../api/http'
import { auth } from '../stores/auth'
import type { DocDetail } from '../types'
import { canSeeDoc } from '../utils/access'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

const route = useRoute()
const router = useRouter()
const doc = ref<DocDetail | null>(null)

const statusText = computed(() => {
  const status = doc.value?.indexStatus
  if (status === 'indexed') return '已索引'
  if (status === 'offline') return '已下线'
  return status ?? ''
})

const meta = computed(() => {
  if (!doc.value) return []
  const d = doc.value
  return [
    { k: '科室', v: d.deptName },
    { k: '密级', v: LEVEL[d.level] },
    { k: '页数 / 表数', v: d.pageCount == null ? '—' : String(d.pageCount) },
    { k: '切片数', v: String(d.chunkCount) },
    { k: '版本', v: `v${d.version}` },
    { k: '索引状态', v: statusText.value },
    { k: '文档编号', v: d.docId },
    { k: '更新时间', v: d.createdAt },
  ]
})

function goBack() {
  router.push(route.query.from === 'qa' ? '/qa' : '/search')
}

function forbidden(desc: string) {
  router.replace({ path: '/error', query: { code: '403', title: '无权访问', desc } })
}

onMounted(async () => {
  const id = String(route.params.id)
  try {
    doc.value = await fetchDocumentDetail(id)
    return
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) {
      forbidden(error.message)
      return
    }
    // 无 Token 或后端不可用：继续走 mock 回退
  }

  const found = await fetchDoc(id)
  if (!found || !auth.user || !canSeeDoc(auth.user, found)) {
    forbidden('该文件不在你的可读范围内，或密级超过你的上限。')
    return
  }
  doc.value = toMockDocDetail(found)
})
</script>
