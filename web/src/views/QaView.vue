<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>知识问答</h2>
        <p>基于权限范围内的材料作答，答案标注引用来源，不编造材料之外的内容。</p>
      </div>
    </div>

    <div class="card" style="padding:20px 24px 16px">
      <div ref="chatEl" class="chat">
        <div v-for="(message, index) in messages" :key="index" class="msg" :class="message.who">
          <div class="m-avatar">{{ message.who === 'ai' ? '政' : user.short }}</div>
          <div class="bubble">
            <div class="msg-body" :class="{ typing: message.typing }">{{ message.text }}</div>
            <div v-if="message.sources?.length" class="sources">
              <div class="s-label">引用来源</div>
              <div
                v-for="(source, sourceIndex) in message.sources"
                :key="source.n"
                class="source-link"
                @click="openDoc(source.n)"
              >
                <span class="num">{{ sourceIndex + 1 }}</span>
                <span>{{ source.t }}</span>
                <span class="tag">{{ source.n }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="chat-input">
        <textarea
          v-model="input"
          rows="1"
          placeholder="请输入问题，例如：专项资金的使用范围有哪些？"
          @keydown.enter.exact.prevent="send"
        ></textarea>
        <button class="btn btn-primary" :disabled="busy" @click="send">发送</button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 知识问答。
 *
 * 回答用定时器逐字显示，模拟 SSE 流式输出；组件卸载时统一清理定时器，
 * 否则切页后仍会修改已卸载组件的状态。降级模式下回答必须提示结果不完整。
 */
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { askQuestion } from '../api'
import { QA_SEED } from '../mock/data'
import { auth } from '../stores/auth'
import { toast, ui } from '../stores/ui'
import type { QaMessage } from '../types'

type ChatMessage = QaMessage & { typing?: boolean }

const router = useRouter()
const user = computed(() => auth.user!)
const input = ref('')
const busy = ref(false)
const chatEl = ref<HTMLElement | null>(null)
const messages = ref<ChatMessage[]>(
  QA_SEED.map((m) => ({ ...m, sources: m.sources ? m.sources.map((s) => ({ ...s })) : undefined })),
)
const timers: number[] = []

function scrollToBottom() {
  nextTick(() => {
    if (chatEl.value) chatEl.value.scrollTop = chatEl.value.scrollHeight
  })
}

async function send() {
  if (busy.value) return
  const question = input.value.trim()
  if (!question) {
    toast('请输入问题', 'warn')
    return
  }
  input.value = ''
  messages.value.push({ who: 'user', text: question })
  const aiIndex = messages.value.length
  messages.value.push({ who: 'ai', text: '', typing: true })
  busy.value = true
  scrollToBottom()

  const result = await askQuestion(question, ui.degraded)
  const message = messages.value[aiIndex]
  let cursor = 0
  const timer = window.setInterval(() => {
    cursor += 1
    message.text = result.answer.slice(0, cursor)
    scrollToBottom()
    if (cursor >= result.answer.length) {
      window.clearInterval(timer)
      message.typing = false
      message.sources = result.sources
      busy.value = false
      scrollToBottom()
    }
  }, 18)
  timers.push(timer)
}

function openDoc(id: string) {
  router.push({ path: `/doc/${id}`, query: { from: 'qa' } })
}

onBeforeUnmount(() => {
  timers.forEach((t) => window.clearInterval(t))
})
</script>
