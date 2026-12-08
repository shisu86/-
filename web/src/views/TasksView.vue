<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>任务监控</h2>
        <p>入库任务进度、失败与死信处理。</p>
      </div>
    </div>

    <div class="grid g4" style="margin-bottom:18px">
      <div v-for="stat in stats" :key="stat.label" class="stat" :class="{ accent: stat.accent }">
        <div class="n">{{ stat.value }}</div>
        <div class="l">{{ stat.label }}</div>
      </div>
    </div>

    <div class="card card-pad">
      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr><th>任务号</th><th>文件</th><th>状态</th><th>重试</th><th>耗时</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="task in tasks" :key="task.id" :class="{ dead: task.status === 'dead' }">
              <td class="muted">{{ task.id }}</td>
              <td>{{ task.file }}</td>
              <td>
                <span class="badge" :class="taskBadge(task.status).cls">{{ taskBadge(task.status).text }}</span>
              </td>
              <td>{{ task.retry }}</td>
              <td class="muted">{{ task.elapsed }}</td>
              <td>
                <template v-if="task.status === 'dead' || task.status === 'failed'">
                  <button class="btn btn-sm btn-red" @click="retry(task)">重试</button>
                  <button class="btn btn-sm btn-ghost" @click="showDetail(task)">详情</button>
                </template>
                <button v-else class="btn btn-sm btn-ghost" @click="showDetail(task)">详情</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/** 任务监控：入库任务进度、失败重试与死信处理，仅管理员可见。 */
import { computed, onMounted, ref } from 'vue'
import { fetchTasks, retryTask } from '../api'
import { openModal, toast } from '../stores/ui'
import type { TaskItem } from '../types'
import { taskBadge } from '../utils/labels'

const tasks = ref<TaskItem[]>([])

const stats = computed(() => {
  const counts = tasks.value.reduce<Record<string, number>>((acc, task) => {
    acc[task.status] = (acc[task.status] ?? 0) + 1
    return acc
  }, {})
  return [
    {
      label: '进行中',
      value: (counts.parsing ?? 0) + (counts.embedding ?? 0) + (counts.indexing ?? 0),
      accent: false,
    },
    { label: '成功', value: counts.success ?? 0, accent: false },
    { label: '失败可重试', value: counts.failed ?? 0, accent: true },
    { label: '死信', value: counts.dead ?? 0, accent: true },
  ]
})

function retry(task: TaskItem) {
  openModal({
    title: '重新投递任务？',
    body: `任务 ${task.id} 将重新进入解析队列，重试计数将累加。`,
    ok: '重新投递',
    onOk: async () => {
      try {
        await retryTask(task.id)
        task.status = 'parsing'
        task.retry += 1
        task.elapsed = '0s'
        toast('已重新投递', 'ok')
      } catch (err) {
        toast(err instanceof Error ? err.message : '重试失败', 'err')
      }
    },
  })
}

function showDetail(task: TaskItem) {
  openModal({
    title: '任务详情',
    body: `<div class="tag">${task.id}</div><p style="margin:10px 0 0">文件：${task.file}<br>状态：${task.status}<br>重试次数：${task.retry}</p>`,
    ok: '关闭',
    cancel: '',
  })
}

onMounted(async () => {
  tasks.value = await fetchTasks()
})
</script>
