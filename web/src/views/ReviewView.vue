<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>格式校验</h2>
        <p>硬性规则校验 + 语义建议；仅给出修改建议，不自动改动原文。</p>
      </div>
    </div>

    <div class="review-layout">
      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>待校验文稿</h4>
        <textarea v-model="text" class="textarea" rows="16"></textarea>
        <div class="row" style="margin-top:12px">
          <button class="btn btn-primary" :disabled="running" @click="run">
            {{ running ? '校验中…' : '开始校验' }}
          </button>
          <button class="btn btn-ghost" @click="fillSample">填入示例</button>
        </div>
      </div>

      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>校验结果</h4>
        <div v-if="!issues.length" class="empty"><span class="big">✓</span>提交文稿后显示校验结果</div>
        <template v-else>
          <div class="row" style="margin-bottom:12px">
            <span class="badge st-err">硬性问题 {{ errorCount }}</span>
            <span class="badge st-warn">修改建议 {{ warnCount }}</span>
          </div>
          <div v-for="(issue, index) in issues" :key="index" class="issue" :class="issue.type">
            <div class="ih">
              <span class="badge" :class="issue.type === 'err' ? 'st-err' : 'st-warn'">
                {{ issue.type === 'err' ? '问题' : '建议' }}
              </span>
              <span class="loc">{{ issue.rule }} · {{ issue.loc }}</span>
            </div>
            <div class="msg">{{ issue.msg }}</div>
          </div>
          <div class="tag" style="margin-top:10px">以上仅为建议，未自动修改原文。</div>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 格式校验：硬性规则 + 语义建议。
 * 只输出问题清单，不自动修改原文；最终改不改由人工决定。
 */
import { computed, ref } from 'vue'
import { validateText } from '../api'
import { REVIEW_SAMPLE } from '../mock/data'
import { toast } from '../stores/ui'
import type { ReviewIssue } from '../types'

const text = ref('')
const issues = ref<ReviewIssue[]>([])
const running = ref(false)

const errorCount = computed(() => issues.value.filter((i) => i.type === 'err').length)
const warnCount = computed(() => issues.value.filter((i) => i.type === 'warn').length)

function fillSample() {
  text.value = REVIEW_SAMPLE
}

async function run() {
  if (!text.value.trim()) {
    toast('请先输入或粘贴文稿', 'warn')
    return
  }
  running.value = true
  try {
    issues.value = await validateText(text.value)
    toast(`校验完成：${errorCount.value} 个硬性问题，${warnCount.value} 条建议`, 'warn')
  } finally {
    running.value = false
  }
}

fillSample()
</script>
