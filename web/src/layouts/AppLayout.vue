<template>
  <div class="app">
    <AppSidebar />
    <main class="main">
      <AppTopbar />
      <div v-if="ui.degraded" class="degraded-bar">
        <b>降级模式</b>
        <span>向量检索暂不可用，已切换为关键词检索（PostgreSQL），结果可能不完整。</span>
      </div>
      <div class="content">
        <router-view v-slot="{ Component }">
          <component :is="Component" :key="$route.fullPath" />
        </router-view>
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
/**
 * 登录后的应用框架：左侧固定导航 + 顶栏 + 内容区。
 * 降级提示条放在顶栏下方，任何页面都能看到当前是否处于关键词降级。
 * 用 fullPath 作 key，切换路由时强制重建页面组件，避免残留上一次的筛选状态。
 */
import AppSidebar from '../components/AppSidebar.vue'
import AppTopbar from '../components/AppTopbar.vue'
import { ui } from '../stores/ui'
</script>
