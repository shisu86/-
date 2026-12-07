<template>
  <div id="toasts">
    <div v-for="item in toasts" :key="item.id" class="toast" :class="item.type">
      {{ item.msg }}
    </div>
  </div>
</template>

<script setup lang="ts">
/** 全局 toast 容器，固定右下角；数据来自 stores/ui 的队列。 */
import { toasts } from '../stores/ui'
</script>
