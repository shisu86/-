<template>
  <section class="view">
    <div class="page-head">
      <div>
        <h2>模型与参数配置</h2>
        <p>调整模型、检索参数与开关；保存后生效并记录审计。</p>
      </div>
    </div>

    <div class="grid g2">
      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>模型</h4>
        <div class="form-grid">
          <div><label class="fld">大语言模型</label><input v-model="form.llm" class="input" /></div>
          <div><label class="fld">Embedding 模型</label><input v-model="form.embedding" class="input" /></div>
          <div><label class="fld">温度</label><input v-model="form.temperature" class="input" /></div>
          <div><label class="fld">最大上下文</label><input v-model="form.maxContext" class="input" /></div>
        </div>
      </div>

      <div class="card card-pad">
        <h4 class="card-title"><span class="bar"></span>检索</h4>
        <div class="form-grid">
          <div><label class="fld">向量 TopK</label><input v-model="form.vectorTopK" class="input" /></div>
          <div><label class="fld">关键词 TopK</label><input v-model="form.keywordTopK" class="input" /></div>
          <div><label class="fld">RRF k</label><input v-model="form.rrfK" class="input" /></div>
          <div><label class="fld">检索超时（秒）</label><input v-model="form.timeout" class="input" /></div>
        </div>
      </div>
    </div>

    <div class="card card-pad" style="margin-top:18px">
      <h4 class="card-title"><span class="bar"></span>开关</h4>
      <div
        v-for="(item, index) in switches"
        :key="item.label"
        class="switch"
        :style="index === switches.length - 1 ? 'border-bottom:none' : ''"
      >
        <div>
          <div class="sw-label">{{ item.label }}</div>
          <div class="sw-desc">{{ item.desc }}</div>
        </div>
        <div class="toggle" :class="{ on: item.on }" @click="item.on = !item.on"></div>
      </div>
      <div class="row" style="margin-top:16px">
        <button class="btn btn-primary" :disabled="saving" @click="save">
          {{ saving ? '保存中…' : '保存配置' }}
        </button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/** 模型与检索参数配置；进入页面读取服务端配置，保存后写入 app_config 并记录审计。 */
import { onMounted, reactive, ref } from 'vue'
import { readConfig, saveConfig } from '../api'
import { toast } from '../stores/ui'

const form = reactive({
  llm: 'qwen2.5-72b-instruct',
  embedding: 'bge-m3 (1024d)',
  temperature: '0.2',
  maxContext: '8192',
  vectorTopK: '30',
  keywordTopK: '30',
  rrfK: '60',
  timeout: '2.0',
})

const switches = reactive([
  { label: '依赖故障自动降级', desc: '向量库/关键词索引故障时退回关键词检索', on: true },
  { label: '全量审计', desc: '记录检索、生成、修改、导出', on: true },
  { label: '导出水印', desc: '导出文件附带用户名与时间', on: true },
])

const saving = ref(false)

onMounted(async () => {
  const config = await readConfig()
  if (!config) return
  // 后端字段与表单字段一一映射；缺省时保留页面默认值
  form.llm = String(config.llm_model ?? form.llm)
  form.embedding = String(config.embed_model ?? form.embedding)
  form.temperature = String(config.temperature ?? form.temperature)
  form.maxContext = String(config.max_tokens ?? form.maxContext)
  form.vectorTopK = String(config.top_k_vec ?? form.vectorTopK)
  form.keywordTopK = String(config.top_k_es ?? form.keywordTopK)
  form.rrfK = String(config.rrf_k ?? form.rrfK)
  form.timeout = String(config.search_timeout ?? form.timeout)
  switches[0].on = Boolean(config.degrade_enabled ?? switches[0].on)
  switches[1].on = Boolean(config.audit_enabled ?? switches[1].on)
  switches[2].on = Boolean(config.watermark_enabled ?? switches[2].on)
})

async function save() {
  saving.value = true
  try {
    await saveConfig({
      llm_model: form.llm,
      embed_model: form.embedding,
      temperature: Number(form.temperature),
      max_tokens: Number(form.maxContext),
      top_k_vec: Number(form.vectorTopK),
      top_k_es: Number(form.keywordTopK),
      rrf_k: Number(form.rrfK),
      search_timeout: Number(form.timeout),
      degrade_enabled: switches[0].on,
      audit_enabled: switches[1].on,
      watermark_enabled: switches[2].on,
    })
    toast('配置已保存，变更已记录审计', 'ok')
  } catch (err) {
    toast(err instanceof Error ? err.message : '保存失败', 'err')
  } finally {
    saving.value = false
  }
}
</script>
