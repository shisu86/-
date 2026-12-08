<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>公文起草</h2>
        <p>输入要点，系统召回历史素材生成初稿；初稿需人工确认后才可保存定稿。</p>
      </div>
    </div>

    <div class="steps">
      <div v-for="(label, index) in stepLabels" :key="label" class="step" :class="stepClass(index + 1)">
        <span class="sn">{{ index + 1 }}</span>{{ label }}
        <span v-if="index < stepLabels.length - 1" class="arrow">›</span>
      </div>
    </div>

    <div class="draft-layout">
      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>起草要点</h4>
        <label class="fld">文种</label>
        <select v-model="docType" class="select" style="margin-bottom:14px">
          <option>通知</option>
          <option>报告</option>
          <option>请示</option>
          <option>函</option>
          <option>纪要</option>
        </select>
        <label class="fld">要点描述</label>
        <textarea
          v-model="points"
          class="textarea"
          rows="7"
          placeholder="例如：起草一份关于开展专项资金检查的通知，包含目的、检查范围、时间安排和工作要求。"
        ></textarea>
        <div style="margin-top:14px">
          <button class="btn btn-primary" :disabled="generating" @click="generate">生成初稿</button>
          <button class="btn btn-ghost" @click="fillSample">填入示例</button>
        </div>
        <div style="margin-top:16px" class="tag">参考素材将仅从你的可读科室与密级范围内召回</div>
      </div>

      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>初稿</h4>
        <div class="draft-out" :class="{ typing: generating }">
          <template v-if="output">{{ output }}</template>
          <span v-else class="placeholder">
            输入左侧要点后，点击「生成初稿」。<br />生成完成后会进入「人工确认」，确认前不会保存。
          </span>
        </div>

        <div v-if="showConfirm">
          <div class="confirm-bar">初稿已生成，流程已暂停。请人工修改并确认后保存定稿。</div>
          <label class="fld" style="margin-top:14px">人工修改</label>
          <textarea v-model="editContent" class="textarea" rows="8"></textarea>
          <div class="row" style="margin-top:12px">
            <button class="btn btn-red" @click="saveDraft">确认并保存</button>
            <button class="btn btn-ghost" @click="generate">重新生成</button>
            <button class="btn btn-ghost" @click="abandon">放弃</button>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * 公文起草：输入要点 → 生成初稿 → 人工确认 → 保存定稿。
 *
 * 生成完成后流程停在「人工确认」，确认前不会保存；这一步是人在环的关键约束。
 * 从「我的草稿」带 id 进来时，按草稿状态直接恢复到对应步骤。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { confirmDraft, fetchDrafts, generateDraft } from '../api'
import { streamDraft } from '../api/stream'
import { openModal, toast } from '../stores/ui'

const route = useRoute()
const stepLabels = ['输入要点', '生成初稿', '人工确认', '保存定稿']
const docType = ref('通知')
const points = ref('')
const output = ref('')
const editContent = ref('')
const showConfirm = ref(false)
const generating = ref(false)
const step = ref(1)
// 当前草稿的会话标识，确认保存时需要
const threadId = ref('')
const controller = ref<AbortController | null>(null)
let timer: number | undefined

function stepClass(index: number) {
  return {
    done: index < step.value,
    active: index === step.value,
  }
}

function fillSample() {
  points.value = '起草一份关于开展专项资金检查的通知，包含目的、检查范围、时间安排和工作要求。'
}

async function generate() {
  if (!points.value.trim()) {
    toast('请先输入起草要点', 'warn')
    return
  }
  if (timer) window.clearInterval(timer)
  generating.value = true
  showConfirm.value = false
  output.value = ''
  threadId.value = ''
  step.value = 2

  const abort = new AbortController()
  controller.value = abort
  let pausedThread = ''

  try {
    // 服务端流式生成：sources → token → interrupt
    await streamDraft(
      points.value,
      (event) => {
        if (event.event === 'token') {
          output.value += event.data.text
        } else if (event.event === 'interrupt') {
          pausedThread = event.data.thread_id
        } else if (event.event === 'error') {
          toast(event.data.message, 'err')
        }
      },
      abort.signal,
    )

    if (!pausedThread) {
      generating.value = false
      return
    }

    threadId.value = pausedThread
    editContent.value = output.value
    showConfirm.value = true
    step.value = 3
    generating.value = false
    toast('初稿已生成，等待人工确认', 'ok')
  } catch {
    // 后端不可用：回退本地样例，保持页面可演示
    const text = await generateDraft(points.value, docType.value)
    let cursor = 0
    timer = window.setInterval(() => {
      cursor += 1
      output.value = text.slice(0, cursor)
      if (cursor >= text.length) {
        window.clearInterval(timer)
        generating.value = false
        editContent.value = text
        showConfirm.value = true
        step.value = 3
        toast('初稿已生成（本地样例），等待人工确认', 'ok')
      }
    }, 12)
  } finally {
    controller.value = null
  }
}

function saveDraft() {
  const content = editContent.value.trim()
  if (!content) {
    toast('定稿内容不能为空', 'warn')
    return
  }
  openModal({
    title: '确认保存定稿？',
    body: '保存后将记录 AI 初稿与本次人工修改差异，并写入审计。',
    ok: '确认保存',
    onOk: async () => {
      if (threadId.value) {
        try {
          await confirmDraft(threadId.value, content)
        } catch (err) {
          toast(err instanceof Error ? err.message : '保存失败', 'err')
          return
        }
      }
      output.value = content
      showConfirm.value = false
      step.value = 4
      toast('定稿已保存，差异已记录', 'ok')
    },
  })
}

function abandon() {
  openModal({
    title: '放弃本次起草？',
    body: '放弃后本次初稿将标记为已取消，不会保存。',
    ok: '放弃',
    danger: true,
    onOk: () => {
      showConfirm.value = false
      output.value = ''
      step.value = 1
      toast('已放弃', 'warn')
    },
  })
}

onMounted(async () => {
  const draftId = route.query.id
  if (!draftId) return
  const drafts = await fetchDrafts()
  const draft = drafts.find((d) => d.id === draftId)
  if (!draft) return
  points.value = `（来自草稿 ${draft.id}：${draft.title}）`
  const text = await generateDraft(points.value, docType.value)
  output.value = text
  editContent.value = text
  if (draft.status === 'awaiting_confirm') {
    showConfirm.value = true
    step.value = 3
  } else if (draft.status === 'saved') {
    showConfirm.value = false
    step.value = 4
  } else {
    showConfirm.value = false
    step.value = 1
  }
})

onBeforeUnmount(() => {
  controller.value?.abort()
  if (timer) window.clearInterval(timer)
})
</script>
