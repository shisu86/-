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
            <div v-if="message.degraded" class="tag" style="margin-top:8px">
              检索降级：结果可能不完整
            </div>
            <div v-if="message.sources?.length" class="sources">
              <div class="s-label">引用来源</div>
              <div
                v-for="(source, sourceIndex) in message.sources"
                :key="source.n"
                class="source-link"
                @click="openDoc(source)"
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
        <button v-if="busy" class="btn btn-ghost" @click="stop">停止</button>
        <button class="btn btn-primary" :disabled="busy" @click="send">发送</button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 知识问答。
 *
 * 走真实 SSE 流式接口，逐段追加文本；后端不可用时回退 mock，保证页面可用。
 * 组件卸载时中断在途请求，避免切页后继续写入已卸载组件。
 */
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { askQuestion } from '../api'
import { streamQa } from '../api/stream'
import { QA_SEED } from '../mock/data'
import { auth } from '../stores/auth'
import { toast } from '../stores/ui'
import type { QaMessage, Source } from '../types'

type ChatMessage = QaMessage & { typing?: boolean; degraded?: boolean }

const router = useRouter()
const user = computed(() => auth.user!)
const input = ref('')
const busy = ref(false)
const chatEl = ref<HTMLElement | null>(null)
const messages = ref<ChatMessage[]>(
  QA_SEED.map((m) => ({ ...m, sources: m.sources ? m.sources.map((s) => ({ ...s })) : undefined })),
)
const controller = ref<AbortController | null>(null)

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

  const abort = new AbortController()
  controller.value = abort
  const message = messages.value[aiIndex]

  try {
    await streamQa(
      question,
      (event) => {
        if (event.event === 'meta') {
          message.sources = event.data.sources.map((source) => ({
            n: String(source.n),
            t: source.title,
            docId: source.doc_id,
          }))
          message.degraded = event.data.degraded
        } else if (event.event === 'delta') {
          message.text += event.data.text
          scrollToBottom()
        } else if (event.event === 'error') {
          message.text = event.data.message
        } else if (event.event === 'done') {
          message.typing = false
        }
      },
      abort.signal,
    )
  } catch {
    if (!abort.signal.aborted) {
      // 后端不可用：回退 mock，页面仍可演示
      const result = await askQuestion(question, false)
      message.text = result.answer
      message.sources = result.sources
    }
  } finally {
    message.typing = false
    busy.value = false
    controller.value = null
    scrollToBottom()
  }
}

function stop() {
  controller.value?.abort()
}

function openDoc(source: Source) {
  if (!source.docId) return
  router.push({ path: `/doc/${source.docId}`, query: { from: 'qa' } })
}

onBeforeUnmount(() => controller.value?.abort())
</script>
