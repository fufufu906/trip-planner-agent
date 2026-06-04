// 类型定义

export interface Location {
  longitude: number
  latitude: number
}

export interface Attraction {
  name: string
  address: string
  location: Location
  visit_duration: number
  description: string
  category?: string
  rating?: number
  image_url?: string
  ticket_price?: number
}

export interface Meal {
  type: 'breakfast' | 'lunch' | 'dinner' | 'snack'
  name: string
  address?: string
  location?: Location
  description?: string
  estimated_cost?: number
}

export interface Hotel {
  name: string
  address: string
  location?: Location
  price_range: string
  rating: string
  distance: string
  type: string
  estimated_cost?: number
}

export interface Budget {
  total_attractions: number
  total_hotels: number
  total_meals: number
  total_transportation: number
  total: number
}

export interface DayPlan {
  date: string
  day_index: number
  description: string
  transportation: string
  accommodation: string
  hotel?: Hotel
  attractions: Attraction[]
  meals: Meal[]
}

export interface WeatherInfo {
  date: string
  day_weather: string
  night_weather: string
  day_temp: number
  night_temp: number
  wind_direction: string
  wind_power: string
}

export interface TripPlan {
  city: string
  start_date: string
  end_date: string
  days: DayPlan[]
  weather_info: WeatherInfo[]
  overall_suggestions: string
  budget?: Budget
}

export interface TripFormData {
  city: string
  start_date: string
  end_date: string
  travel_days: number
  transportation: string
  accommodation: string
  preferences: string[]
  free_text_input: string
  user_id?: string
  session_id?: string
}

export interface TripPlanResponse {
  success: boolean
  message: string
  data?: TripPlan
}

// ==================== SSE 流式事件类型 ====================

/** 状态更新事件: Agent 进入某个节点或调用工具 */
export interface SSEStatusEvent {
  type: 'status'
  node?: string
  message: string
}

/** Token 输出事件: Planner 节点的逐字流式输出 */
export interface SSEChunkEvent {
  type: 'chunk'
  content: string
}

/** 完成事件: 包含完整的 TripPlan JSON */
export interface SSECompleteEvent {
  type: 'complete'
  data: TripPlan
}

/** 中断事件: Human-in-the-loop, Agent 等待用户确认/修改 */
export interface SSEInterruptEvent {
  type: 'interrupt'
  message: string
  node?: string
}

/** 错误事件 */
export interface SSEErrorEvent {
  type: 'error'
  message: string
}
/** SSE 流式回调接口 (扩展 interrupt) */
export interface SSECallbacks {
  onStatus?: (event: SSEStatusEvent) => void
  onChunk?: (event: SSEChunkEvent) => void
  onComplete?: (event: SSECompleteEvent) => void
  onInterrupt?: (event: SSEInterruptEvent) => void
  onError?: (event: SSEErrorEvent) => void
}

/** 恢复请求 */
export interface ResumeRequest {
  session_id: string
  feedback: string
}

