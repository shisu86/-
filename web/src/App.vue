<template>
  <router-view />
  <UiToastHost />
  <UiModalHost />
</template>

<script setup lang="ts">
/**
 * 根组件：只放路由出口与两个全局容器（toast、确认弹窗）。
 * 页面布局在 AppLayout，登录页直接由路由渲染，不套布局。
 */
import UiModalHost from './components/UiModalHost.vue'
import UiToastHost from './components/UiToastHost.vue'
</script>
