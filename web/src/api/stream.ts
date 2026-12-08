/**
 * SSE 流式问答。
 *
 * 术语：SSE（Server-Sent Events）是服务端单向推送文本的协议，
 * 每行 `event:` / `data:` 组成一条事件，事件之间用空行分隔。
 *
 * 用 fetch + ReadableStream 而不是 EventSource：
 * EventSource 只能发 GET、不能自定义请求头，无法带 Authorization 和 JSON 请求体。
 */
import { auth } from '../stores/auth'

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8010'

export interface QaSource {
  n: number
  doc_id: string
  title: string
}

export type QaEvent =
  | { event: 'meta'; data: { sources: QaSource[]; degraded: boolean } }
  | { event: 'delta'; data: { text: string } }
  | { event: 'done'; data: { degraded: boolean; status: string } }
  | { event: 'error'; data: { code: string; message: string } }

/** 发起问答并逐事件回调；signal 用于「停止生成」。 */
export async function streamQa(
  query: string,
  onEvent: (event: QaEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(`${BASE_URL}/v1/qa/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(auth.token ? { Authorization: `Bearer ${auth.token}` } : {}),
    },
    body: JSON.stringify({ query }),
    signal,
  })

  if (!response.ok || !response.body) {
    throw new Error(`问答请求失败（${response.status}）`)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    // 空行分隔一个完整事件；可能一次读到多条，循环处理
    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const raw = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      dispatch(raw, onEvent)
      boundary = buffer.indexOf('\n\n')
    }
  }
}

function dispatch(raw: string, onEvent: (event: QaEvent) => void) {
  let eventName = 'message'
  const dataLines: string[] = []

  for (const line of raw.split(/\r?\n/)) {
    // 以冒号开头的是注释/心跳，直接忽略
    if (line.startsWith(':')) continue
    if (line.startsWith('event:')) {
      eventName = line.slice('event:'.length).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice('data:'.length).trim())
    }
  }

  if (!dataLines.length) return
  try {
    onEvent({ event: eventName, data: JSON.parse(dataLines.join('\n')) } as QaEvent)
  } catch {
    // 分片异常不应打断整条流，跳过即可
  }
}
