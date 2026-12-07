<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>知识库管理</h2>
        <p>查看文档、下线、重建索引；所有操作留痕。</p>
      </div>
      <button class="btn btn-primary" @click="upload">上传文档</button>
    </div>

    <div class="card card-pad">
      <div class="row" style="margin-bottom:12px">
        <input v-model="keyword" class="input" placeholder="搜索标题…" style="max-width:280px" />
        <select v-model="status" class="select" style="width:140px">
          <option value="">全部状态</option>
          <option value="indexed">已索引</option>
          <option value="indexing">索引中</option>
          <option value="offline">已下线</option>
        </select>
      </div>

      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr><th>标题</th><th>科室</th><th>密级</th><th>索引状态</th><th>版本</th><th>更新时间</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="doc in filteredDocs" :key="doc.id">
              <td>{{ doc.title }}</td>
              <td>{{ doc.deptName }}</td>
              <td><span class="badge" :class="LEVEL_CLS[doc.level]">{{ LEVEL[doc.level] }}</span></td>
              <td>
                <span v-if="isOffline(doc.id)" class="badge st-idle">已下线</span>
                <span v-else class="badge st-ok">已索引</span>
              </td>
              <td>v{{ doc.version }}</td>
              <td class="muted">{{ doc.updated }}</td>
              <td>
                <span v-if="isOffline(doc.id)" class="tag">不可检索</span>
                <template v-else>
                  <button class="btn btn-sm btn-ghost" @click="offline(doc)">下线</button>
                  <button class="btn btn-sm btn-ghost" @click="reindex(doc)">重建索引</button>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 知识库管理（管理员）。
 *
 * offlineIds 是页面级演示状态：真实下线由服务端修改文档状态并从索引移除，
 * 之后检索层不再返回该文档；恢复需要重新上传为新版本。
 */
import { computed, onMounted, reactive, ref } from 'vue'
import { fetchDocs, offlineDocument, reindexDocument, uploadDocument } from '../api'
import { openModal, toast } from '../stores/ui'
import type { Doc } from '../types'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

const docs = ref<Doc[]>([])
const keyword = ref('')
const status = ref('')
const offlineIds = reactive(new Set<string>())

const filteredDocs = computed(() => {
  return docs.value.filter((doc) => {
    if (keyword.value && !doc.title.includes(keyword.value.trim())) return false
    if (!status.value) return true
    if (status.value === 'offline') return offlineIds.has(doc.id)
    return !offlineIds.has(doc.id) && doc.status === status.value
  })
})

function isOffline(id: string) {
  return offlineIds.has(id)
}

function offline(doc: Doc) {
  openModal({
    title: '确认下线？',
    body: `下线「${doc.title}」后将不再被检索到，操作会记录审计。`,
    ok: '确认下线',
    danger: true,
    onOk: async () => {
      await offlineDocument(doc.id)
      offlineIds.add(doc.id)
      toast('已下线', 'warn')
    },
  })
}

async function reindex(doc: Doc) {
  await reindexDocument(doc.id)
  toast('已投递重建索引任务，处理中…')
}

function upload() {
  openModal({
    title: '上传文档',
    body:
      '选择文件后异步解析入库，不阻塞当前操作。<div class="tag" style="margin-top:10px">支持 docx / pdf / xlsx，扫描件自动 OCR</div>',
    ok: '开始上传',
    cancel: '关闭',
    onOk: async () => {
      toast('上传中，已进入解析队列…')
      const { taskId } = await uploadDocument('新文档', 0)
      setTimeout(() => toast(`上传完成，任务 ${taskId} 已创建`, 'ok'), 800)
    },
  })
}

onMounted(async () => {
  docs.value = await fetchDocs()
})
</script>
