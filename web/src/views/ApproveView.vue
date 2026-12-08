<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>审批与导出</h2>
        <p>审批流转由业务系统处理；此处提供入口与导出（加水印、留痕）。</p>
      </div>
    </div>

    <div class="card card-pad" style="margin-bottom:18px">
      <h4 class="card-title"><span class="bar"></span>待审批（跳转业务系统）</h4>
      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr><th>标题</th><th>科室</th><th>密级</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="doc in approveDocs" :key="doc.id">
              <td>{{ doc.title }}</td>
              <td>{{ doc.deptName }}</td>
              <td><span class="badge" :class="LEVEL_CLS[doc.level]">{{ LEVEL[doc.level] }}</span></td>
              <td><span class="badge st-warn">待审批</span></td>
              <td>
                <button class="btn btn-sm btn-ghost" @click="toast('已跳转业务系统（原型模拟）')">去审批</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="tag" style="margin-top:12px">审批状态由 Java 业务系统维护，AI 服务不改变审批状态。</div>
    </div>

    <div class="card card-pad">
      <h4 class="card-title"><span class="bar"></span>导出</h4>
      <div class="row" style="margin-bottom:14px">
        <select v-model="selectedDocId" class="select" style="max-width:420px">
          <option v-for="doc in visibleList" :key="doc.id" :value="doc.id">{{ doc.title }}</option>
        </select>
        <select v-model="format" class="select" style="width:120px">
          <option>PDF</option>
        </select>
        <button class="btn btn-red" @click="exportDoc">导出</button>
      </div>
      <div class="tag">导出不需要审批前置，但会加水印（用户名 + 导出时间）并记录审计。</div>

      <h4 class="card-title" style="margin-top:22px"><span class="bar"></span>导出记录</h4>
      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr><th>时间</th><th>文件</th><th>格式</th><th>操作人</th><th>水印</th></tr>
          </thead>
          <tbody>
            <tr v-for="(item, index) in exports" :key="index">
              <td class="muted">{{ item.time }}</td>
              <td>{{ item.title }}</td>
              <td>{{ item.fmt }}</td>
              <td>{{ user.name }}</td>
              <td><span class="badge st-ok">已添加</span></td>
            </tr>
            <tr v-if="!exports.length">
              <td colspan="5" class="muted" style="text-align:center;padding:20px">暂无导出记录</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 审批与导出。
 *
 * 审批动作只是跳转业务系统的入口，AI 服务不改变审批状态；
 * 导出由服务端加水印（用户名 + 时间）并记录审计，前端只展示结果。
 */
import { computed, onMounted, ref } from 'vue'
import { exportDocument, fetchDocs, listDocuments } from '../api'
import { auth } from '../stores/auth'
import { openModal, toast } from '../stores/ui'
import type { Doc } from '../types'
import { visibleDocs } from '../utils/access'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

interface ExportRecord {
  time: string
  title: string
  fmt: string
}

const docs = ref<Doc[]>([])
const selectedDocId = ref('')
const format = ref('PDF')
const exports = ref<ExportRecord[]>([])
const user = computed(() => auth.user!)
const visibleList = computed(() => visibleDocs(user.value, docs.value))
const approveDocs = computed(() => visibleList.value.slice(0, 4))

function exportDoc() {
  const doc = docs.value.find((d) => d.id === selectedDocId.value)
  if (!doc) {
    toast('请选择文档', 'warn')
    return
  }
  openModal({
    title: '确认导出',
    body: `将导出「${doc.title}」（${format.value}）。<br><br>导出文件会添加水印：<b>${user.value.name} · ${new Date().toLocaleString('zh-CN')}</b>，并记录审计。`,
    ok: '确认导出',
    onOk: async () => {
      try {
        await exportDocument(doc.id, format.value, doc.title)
        exports.value.unshift({
          time: new Date().toLocaleString('zh-CN'),
          title: doc.title,
          fmt: format.value,
        })
        toast('导出成功，已加水印并记录审计', 'ok')
      } catch (err) {
        toast(err instanceof Error ? err.message : '导出失败', 'err')
      }
    },
  })
}

onMounted(async () => {
  try {
    // 真实文档列表已按 JWT 权限收窄，前端只负责展示
    const page = await listDocuments({ size: 100 })
    docs.value = page.items.map((item) => ({
      id: item.docId,
      title: item.title,
      dept: item.deptId,
      deptName: item.deptName,
      level: item.level,
      type: (['pdf', 'docx', 'xlsx'].includes(item.docType ?? '')
        ? item.docType
        : 'docx') as Doc['type'],
      pages: item.pageCount ?? 0,
      chunks: item.chunkCount,
      version: item.version,
      status: item.indexStatus === 'indexed'
        ? 'indexed'
        : item.indexStatus === 'offline'
          ? 'offline'
          : 'indexing',
      updated: item.createdAt,
      excerpt: '',
    }))
  } catch {
    docs.value = await fetchDocs()
  }
  selectedDocId.value = visibleList.value[0]?.id ?? ''
})
</script>
