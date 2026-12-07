<template>
  <section v-if="doc" class="view">
    <div class="page-head">
      <div>
        <h2>{{ doc.title }}</h2>
        <p>{{ doc.id }} · {{ doc.deptName }} · 更新于 {{ doc.updated }}</p>
      </div>
      <button class="btn btn-ghost" @click="goBack">返回检索</button>
    </div>

    <div class="card card-pad">
      <div>
        <span class="badge" :class="LEVEL_CLS[doc.level]">{{ LEVEL[doc.level] }}</span>
        <span class="tag">{{ doc.type.toUpperCase() }}</span>
        <span class="badge st-ok" style="margin-left:6px">已索引</span>
      </div>

      <div class="meta-grid">
        <div v-for="item in meta" :key="item.k">
          <div class="k">{{ item.k }}</div>
          <div class="v">{{ item.v }}</div>
        </div>
      </div>

      <h4 class="card-title"><span class="bar"></span>引用片段</h4>
      <div v-for="(frag, index) in fragments" :key="index" class="frag">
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
 * 进入时先做可读性校验：文档不存在或超出密级/科室范围，一律转 403 页，
 * 不渲染任何正文，避免越权内容出现在 DOM 里。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchDoc } from '../api'
import { auth } from '../stores/auth'
import type { Doc } from '../types'
import { canSeeDoc } from '../utils/access'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

const route = useRoute()
const router = useRouter()
const doc = ref<Doc | null>(null)

const meta = computed(() => {
  if (!doc.value) return []
  const d = doc.value
  return [
    { k: '科室', v: d.deptName },
    { k: '密级', v: LEVEL[d.level] },
    { k: '页数 / 表数', v: String(d.pages) },
    { k: '切片数', v: String(d.chunks) },
    { k: '版本', v: `v${d.version}` },
    { k: '索引状态', v: '已索引' },
    { k: '文档编号', v: d.id },
    { k: '更新时间', v: d.updated },
  ]
})

const fragments = computed(() => {
  if (!doc.value) return []
  return [
    doc.value.excerpt,
    '相关工作要求应当严格按照文件规定执行，涉及资金使用的，须履行审批程序并留存凭证。',
    `本文件由${doc.value.deptName}负责解释，自印发之日起施行。`,
  ]
})

function goBack() {
  router.push(route.query.from === 'qa' ? '/qa' : '/search')
}

onMounted(async () => {
  const found = await fetchDoc(String(route.params.id))
  if (!found || !auth.user || !canSeeDoc(auth.user, found)) {
    // 越权或不存在：直接转 403，不渲染任何内容
    router.replace({
      path: '/error',
      query: {
        code: '403',
        title: '无权访问',
        desc: '该文件不在你的可读范围内，或密级超过你的上限。',
      },
    })
    return
  }
  doc.value = found
})
</script>
