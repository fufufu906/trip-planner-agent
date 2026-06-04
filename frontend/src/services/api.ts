import axios from 'axios'
import type { TripFormData, TripPlanResponse, SSECallbacks, ResumeRequest } from '@/types'

// @ts-ignore
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 300000, // 5 分钟
  headers: {
    'Content-Type': 'application/json'
  }
})

// 请求拦截器
apiClient.interceptors.request.use(
  (config) => {
    console.log('发送请求:', config.method?.toUpperCase(), config.url)
    return config
  },
  (error) => {
    console.error('请求错误:', error)
    return Promise.reject(error)
  }
)

// 响应拦截器
apiClient.interceptors.response.use(
  (response) => {
    console.log('收到响应:', response.status, response.config.url)
    return response
  },
  (error) => {
    console.error('响应错误:', error.response?.status, error.message)
    return Promise.reject(error)
  }
)

/**
 * 生成旅行计划 (同步模式)
 */
export async function generateTripPlan(formData: TripFormData): Promise<TripPlanResponse> {
  try {
    const response = await apiClient.post<TripPlanResponse>('/api/trip/plan', formData)
    return response.data
  } catch (error: any) {
    console.error('生成旅行计划失败:', error)
    throw new Error(error.response?.data?.detail || error.message || '生成旅行计划失败')
  }
}

/**
 * 流式生成旅行计划 (SSE 模式)
 *
 * 使用原生 fetch + ReadableStream 解析 SSE 事件流。
 * 每收到一个事件, 调用对应的回调函数:
 *   - onStatus:  Agent 状态更新 (进入节点/调用工具)
 *   - onChunk:   Planner Token 逐字输出
 *   - onComplete: 完整 TripPlan JSON
 *   - onError:   异常
 *
 * 返回一个 abort 函数, 调用后取消请求。
 *
 * @param formData  旅行表单数据
 * @param callbacks 事件回调
 * @returns         取消函数 (abort)
 */
export function streamTripPlan(
  formData: TripFormData,
  callbacks: SSECallbacks
): () => void {
  const controller = new AbortController()
  const { onStatus, onChunk, onComplete, onInterrupt, onError } = callbacks
  let idleTimer: ReturnType<typeof setInterval> | null = null  // 外层声明, 确保 .catch 能访问

  const url = `${API_BASE_URL}/api/trip/plan_stream`

  fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(formData),
    signal: controller.signal,
  })
    .then(async (response) => {
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`)
      }

      const reader = response.body?.getReader()
      if (!reader) {
        throw new Error('浏览器不支持 ReadableStream')
      }

      const decoder = new TextDecoder('utf-8')
      let buffer = ''  // 缓冲区: 处理跨 chunk 的不完整 SSE 行

      // 空闲超时: 超过 180 秒没有新数据视为连接死亡
      const IDLE_TIMEOUT_MS = 180000
      let lastDataTime = Date.now()
      idleTimer = setInterval(() => {
        if (Date.now() - lastDataTime > IDLE_TIMEOUT_MS) {
          console.warn('SSE 连接空闲超时, 主动断开')
          controller.abort()
        }
      }, 5000)

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        lastDataTime = Date.now()

        buffer += decoder.decode(value, { stream: true })

        // SSE 格式: "data: {...}\n\n" 每条消息以双换行分隔
        const lines = buffer.split('\n\n')
        // 最后一段可能不完整, 保留在 buffer
        buffer = lines.pop() || ''

        for (const line of lines) {
          const trimmed = line.trim()
          if (!trimmed || !trimmed.startsWith('data: ')) continue

          const jsonStr = trimmed.substring(6)  // 去掉 "data: " 前缀
          try {
            const event = JSON.parse(jsonStr)

            switch (event.type) {
              case 'status':
                onStatus?.(event)
                break
              case 'chunk':
                onChunk?.(event)
                break
              case 'complete':
                onComplete?.(event)
                break
              case 'interrupt':
                onInterrupt?.(event)
                break
              case 'error':
                onError?.(event)
                break
              default:
                console.warn('未知 SSE 事件类型:', event.type)
            }
          } catch (parseErr) {
            console.warn('SSE JSON 解析失败:', jsonStr, parseErr)
          }
        }
      }

      // 清理定时器
      if (idleTimer) clearInterval(idleTimer)

      // 处理缓冲区中剩余的数据
      if (buffer.trim().startsWith('data: ')) {
        try {
          const event = JSON.parse(buffer.trim().substring(6))
          if (event.type === 'complete') {
            onComplete?.(event)
          }
        } catch {
          // ignore
        }
      }
    })
    .catch((err: Error) => {
      if (idleTimer) clearInterval(idleTimer)
      if (err.name === 'AbortError') {
        console.log('SSE 请求已取消')
        return
      }
      console.error('SSE 流式请求失败:', err)
      onError?.({ type: 'error', message: err.message || '网络连接失败' })
    })

  // 返回取消函数
  return () => controller.abort()
}

/**
 * 从 Human-in-the-loop 断点恢复流式生成
 *
 * 当 Agent 在 planner 前暂停 (interrupt 事件) 后,
 * 用户输入反馈, 调用此接口继续生成。
 *
 * @param sessionId  初始请求的 session_id
 * @param feedback   用户反馈 (空字符串 = 直接确认)
 * @param callbacks  与 streamTripPlan 相同的回调接口
 * @returns          取消函数 (abort)
 */
export function resumeTripPlan(
  sessionId: string,
  feedback: string,
  callbacks: SSECallbacks
): () => void {
  const controller = new AbortController()
  const { onStatus, onChunk, onComplete, onError } = callbacks
  let idleTimer: ReturnType<typeof setInterval> | null = null

  const url = `${API_BASE_URL}/api/trip/resume_stream`

  const body: ResumeRequest = {
    session_id: sessionId,
    feedback: feedback,
  }

  fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: controller.signal,
  })
    .then(async (response) => {
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`)
      }

      const reader = response.body?.getReader()
      if (!reader) throw new Error('浏览器不支持 ReadableStream')

      const decoder = new TextDecoder('utf-8')
      let buffer = ''

      const IDLE_TIMEOUT_MS = 180000
      let lastDataTime = Date.now()
      idleTimer = setInterval(() => {
        if (Date.now() - lastDataTime > IDLE_TIMEOUT_MS) {
          console.warn('Resume SSE 连接空闲超时, 主动断开')
          controller.abort()
        }
      }, 5000)

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        lastDataTime = Date.now()

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          const trimmed = line.trim()
          if (!trimmed || !trimmed.startsWith('data: ')) continue
          const jsonStr = trimmed.substring(6)
          try {
            const event = JSON.parse(jsonStr)
            switch (event.type) {
              case 'status': onStatus?.(event); break
              case 'chunk': onChunk?.(event); break
              case 'complete': onComplete?.(event); break
              case 'error': onError?.(event); break
              default: console.warn('未知 Resume SSE 事件:', event.type)
            }
          } catch { /* ignore parse errors */ }
        }
      }

      if (idleTimer) clearInterval(idleTimer)
      // 处理残留
      if (buffer.trim().startsWith('data: ')) {
        try {
          const event = JSON.parse(buffer.trim().substring(6))
          if (event.type === 'complete') onComplete?.(event)
        } catch { /* ignore */ }
      }
    })
    .catch((err: Error) => {
      if (idleTimer) clearInterval(idleTimer)
      if (err.name === 'AbortError') {
        console.log('Resume SSE 请求已取消')
        return
      }
      console.error('Resume SSE 失败:', err)
      onError?.({ type: 'error', message: err.message || '恢复连接失败' })
    })

  return () => controller.abort()
}

/**
 * 健康检查
 */
export async function healthCheck(): Promise<any> {
  try {
    const response = await apiClient.get('/health')
    return response.data
  } catch (error: any) {
    console.error('健康检查失败:', error)
    throw new Error(error.message || '健康检查失败')
  }
}

export default apiClient
