<template>
  <div class="login">
    <div class="login-brand">
      <div class="seal">政</div>
      <h1>政务公文智能体</h1>
      <div class="sub">内部公文辅助与知识库</div>
      <div
        style="margin-top:34px;height:1px;background:linear-gradient(90deg,rgba(255,255,255,.18),transparent);position:relative;z-index:1"
      ></div>
      <div class="brand-foot">原型演示 v0.1 · 正式环境由统一认证登录</div>
    </div>

    <div class="login-panel">
      <h2>选择身份进入</h2>
      <p class="hint">
        不同角色可见的页面与数据范围不同。此处用于演示权限差异与交互流程，非真实登录。
      </p>
      <div class="role-grid">
        <button v-for="role in roles" :key="role.key" class="role-card" @click="enter(role.key)">
          <span class="rc-lv">密级 ≤ {{ LEVEL[role.maxLevel] }}</span>
          <div class="rc-title">{{ role.title }}</div>
          <div class="rc-meta">{{ role.name }} · {{ role.deptName }}</div>
          <div class="rc-desc">{{ role.desc }}</div>
        </button>
      </div>
      <div class="login-note">
        密级数值越小越公开；用户只能检索不超过自身密级上限、且在可读科室范围内的文件。
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 演示登录页：选择角色进入，不做真实认证。
 * 正式环境由 Java 统一认证签发 JWT，前端只负责携带 Token 调用后端。
 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fetchRoles } from '../api'
import { auth } from '../stores/auth'
import { toast } from '../stores/ui'
import type { Role, RoleKey } from '../types'
import { LEVEL } from '../utils/labels'

const router = useRouter()
const roles = ref<Role[]>([])

onMounted(async () => {
  roles.value = await fetchRoles()
})

async function enter(key: RoleKey) {
  await auth.login(key)
  toast('已进入：' + auth.user?.title, 'ok')
  router.push('/dashboard')
}
</script>
