<template>
  <aside class="sidebar">
    <div class="brand-row">
      <div class="brand-seal">政</div>
      <div class="brand-text"><b>公文智能体</b><small>GOV DOC AI</small></div>
    </div>

    <nav class="nav">
      <template v-for="group in visibleNav" :key="group.group">
        <div class="nav-group">{{ group.group }}</div>
        <router-link
          v-for="item in group.items"
          :key="item.id"
          :to="`/${item.id}`"
          class="nav-item"
          active-class="active"
        >
          <span class="ico">{{ item.ico }}</span>
          <span>{{ item.label }}</span>
        </router-link>
      </template>
    </nav>

    <div class="side-foot">
      <div class="user-chip">
        <div class="avatar">{{ auth.user?.short }}</div>
        <div>
          <div class="u-name">{{ auth.user?.name }}</div>
          <div class="u-role">{{ auth.user?.title }} · {{ auth.user?.deptName }}</div>
        </div>
      </div>
      <button class="logout" @click="logout">切换身份</button>
    </div>
  </aside>
</template>

<script setup lang="ts">
/**
 * 左侧导航。
 * 菜单按角色过滤，只显示当前身份能进的页面；
 * 直接输 URL 的越权访问由路由守卫拦截，两者互不替代。
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { NAV } from '../mock/data'
import { auth } from '../stores/auth'

const router = useRouter()

const visibleNav = computed(() => {
  const role = auth.user?.key
  if (!role) return []
  return NAV.map((group) => ({
    ...group,
    items: group.items.filter((item) => item.roles.includes(role)),
  })).filter((group) => group.items.length > 0)
})

function logout() {
  auth.logout()
  router.push('/login')
}
</script>
