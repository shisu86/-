<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>知识库管理</h2>
        <p>查看文档、下线、重建索引；所有操作留痕。</p>
      </div>
      <button class="btn btn-primary" @click="showUpload = true">上传文档</button>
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
                <span v-else class="badge" :class="statusClass(doc.status)">{{ statusText(doc.status) }}</span>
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
            <tr v-if="!filteredDocs.length">
              <td colspan="7" class="muted" style="text-align:center;padding:24px">
                {{ loading ? '加载中…' : '没有符合条件的文档' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <UploadDialog v-if="showUpload" @close="showUpload = false" @uploaded="onUploaded" />
  </section>
</template>

<script setup lang="ts">
/**
 * 知识库管理（管理员）。
 *
 * 文档列表优先走后端；没有 Token 或后端不可用时回退 mock。
 * offlineIds 是页面级演示状态：真实下线接口属于后续阶段，目前只影响本地展示。
 */
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { fetchDocs, getTask, listDocuments, offlineDocument, reindexDocument } from '../api'
import UploadDialog from '../components/UploadDialog.vue'
import { openModal, toast } from '../stores/ui'
import { LEVEL, LEVEL_CLS } from '../utils/labels'

interface KbRow {
  id: string
  title: string
  dept: string
  deptName: string
  level: number
  version: number
  updated: string
  status: string
}

const docs = ref<KbRow[]>([])
const keyword = ref('')
const status = ref('')
const loading = ref(false)
const showUpload = ref(false)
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

function statusText(value: string): string {
  if (value === 'indexed') return '已索引'
  if (value === 'indexing') return '索引中'
  if (value === 'embedding') return '向量化中'
  if (value === 'failed') return '失败'
  if (value === 'offline') return '已下线'
  return value
}

function statusClass(value: string): string {
  if (value === 'indexed') return 'st-ok'
  if (value === 'failed') return 'st-err'
  if (value === 'offline') return 'st-idle'
  return 'st-run'
}

async function loadDocs() {
  loading.value = true
  try {
    const page = await listDocuments({ size: 100 })
    docs.value = page.items.map((item) => ({
      id: item.docId,
      title: item.title,
      dept: item.deptId,
      deptName: item.deptName,
      level: item.level,
      version: item.version,
      updated: item.createdAt,
      status: item.indexStatus,
    }))
  } catch {
    // 无 Token / 后端不可用：回退 mock
    const list = await fetchDocs()
    docs.value = list.map((doc) => ({
      id: doc.id,
      title: doc.title,
      dept: doc.dept,
      deptName: doc.deptName,
      level: doc.level,
      version: doc.version,
      updated: doc.updated,
      status: doc.status,
    }))
  } finally {
    loading.value = false
  }
}

function offline(doc: KbRow) {
  openModal({
    title: '确认下线？',
    body: `下线「${doc.title}」后将不再被检索到，操作会记录审计。`,
    ok: '确认下线',
    danger: true,
    onOk: async () => {
      try {
        await offlineDocument(doc.id)
        offlineIds.add(doc.id)
        toast('已下线', 'warn')
      } catch (err) {
        toast(err instanceof Error ? err.message : '下线失败', 'err')
      }
    },
  })
}

async function reindex(doc: KbRow) {
  try {
    await reindexDocument(doc.id)
    toast('已投递重建索引任务，处理中…')
    loadDocs()
  } catch (err) {
    toast(err instanceof Error ? err.message : '重建失败', 'err')
  }
}

// ---------------------------------------------------------------- 入库任务轮询

const POLL_INTERVAL = 2000
const POLL_MAX_ATTEMPTS = 150 // 约 5 分钟
const timers = new Set<number>()

/** 上传接口只返回 task_id，解析在 Worker 完成，这里轮询到终态再刷新列表。 */
function onUploaded(taskId: string) {
  if (!taskId) {
    loadDocs()
    return
  }
  pollTask(taskId, 0)
}

function pollTask(taskId: string, attempt: number) {
  const timer = window.setTimeout(async () => {
    timers.delete(timer)
    try {
      const task = await getTask(taskId)
      if (task.status === 'success') {
        toast('文档解析完成，已入库', 'ok')
        await loadDocs()
        return
      }
      if (task.status === 'failed' || task.status === 'dead') {
        toast(`解析失败：${task.error ?? '未知错误'}`, 'err')
        await loadDocs()
        return
      }
      if (attempt >= POLL_MAX_ATTEMPTS) {
        toast('解析耗时较长，请稍后在任务页查看', 'warn')
        await loadDocs()
        return
      }
      pollTask(taskId, attempt + 1)
    } catch {
      // 网络抖动或服务重启：继续轮询，直到上限
      if (attempt < POLL_MAX_ATTEMPTS) pollTask(taskId, attempt + 1)
    }
  }, POLL_INTERVAL)
  timers.add(timer)
}

onMounted(loadDocs)
onUnmounted(() => timers.forEach((timer) => clearTimeout(timer)))
</script>
