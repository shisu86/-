/**
 * 登录态。
 *
 * 演示环境不做持久化：刷新页面回到登录页。
 * 开发期登录时从 /dev-tokens.json 读取对应角色的 Token（由 scripts/dev_token.py 生成），
 * 正式对接后换成 Java 认证中心返回的 Token，其余代码不变。
 */
import { reactive } from 'vue'
import { ROLES } from '../mock/data'
import type { Role, RoleKey } from '../types'

async function loadDevToken(key: RoleKey): Promise<string | null> {
  try {
    const response = await fetch('/dev-tokens.json', { cache: 'no-store' })
    if (!response.ok) return null
    const tokens = (await response.json()) as Record<string, string>
    return tokens[key] ?? null
  } catch {
    // 没有 Token 时页面仍可走 mock 演示
    return null
  }
}

export const auth = reactive({
  user: null as Role | null,
  /** 后端调用所需的 JWT；为空表示未接入真实接口。 */
  token: null as string | null,

  async login(key: RoleKey) {
    this.user = { ...ROLES[key], scope: [...ROLES[key].scope] }
    this.token = await loadDevToken(key)
  },

  logout() {
    this.user = null
    this.token = null
  },
})
