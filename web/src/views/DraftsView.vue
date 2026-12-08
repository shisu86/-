<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>我的草稿</h2>
        <p>待确认的草稿会保留，可随时继续确认；已保存的草稿记录初稿与修改差异。</p>
      </div>
    </div>

    <div class="card card-pad">
      <div class="tbl-wrap">
        <table class="tbl">
          <thead>
            <tr><th>标题</th><th>状态</th><th>更新时间</th><th>负责人</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="draft in drafts" :key="draft.id">
              <td>{{ draft.title }}</td>
              <td>
                <span class="badge" :class="draftBadge(draft.status).cls">{{ draftBadge(draft.status).text }}</span>
              </td>
              <td class="muted">{{ draft.updated }}</td>
              <td>{{ draft.owner }}</td>
              <td>
                <button class="btn btn-sm btn-ghost" @click="openDraft(draft.id)">
                  {{ draft.status === 'awaiting_confirm' ? '继续确认' : '查看' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/** 我的草稿；待确认的草稿可跳回起草页继续确认，已保存的只读查看。 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchMyDrafts } from '../api'
import type { Draft } from '../types'
import { draftBadge } from '../utils/labels'

const router = useRouter()
const drafts = ref<Draft[]>([])

function openDraft(id: string) {
  router.push({ path: '/draft', query: { id } })
}

onMounted(async () => {
  drafts.value = await fetchMyDrafts()
})
</script>
