<template>
  <div class="modal-mask" @click.self="$emit('close')">
    <div class="modal" style="max-width:520px">
      <div class="modal-h">上传文档</div>
      <div class="modal-b">
        <label class="fld">选择文件</label>
        <input ref="fileInput" type="file" accept=".docx,.pdf,.xlsx" class="input" @change="onFile" />
        <div class="tag" style="margin-top:8px">当前支持 docx / pdf / xlsx，单文件不超过 200MB，上传后由后台异步解析入库</div>

        <div class="row" style="gap:14px;margin-top:16px;flex-wrap:nowrap">
          <div style="flex:1">
            <label class="fld">归属科室</label>
            <select v-model="dept" class="select">
              <option v-for="item in deptOptions" :key="item.value" :value="item.value">
                {{ item.label }}
              </option>
            </select>
          </div>
          <div style="flex:1">
            <label class="fld">密级</label>
            <select v-model.number="level" class="select">
              <option v-for="value in levelOptions" :key="value" :value="value">
                {{ LEVEL[value] }}
              </option>
            </select>
          </div>
        </div>

        <div v-if="error" class="tag" style="margin-top:12px;color:var(--red);border-color:var(--red)">
          {{ error }}
        </div>
      </div>
      <div class="modal-f">
        <button class="btn btn-ghost" @click="$emit('close')">取消</button>
        <button class="btn btn-primary" :disabled="!file || uploading" @click="submit">
          {{ uploading ? '上传中…' : '开始上传' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 上传文档弹窗。
 *
 * 科室只能从本人可读范围里选，密级不超过本人上限，与服务端校验保持一致；
 * 服务端仍会再校验一次，这里是提前拦截、减少无效请求。
 */
import { computed, ref } from 'vue'
import { uploadDocument } from '../api'
import { auth } from '../stores/auth'
import { toast } from '../stores/ui'
import { DEPT_NAME, LEVEL } from '../utils/labels'

const emit = defineEmits<{ close: []; uploaded: [taskId: string] }>()

const file = ref<File | null>(null)
const uploading = ref(false)
const error = ref('')

const deptOptions = computed(() => {
  const scope = auth.user?.scope ?? []
  const ids = scope.includes('*') ? Object.keys(DEPT_NAME) : scope
  return ids.map((id) => ({ value: id, label: DEPT_NAME[id] ?? id }))
})

const levelOptions = computed(() => {
  const max = auth.user?.maxLevel ?? 1
  return Array.from({ length: max }, (_, index) => index + 1)
})

const dept = ref(deptOptions.value[0]?.value ?? '')
const level = ref(Math.min(2, auth.user?.maxLevel ?? 2))

function onFile(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
  error.value = ''
}

/** 浏览器不支持 randomUUID 时（内网 http 非 localhost）退回时间戳。 */
function newRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `req-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

async function submit() {
  if (!file.value || uploading.value) return
  uploading.value = true
  error.value = ''

  const form = new FormData()
  form.append('file', file.value)
  form.append('dept_id', dept.value)
  form.append('security_level', String(level.value))
  form.append('request_id', newRequestId())

  try {
    const result = await uploadDocument(form)
    toast(
      result.dedup ? '已存在相同内容或正在处理中，不重复入库' : '上传成功，正在后台解析入库…',
      'ok',
    )
    emit('uploaded', result.taskId)
    emit('close')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '上传失败'
  } finally {
    uploading.value = false
  }
}
</script>
