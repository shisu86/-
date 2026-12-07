<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>审计日志</h2>
        <p>{{ scopeText }}</p>
      </div>
    </div>

    <div class="card card-pad">
      <div class="row" style="margin-bottom:12px">
        <input v-model="userFilter" class="input" placeholder="用户" style="max-width:160px" />
        <select v-model="actionFilter" class="select" style="width:150px">
          <option value="">全部动作</option>
          <option value="search">search</option>
          <option value="draft">draft</option>
          <option value="confirm">confirm</option>
          <option value="upload">upload</option>
          <option value="export">export</option>
          <option value="admin_config">admin_config</option>
        </select>
        <button class="btn btn-ghost">筛选</button>
        <span class="spacer"></span>
        <span class="tag">共 {{ filtered.length }} 条</span>
      </div>

      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr>
              <th>时间</th><th>用户</th><th>角色</th><th>动作</th><th>输入摘要</th>
              <th>召回文档</th><th>耗时</th><th>降级</th><th>结果</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in filtered" :key="item.time + item.action">
              <td class="muted" style="white-space:nowrap">{{ item.time }}</td>
              <td>{{ item.user }}</td>
              <td>{{ item.role }}</td>
              <td><span class="tag">{{ item.action }}</span></td>
              <td>{{ item.input }}</td>
              <td class="muted">{{ item.docs }}</td>
              <td>{{ item.ms ? item.ms + 'ms' : '—' }}</td>
              <td>
                <span v-if="item.degraded" class="badge st-warn">是</span>
                <span v-else class="badge st-idle">否</span>
              </td>
              <td>
                <span v-if="item.result === 'ok'" class="badge st-ok">成功</span>
                <span v-else class="badge st-err">错误</span>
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
 * 审计日志。
 * 管理员看全链路记录；负责人只看本部门，且不能查看管理员的操作记录。
 * 审计只读，页面不提供任何修改或删除入口。
 */
import { computed, onMounted, ref } from 'vue'
import { fetchAudits } from '../api'
import { auth } from '../stores/auth'
import type { AuditItem } from '../types'

const audits = ref<AuditItem[]>([])
const userFilter = ref('')
const actionFilter = ref('')

const scopeText = computed(() =>
  auth.user?.key === 'manager'
    ? '本部门审计记录（负责人范围）'
    : '全链路审计记录（管理员全局）',
)

const filtered = computed(() => {
  const keyword = userFilter.value.trim()
  let list = audits.value.filter(
    (item) =>
      (!keyword || item.user.includes(keyword)) &&
      (!actionFilter.value || item.action === actionFilter.value),
  )
  // 原型简化：负责人不查看管理员记录
  if (auth.user?.key === 'manager') {
    list = list.filter((item) => item.role !== '管理员')
  }
  return list
})

onMounted(async () => {
  audits.value = await fetchAudits()
})
</script>
