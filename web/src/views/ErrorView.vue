<template>
  <section class="view">
    <div class="err-wrap">
      <div class="err-code">{{ code }}</div>
      <h3>{{ title }}</h3>
      <p>{{ desc }}</p>
      <div class="row" style="justify-content:center">
        <button class="btn btn-primary" @click="router.push('/dashboard')">返回工作台</button>
        <button class="btn btn-ghost" @click="router.push('/search')">重新检索</button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/** 通用异常页；文案由路由 query 传入，缺省按 403 越权处理。 */
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()

const code = computed(() => String(route.query.code ?? '403'))
const title = computed(() => String(route.query.title ?? '无权访问'))
const desc = computed(() =>
  String(
    route.query.desc ??
      '该文件不在你的可读范围内，或密级超过你的上限。系统已在检索层拦截，未返回任何越权内容。',
  ),
)
</script>
