<template>
  <div v-if="modal.options" class="modal-mask" @click.self="closeModal">
    <div class="modal">
      <div class="modal-h">{{ modal.options.title }}</div>
      <div class="modal-b" v-html="modal.options.body"></div>
      <div class="modal-f">
        <button v-if="modal.options.cancel !== null" class="btn btn-ghost" @click="closeModal">
          {{ modal.options.cancel ?? '取消' }}
        </button>
        <button class="btn" :class="modal.options.danger ? 'btn-red' : 'btn-primary'" @click="confirm">
          {{ modal.options.ok ?? '确认' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 全局确认弹窗。
 * body 用 v-html 渲染，只允许调用方传入代码内固定的文案，不要拼接用户输入。
 * 点击确认先关闭弹窗再执行回调，避免异步回调期间弹窗卡在界面上。
 */
import { closeModal, modal } from '../stores/ui'

function confirm() {
  const onOk = modal.options?.onOk
  closeModal()
  onOk?.()
}
</script>
