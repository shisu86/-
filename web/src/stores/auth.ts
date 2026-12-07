/**
 * 登录态。
 *
 * 仅保存当前演示身份，不做持久化：刷新页面即回到登录页。
 * 正式对接时这里换成后端登录接口返回的用户信息，token 由 Java 认证中心签发。
 */
import { reactive } from 'vue'
import { ROLES } from '../mock/data'
import type { Role, RoleKey } from '../types'

export const auth = reactive({
  user: null as Role | null,

  /** 按角色进入演示环境；拷贝一份，避免页面修改影响角色常量。 */
  login(key: RoleKey) {
    this.user = { ...ROLES[key], scope: [...ROLES[key].scope] }
  },

  logout() {
    this.user = null
  },
})
