<template>
  <div class="home-container">
    <!-- 背景装饰 -->
    <div class="bg-decoration">
      <div class="circle circle-1"></div>
      <div class="circle circle-2"></div>
      <div class="circle circle-3"></div>
    </div>

    <!-- 页面标题 -->
    <div class="page-header">
      <div class="icon-wrapper">
        <span class="icon">✈️</span>
      </div>
      <h1 class="page-title">智能旅行助手</h1>
      <p class="page-subtitle">基于AI的个性化旅行规划,让每一次出行都完美无忧</p>
    </div>

    <a-card class="form-card" :bordered="false">
      <a-form
        :model="formData"
        layout="vertical"
        @finish="handleSubmit"
      >
        <!-- 第一步:目的地和日期 -->
        <div class="form-section">
          <div class="section-header">
            <span class="section-icon">📍</span>
            <span class="section-title">目的地与日期</span>
          </div>

          <a-row :gutter="24">
            <a-col :span="8">
              <a-form-item name="city" :rules="[{ required: true, message: '请输入目的地城市' }]" :htmlFor="'city'">
                <template #label>
                  <span class="form-label">目的地城市</span>
                </template>
                <a-input
                  id="city"
                  v-model:value="formData.city"
                  placeholder="例如: 北京"
                  size="large"
                  class="custom-input"
                >
                  <template #prefix>
                    <span style="color: #1890ff;">🏙️</span>
                  </template>
                </a-input>
              </a-form-item>
            </a-col>
            <a-col :span="6">
              <a-form-item name="start_date" :rules="[{ required: true, message: '请选择开始日期' }]" :htmlFor="'start_date'">
                <template #label>
                  <span class="form-label">开始日期</span>
                </template>
                <a-date-picker
                  id="start_date"
                  v-model:value="formData.start_date"
                  style="width: 100%"
                  size="large"
                  class="custom-input"
                  placeholder="选择日期"
                />
              </a-form-item>
            </a-col>
            <a-col :span="6">
              <a-form-item name="end_date" :rules="[{ required: true, message: '请选择结束日期' }]" :htmlFor="'end_date'">
                <template #label>
                  <span class="form-label">结束日期</span>
                </template>
                <a-date-picker
                  id="end_date"
                  v-model:value="formData.end_date"
                  style="width: 100%"
                  size="large"
                  class="custom-input"
                  placeholder="选择日期"
                />
              </a-form-item>
            </a-col>
            <a-col :span="4">
              <div class="form-label" style="margin-bottom: 8px;">旅行天数</div>
              <div class="days-display-compact">
                <span class="days-value">{{ formData.travel_days }}</span>
                <span class="days-unit">天</span>
              </div>
            </a-col>
          </a-row>
        </div>

        <!-- 第二步:偏好设置 -->
        <div class="form-section">
          <div class="section-header">
            <span class="section-icon">⚙️</span>
            <span class="section-title">偏好设置</span>
          </div>

          <a-row :gutter="24">
            <a-col :span="8">
              <a-form-item name="transportation" :htmlFor="'transportation'">
                <template #label>
                  <span class="form-label">交通方式</span>
                </template>
                <a-select id="transportation" v-model:value="formData.transportation" size="large" class="custom-select">
                  <a-select-option value="公共交通">🚇 公共交通</a-select-option>
                  <a-select-option value="自驾">🚗 自驾</a-select-option>
                  <a-select-option value="步行">🚶 步行</a-select-option>
                  <a-select-option value="混合">🔀 混合</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :span="8">
              <a-form-item name="accommodation" :htmlFor="'accommodation'">
                <template #label>
                  <span class="form-label">住宿偏好</span>
                </template>
                <a-select id="accommodation" v-model:value="formData.accommodation" size="large" class="custom-select">
                  <a-select-option value="经济型酒店">💰 经济型酒店</a-select-option>
                  <a-select-option value="舒适型酒店">🏨 舒适型酒店</a-select-option>
                  <a-select-option value="豪华酒店">⭐ 豪华酒店</a-select-option>
                  <a-select-option value="民宿">🏡 民宿</a-select-option>
                </a-select>
              </a-form-item>
            </a-col>
            <a-col :span="8">
              <a-form-item name="preferences" :htmlFor="'preferences_history'">
                <template #label>
                  <span class="form-label">旅行偏好</span>
                </template>
                <div class="preference-tags">
                  <a-checkbox-group id="preferences" v-model:value="formData.preferences" class="custom-checkbox-group">
                    <a-checkbox id="preferences_history" value="历史文化" class="preference-tag">🏛️ 历史文化</a-checkbox>
                    <a-checkbox value="自然风光" class="preference-tag">🏞️ 自然风光</a-checkbox>
                    <a-checkbox value="美食" class="preference-tag">🍜 美食</a-checkbox>
                    <a-checkbox value="购物" class="preference-tag">🛍️ 购物</a-checkbox>
                    <a-checkbox value="艺术" class="preference-tag">🎨 艺术</a-checkbox>
                    <a-checkbox value="休闲" class="preference-tag">☕ 休闲</a-checkbox>
                  </a-checkbox-group>
                </div>
              </a-form-item>
            </a-col>
          </a-row>
        </div>

        <!-- 第三步:额外要求 -->
        <div class="form-section">
          <div class="section-header">
            <span class="section-icon">💬</span>
            <span class="section-title">额外要求</span>
          </div>

          <a-form-item name="free_text_input" :htmlFor="'free_text_input'">
            <a-textarea
              id="free_text_input"
              v-model:value="formData.free_text_input"
              placeholder="请输入您的额外要求,例如:想去看升旗、需要无障碍设施、对海鲜过敏等..."
              :rows="3"
              size="large"
              class="custom-textarea"
            />
          </a-form-item>
        </div>

        <!-- 提交按钮 -->
        <a-form-item>
          <a-button
            type="primary"
            html-type="submit"
            :loading="loading"
            size="large"
            block
            class="submit-button"
          >
            <template v-if="!loading">
              <span class="button-icon">🚀</span>
              <span>开始规划我的旅行</span>
            </template>
            <template v-else>
              <span>正在生成中...</span>
            </template>
          </a-button>
        </a-form-item>

        <!-- 流式进度面板 -->
        <div v-if="loading" class="stream-panel">
          <div class="stream-header">
            <span class="stream-title">🤖 AI 正在规划中...</span>
            <a-button
              size="small"
              danger
              @click="cancelStream"
              :loading="cancelling"
            >
              取消
            </a-button>
          </div>

          <!-- 状态日志: 类似终端输出 -->
          <div class="stream-log" ref="logContainer">
            <div
              v-for="(log, idx) in statusLogs"
              :key="idx"
              class="log-entry"
              :class="{ 'log-new': idx === statusLogs.length - 1 && !log.stable }"
            >
              <span class="log-time">{{ log.time }}</span>
              <span class="log-msg">{{ log.message }}</span>
            </div>
          </div>

          <!-- Planner 打字机效果预览 -->
          <div v-if="streamPreview" class="stream-preview">
            <div class="preview-label">📋 实时计划预览</div>
            <div class="preview-content">{{ streamPreview }}</div>
          </div>

          <!-- Human-in-the-loop 中断确认面板 -->
          <div v-if="interrupted" class="interrupt-panel">
            <div class="interrupt-header">
              <span class="interrupt-icon">⏸️</span>
              <span>Agent 请求确认</span>
            </div>
            <div class="interrupt-body">
              <p class="interrupt-message">{{ interruptMessage }}</p>
              <a-textarea
                v-model:value="userFeedback"
                :rows="3"
                placeholder="输入修改意见 (如: '多安排博物馆', '酒店换成全季')，留空则直接生成..."
                :disabled="resuming"
                class="interrupt-input"
              />
            </div>
            <div class="interrupt-actions">
              <a-button
                type="primary"
                size="large"
                :loading="resuming"
                @click="resumeGeneration"
              >
                {{ userFeedback.trim() ? '✏️ 提交意见并继续' : '✅ 直接生成计划' }}
              </a-button>
              <a-button
                size="large"
                :disabled="resuming"
                @click="cancelStream"
              >
                ❌ 取消
              </a-button>
            </div>
          </div>

          <!-- 进度指示器 (非中断状态显示) -->
          <div v-if="!interrupted" class="stream-progress">
            <div class="progress-bar">
              <div class="progress-fill" :style="{ width: streamProgress + '%' }"></div>
            </div>
            <span class="progress-text">{{ streamProgress }}%</span>
          </div>
        </div>
      </a-form>
    </a-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, watch, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import { streamTripPlan, resumeTripPlan } from '@/services/api'
import type { TripFormData, SSEStatusEvent, SSEChunkEvent, SSECompleteEvent, SSEInterruptEvent, SSEErrorEvent } from '@/types'
import type { Dayjs } from 'dayjs'
import dayjs from "dayjs"

const router = useRouter()
const loading = ref(false)
const cancelling = ref(false)
const streamProgress = ref(0)
const streamPreview = ref('')

// Human-in-the-loop 中断状态
const interrupted = ref(false)
const interruptMessage = ref('')
const userFeedback = ref('')
const resuming = ref(false)
const currentSessionId = ref('')  // 保存 session_id 用于恢复

// 状态日志列表: 每条日志 { time, message, stable }
interface LogEntry {
  time: string
  message: string
  stable: boolean
}
const statusLogs = ref<LogEntry[]>([])
const logContainer = ref<HTMLElement | null>(null)

// 取消控制器
let cancelStreamFn: (() => void) | null = null

type TripFormDraft = Omit<TripFormData, 'start_date' | 'end_date'> & {
  start_date: Dayjs | null
  end_date: Dayjs | null
}

const formData = reactive<TripFormDraft>({
  city: '',
  start_date: null,
  end_date: null,
  travel_days: 1,
  transportation: '公共交通',
  accommodation: '经济型酒店',
  preferences: [],
  free_text_input: ''
})

// 监听日期变化, 自动计算旅行天数
watch([() => formData.start_date, () => formData.end_date], ([start, end]) => {
  if (start && end) {
    const days = end.diff(start, 'day') + 1
    if (days > 0 && days <= 30) {
      formData.travel_days = days
    } else if (days > 30) {
      message.warning('旅行天数不能超过30天')
      formData.end_date = null
    } else {
      message.warning('结束日期不能早于开始日期')
      formData.end_date = null
    }
  }
})

/** 添加一条状态日志 */
function addLog(msg: string) {
  // 1. 生成带格式的时间
  const time = dayjs().format('HH:mm:ss')

  // 2. 创建独立的对象引用
  const newLog = { time, message: msg, stable: false }
  statusLogs.value.push(newLog)

  // 3. 闭包精准修改，无惧数组变动
  setTimeout(() => {
    newLog.stable = true
  }, 1000)

  // 4. 滚动到底部
  nextTick(() => {
    if (logContainer.value) {
      logContainer.value.scrollTop = logContainer.value.scrollHeight
    }
  })
}

/** 取消流式请求 */
function cancelStream() {
  cancelling.value = true
  if (cancelStreamFn) {
    cancelStreamFn()
    cancelStreamFn = null
  }
  addLog('⚠️ 用户取消了请求')
  setTimeout(() => {
    loading.value = false
    cancelling.value = false
    resetStreamState()
  }, 500)
}

/** 从 Human-in-the-loop 断点恢复生成 */
function resumeGeneration() {
  if (!currentSessionId.value) {
    message.error('会话 ID 丢失, 无法恢复')
    return
  }

  resuming.value = true
  interrupted.value = false
  streamPreview.value = ''  // 清空之前的预览
  addLog('📋 正在根据您的反馈生成最终计划...')

  cancelStreamFn = resumeTripPlan(
    currentSessionId.value,
    userFeedback.value,
    {
      onStatus: (event: SSEStatusEvent) => {
        addLog(event.message)
      },

      onChunk: (event: SSEChunkEvent) => {
        streamPreview.value += event.content
        streamProgress.value = 90
        nextTick(() => {
          if (logContainer.value) {
            logContainer.value.scrollTop = logContainer.value.scrollHeight
          }
        })
      },

      onComplete: (event: SSECompleteEvent) => {
        streamProgress.value = 100
        addLog('✅ 计划生成完成!')

        try {
          if (!event.data || !event.data.city || !event.data.days) {
            throw new Error('返回的计划数据不完整')
          }
          sessionStorage.setItem('tripPlan', JSON.stringify(event.data))
          message.success('旅行计划生成成功!')

          setTimeout(() => {
            loading.value = false
            resuming.value = false
            resetStreamState()
            router.push('/result')
          }, 800)
        } catch (parseErr: any) {
          addLog(`❌ 计划数据解析失败: ${parseErr.message}`)
          message.error('计划数据异常, 请重试')
          setTimeout(() => {
            loading.value = false
            resuming.value = false
            resetStreamState()
          }, 2000)
        }
      },

      onError: (event: SSEErrorEvent) => {
        addLog(`❌ 恢复失败: ${event.message}`)
        message.error(event.message || '恢复生成失败')
        setTimeout(() => {
          loading.value = false
          resuming.value = false
          resetStreamState()
        }, 2000)
      }
    }
  )
}

/** 重置流式状态 */
function resetStreamState() {
  streamProgress.value = 0
  streamPreview.value = ''
  statusLogs.value = []
  interrupted.value = false
  interruptMessage.value = ''
  userFeedback.value = ''
  resuming.value = false
}

const handleSubmit = async () => {
  if (!formData.start_date || !formData.end_date) {
    message.error('请选择日期')
    return
  }

  loading.value = true
  resetStreamState()

  const requestData: TripFormData = {
    city: formData.city,
    start_date: formData.start_date.format('YYYY-MM-DD'),
    end_date: formData.end_date.format('YYYY-MM-DD'),
    travel_days: formData.travel_days,
    transportation: formData.transportation,
    accommodation: formData.accommodation,
    preferences: formData.preferences,
    free_text_input: formData.free_text_input
  }

  // 生成或复用 session_id
  const sid = formData.session_id || `sess_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`
  currentSessionId.value = sid
  // 注入到请求中
  requestData.session_id = sid

  addLog('🚀 开始规划...')
  addLog(`📎 Session: ${sid.slice(0, 20)}...`)

  // 进度算: 每个阶段占 25%
  const nodeProgress: Record<string, number> = {
    attractions: 25,
    weather: 50,
    hotels: 75,
    planner: 90,
  }

  cancelStreamFn = streamTripPlan(requestData, {
    onStatus: (event: SSEStatusEvent) => {
      addLog(event.message)
      // 更新进度
      if (event.node) {
        streamProgress.value = nodeProgress[event.node] || streamProgress.value
      }
    },

    onChunk: (event: SSEChunkEvent) => {
      streamPreview.value += event.content
      streamProgress.value = 90
      // 打字机效果: 自动滚动
      nextTick(() => {
        if (logContainer.value) {
          logContainer.value.scrollTop = logContainer.value.scrollHeight
        }
      })
    },

    onInterrupt: (event: SSEInterruptEvent) => {
      interrupted.value = true
      interruptMessage.value = event.message
      streamProgress.value = 75  // 暂停在 75% (hotels 完成, planner 等待)
      addLog('⏸️ Agent 已暂停, 等待您的确认...')
    },

    onComplete: (event: SSECompleteEvent) => {
      streamProgress.value = 100
      addLog('✅ 计划生成完成!')

      try {
        // 安全校验: 确保 data 包含必要的字段
        if (!event.data || !event.data.city || !event.data.days) {
          throw new Error('返回的计划数据不完整')
        }
        sessionStorage.setItem('tripPlan', JSON.stringify(event.data))
        message.success('旅行计划生成成功!')

        setTimeout(() => {
          loading.value = false
          resetStreamState()
          router.push('/result')
        }, 800)
      } catch (parseErr: any) {
        addLog(`❌ 计划数据解析失败: ${parseErr.message}`)
        message.error('计划数据异常, 请重试')
        setTimeout(() => {
          loading.value = false
          resetStreamState()
        }, 2000)
      }
    },

    onError: (event: SSEErrorEvent) => {
      addLog(`❌ 错误: ${event.message}`)
      message.error(event.message || '流式生成失败')

      setTimeout(() => {
        loading.value = false
        resetStreamState()
      }, 2000)
    }
  })
}
</script>

<style scoped>
.home-container {
  min-height: 100vh;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  padding: 60px 20px;
  position: relative;
  overflow: hidden;
}

/* 背景装饰 */
.bg-decoration {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  overflow: hidden;
}

.circle {
  position: absolute;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.1);
  animation: float 20s infinite ease-in-out;
}

.circle-1 {
  width: 300px;
  height: 300px;
  top: -100px;
  left: -100px;
  animation-delay: 0s;
}

.circle-2 {
  width: 200px;
  height: 200px;
  top: 50%;
  right: -50px;
  animation-delay: 5s;
}

.circle-3 {
  width: 150px;
  height: 150px;
  bottom: -50px;
  left: 30%;
  animation-delay: 10s;
}

@keyframes float {
  0%, 100% {
    transform: translateY(0) rotate(0deg);
  }
  50% {
    transform: translateY(-30px) rotate(180deg);
  }
}

/* 页面标题 */
.page-header {
  text-align: center;
  margin-bottom: 50px;
  animation: fadeInDown 0.8s ease-out;
  position: relative;
  z-index: 1;
}

.icon-wrapper {
  margin-bottom: 20px;
}

.icon {
  font-size: 80px;
  display: inline-block;
  animation: bounce 2s infinite;
}

@keyframes bounce {
  0%, 100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-20px);
  }
}

.page-title {
  font-size: 56px;
  font-weight: 800;
  color: #ffffff;
  margin-bottom: 16px;
  text-shadow: 3px 3px 6px rgba(0, 0, 0, 0.3);
  letter-spacing: 2px;
}

.page-subtitle {
  font-size: 20px;
  color: rgba(255, 255, 255, 0.95);
  margin: 0;
  font-weight: 300;
}

/* 表单卡片 */
.form-card {
  max-width: 1400px;
  margin: 0 auto;
  border-radius: 24px;
  box-shadow: 0 30px 80px rgba(0, 0, 0, 0.4);
  animation: fadeInUp 0.8s ease-out;
  position: relative;
  z-index: 1;
  backdrop-filter: blur(10px);
  background: rgba(255, 255, 255, 0.98) !important;
}

/* 表单分区 */
.form-section {
  margin-bottom: 32px;
  padding: 24px;
  background: linear-gradient(135deg, #f5f7fa 0%, #ffffff 100%);
  border-radius: 16px;
  border: 1px solid #e8e8e8;
  transition: all 0.3s ease;
}

.form-section:hover {
  box-shadow: 0 8px 24px rgba(102, 126, 234, 0.15);
  transform: translateY(-2px);
}

.section-header {
  display: flex;
  align-items: center;
  margin-bottom: 20px;
  padding-bottom: 12px;
  border-bottom: 2px solid #667eea;
}

.section-icon {
  font-size: 24px;
  margin-right: 12px;
}

.section-title {
  font-size: 18px;
  font-weight: 600;
  color: #333;
}

/* 表单标签 */
.form-label {
  font-size: 15px;
  font-weight: 500;
  color: #555;
}

/* 自定义输入框 */

/* 自定义选择框 */

/* 天数显示 - 紧凑版 */
.days-display-compact {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 40px;
  padding: 8px 16px;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  border-radius: 12px;
  color: white;
}

.days-display-compact .days-value {
  font-size: 24px;
  font-weight: 700;
  margin-right: 4px;
}

.days-display-compact .days-unit {
  font-size: 14px;
}

/* 偏好标签 */
.preference-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.custom-checkbox-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

/* 自定义文本域 */
.custom-textarea :deep(input) {
  border-radius: 12px;
  border: 2px solid #e8e8e8;
  transition: all 0.3s ease;
}

.custom-textarea :deep(input:hover) {
  border-color: #667eea;
}

.custom-textarea :deep(input:focus) {
  border-color: #667eea;
  box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
}

/* 提交按钮 */
.submit-button {
  height: 56px;
  border-radius: 28px;
  font-size: 18px;
  font-weight: 600;
  background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
  border: none;
  box-shadow: 0 8px 24px rgba(102, 126, 234, 0.4);
  transition: all 0.3s ease;
}

.submit-button:hover {
  transform: translateY(-2px);
  box-shadow: 0 12px 32px rgba(102, 126, 234, 0.5);
}

.submit-button:active {
  transform: translateY(0);
}

.button-icon {
  margin-right: 8px;
  font-size: 20px;
}

/* 加载容器 */

/* 流式面板 */
.stream-panel {
  margin-top: 24px;
  padding: 24px;
  background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
  border-radius: 16px;
  border: 1px solid #333;
  animation: fadeInUp 0.5s ease-out;
}

.stream-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
  padding-bottom: 12px;
  border-bottom: 1px solid rgba(102, 126, 234, 0.3);
}

.stream-title {
  color: #00d4ff;
  font-size: 16px;
  font-weight: 600;
  animation: pulse 1.5s infinite;
}

/* 状态日志 (终端风格) */
.stream-log {
  max-height: 240px;
  overflow-y: auto;
  padding: 12px;
  background: rgba(0, 0, 0, 0.3);
  border-radius: 8px;
  font-family: 'Consolas', 'Courier New', monospace;
  font-size: 13px;
  margin-bottom: 16px;
  scroll-behavior: smooth;
}

.stream-log::-webkit-scrollbar {
  width: 4px;
}

.stream-log::-webkit-scrollbar-thumb {
  background: rgba(102, 126, 234, 0.4);
  border-radius: 4px;
}

.log-entry {
  display: flex;
  gap: 12px;
  padding: 4px 0;
  color: #aaa;
  transition: all 0.3s ease;
}

.log-new {
  color: #00d4ff;
  font-weight: 500;
}

.log-time {
  color: #666;
  flex-shrink: 0;
  min-width: 64px;
}

.log-msg {
  flex: 1;
  word-break: break-all;
}

/* Planner 打字机预览 */
.stream-preview {
  padding: 16px;
  background: rgba(255, 255, 255, 0.05);
  border-radius: 8px;
  border: 1px solid rgba(102, 126, 234, 0.2);
  margin-bottom: 16px;
  max-height: 200px;
  overflow-y: auto;
}

.preview-label {
  color: #764ba2;
  font-size: 12px;
  font-weight: 600;
  margin-bottom: 8px;
  text-transform: uppercase;
}

.preview-content {
  color: #ccc;
  font-size: 13px;
  font-family: 'Consolas', monospace;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.6;
}

/* Human-in-the-loop 中断确认面板 */
.interrupt-panel {
  padding: 20px;
  background: linear-gradient(135deg, rgba(255, 193, 7, 0.1), rgba(255, 152, 0, 0.1));
  border: 2px solid #ff9800;
  border-radius: 12px;
  margin-bottom: 16px;
  animation: fadeInUp 0.4s ease-out;
}

.interrupt-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  font-weight: 600;
  color: #ff9800;
  margin-bottom: 12px;
}

.interrupt-icon {
  font-size: 24px;
  animation: pulse 1.5s infinite;
}

.interrupt-body {
  margin-bottom: 16px;
}

.interrupt-message {
  color: #ccc;
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  margin-bottom: 12px;
  padding: 12px;
  background: rgba(0, 0, 0, 0.2);
  border-radius: 8px;
}

.interrupt-input :deep(input) {
  background: rgba(0, 0, 0, 0.3);
  border-color: rgba(255, 152, 0, 0.3);
  color: #fff;
}

.interrupt-input :deep(input:focus) {
  border-color: #ff9800;
  box-shadow: 0 0 0 3px rgba(255, 152, 0, 0.1);
}

.interrupt-actions {
  display: flex;
  gap: 12px;
}

/* 进度指示器 */
.stream-progress {
  display: flex;
  align-items: center;
  gap: 12px;
}

.progress-bar {
  flex: 1;
  height: 6px;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 3px;
  overflow: hidden;
}

.progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #667eea, #764ba2);
  border-radius: 3px;
  transition: width 0.3s ease;
}

.progress-text {
  color: #888;
  font-size: 12px;
  min-width: 36px;
}

/* 动画 */
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

/* 动画 */
@keyframes fadeInDown {
  from {
    opacity: 0;
    transform: translateY(-30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes fadeInUp {
  from {
    opacity: 0;
    transform: translateY(30px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>

