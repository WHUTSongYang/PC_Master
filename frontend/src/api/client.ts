const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

// ── 类型定义 ────────────────────────────────────────────────────────────────

export interface HardwarePart {
  category?: string
  name?: string
  price?: number
  reason?: string
  source_url?: string
}

export interface PriceReport {
  total_price?: number
  currency?: string
  items?: Array<Record<string, unknown>>
  warnings?: string[]
}

export interface CompatibilityReport {
  passed?: boolean
  warnings?: string[]
  issues?: string[]
}

export interface SSEEvent {
  type: 'thinking' | 'message' | 'build' | 'done'
  agent?: string
  content?: string
  data?: HardwarePart[]
  price_report?: PriceReport
  compatibility_report?: CompatibilityReport
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  build?: HardwarePart[]
  price_report?: PriceReport
  compatibility_report?: CompatibilityReport
  thinking?: boolean
}

export interface ChatStartResponse {
  session_id: string
}

// ── API 调用 ────────────────────────────────────────────────────────────────

export async function startChat(): Promise<ChatStartResponse> {
  return request<ChatStartResponse>('/api/chat/start', { method: 'POST' })
}

export async function* sendChatMessage(
  sessionId: string,
  message: string,
): AsyncGenerator<SSEEvent> {
  const response = await fetch(`${API_BASE_URL}/api/chat/${sessionId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(text || `请求失败：${response.status}`)
  }

  const reader = response.body?.getReader()
  if (!reader) throw new Error('浏览器不支持流式读取')

  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { done, value } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() ?? ''

    for (const line of lines) {
      if (line.startsWith('data: ')) {
        const jsonStr = line.slice(6).trim()
        if (!jsonStr) continue
        try {
          const event: SSEEvent = JSON.parse(jsonStr)
          yield event
        } catch {
          // 解析失败的行跳过
        }
      }
    }
  }

  // 处理 buffer 中剩余内容
  if (buffer.startsWith('data: ')) {
    const jsonStr = buffer.slice(6).trim()
    if (jsonStr) {
      try {
        yield JSON.parse(jsonStr)
      } catch {
        // 忽略
      }
    }
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, init)
  if (!response.ok) {
    const message = await response.text()
    throw new Error(message || `请求失败：${response.status}`)
  }
  return response.json() as Promise<T>
}