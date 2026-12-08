/**
 * HTTP 请求封装。
 *
 * 开发期后端在 127.0.0.1:8010，Token 从登录时读取的 dev-tokens.json 取；
 * 生产由 Java 网关统一注入登录态，这里只需保留 Authorization 头透传。
 */
import { auth } from '../stores/auth'

export const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8010'

/** 带状态码与业务错误码的异常，页面据此区分 403 与「后端不可用」。 */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (auth.token) {
    headers.set('Authorization', `Bearer ${auth.token}`)
  }
  // FormData 由浏览器自动带 boundary，不能手动设置 Content-Type
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(BASE_URL + path, { ...init, headers })
  const body = (await response.json().catch(() => null)) as
    | { message?: string; code?: string }
    | null

  if (!response.ok) {
    throw new ApiError(
      response.status,
      body?.message ?? `请求失败（${response.status}）`,
      body?.code,
    )
  }
  return body as T
}
