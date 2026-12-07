<template>
  <header class="topbar">
    <div class="crumb">
      <span>政务公文智能体</span>
      <span>／</span>
      <b>{{ title }}</b>
    </div>
    <div class="top-actions">
      <button class="pill" :class="{ degraded: ui.degraded }" title="切换模拟依赖故障" @click="toggleDegraded">
        <span class="dot-status"></span>
        <span>{{ ui.degraded ? '降级模式' : '服务正常' }}</span>
      </button>
      <span class="role-tag">{{ auth.user?.title }}</span>
    </div>
  </header>
</template>

<script setup lang="ts">
/**
 * 顶栏：面包屑、降级开关、当前身份。
 * 降级按钮用于演示依赖故障，切换后检索与问答会走关键词降级路径。
 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { auth } from '../stores/auth'
import { toast, ui } from '../stores/ui'

const route = useRoute()
const title = computed(() => route.meta.title ?? '')

function toggleDegraded() {
  ui.toggleDegraded()
  toast(
    ui.degraded ? '已模拟依赖故障：切换为关键词检索' : '依赖已恢复：混合检索正常',
    ui.degraded ? 'warn' : 'ok',
  )
}
</script>
