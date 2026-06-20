<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import ChatMessage from './components/ChatMessage.vue'
import BuildCard from './components/BuildCard.vue'
import type { ChatMessage as ChatMessageType, SSEEvent, HardwarePart, PriceReport, CompatibilityReport } from './api/client'
import { sendChatMessage, startChat } from './api/client'

interface Session {
  id: string
  title: string
  messages: ChatMessageType[]
  build?: HardwarePart[]
  priceReport?: PriceReport
  compatReport?: CompatibilityReport
}

const sessions = reactive<Session[]>([])
const currentId = ref('')
const sidebarOpen = ref(true)
const isDark = ref(window.matchMedia('(prefers-color-scheme: dark)').matches)
const inputText = ref('')
const isLoading = ref(false)
const errorMessage = ref('')
const chatContainer = ref<HTMLElement | null>(null)

// ─── 主题 ──────────────────────────────────────────────────────────────────
onMounted(() => {
  applyTheme()
  createNewSession()
})

function toggleTheme() {
  isDark.value = !isDark.value
  applyTheme()
}

function applyTheme() {
  document.documentElement.classList.toggle('dark', isDark.value)
}

// ─── 侧边栏 ────────────────────────────────────────────────────────────────
function toggleSidebar() {
  sidebarOpen.value = !sidebarOpen.value
}

// ─── 会话管理 ──────────────────────────────────────────────────────────────
function currentSession(): Session | undefined {
  return sessions.find(s => s.id === currentId.value)
}

async function createNewSession() {
  try {
    const resp = await startChat()
    const s: Session = {
      id: resp.session_id,
      title: '新对话',
      messages: [{
        role: 'assistant',
        content: '你好！我是智能电脑助手。\n请告诉我你的装机需求，比如预算、用途、品牌偏好等。',
      }],
    }
    sessions.unshift(s)
    currentId.value = s.id
    await scrollToBottom()
  } catch (e) {
    errorMessage.value = `无法创建会话：${errStr(e)}`
  }
}

async function switchSession(id: string) {
  currentId.value = id
  await scrollToBottom()
}

function deleteSession(id: string) {
  const idx = sessions.findIndex(s => s.id === id)
  if (idx < 0) return
  sessions.splice(idx, 1)
  if (currentId.value === id) {
    if (sessions.length === 0) {
      createNewSession()
    } else {
      currentId.value = sessions[0].id
    }
  }
}

// ─── 发送消息 ──────────────────────────────────────────────────────────────
async function sendMessage() {
  const text = inputText.value.trim()
  const session = currentSession()
  if (!text || !session || isLoading.value) return

  inputText.value = ''
  isLoading.value = true
  errorMessage.value = ''

  // 用首条用户消息更新标题
  if (session.messages.length <= 1) {
    session.title = text.slice(0, 20) + (text.length > 20 ? '…' : '')
  }

  session.messages.push({ role: 'user', content: text })
  await scrollToBottom()

  try {
    for await (const event of sendChatMessage(session.id, text)) {
      handleEvent(event, session)
      await scrollToBottom()
    }
  } catch (e) {
    errorMessage.value = errStr(e)
  } finally {
    isLoading.value = false
    session.messages = session.messages.filter(m => !m.thinking)
    await scrollToBottom()
  }
}

function handleEvent(event: SSEEvent, session: Session) {
  switch (event.type) {
    case 'thinking':
      const ti = session.messages.findIndex(m => m.thinking)
      const tm: ChatMessageType = {
        role: 'assistant',
        content: event.content ?? '',
        thinking: true,
      }
      if (ti >= 0) session.messages[ti] = tm
      else session.messages.push(tm)
      break

    case 'message':
      session.messages = session.messages.filter(m => !m.thinking)
      session.messages.push({ role: 'assistant', content: event.content ?? '' })
      break

    case 'build':
      // 将 build 数据附加到最后一条 assistant 消息
      const last = [...session.messages].reverse().find(m => m.role === 'assistant' && !m.thinking)
      if (last) {
        last.build = event.data ?? []
        last.price_report = event.price_report
        last.compatibility_report = event.compatibility_report
      }
      break

    case 'done':
      break
  }
}

async function scrollToBottom() {
  await nextTick()
  chatContainer.value?.scrollTo({ top: chatContainer.value.scrollHeight, behavior: 'smooth' })
}

function errStr(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    sendMessage()
  }
}

function copyToClipboard(text: string) {
  navigator.clipboard.writeText(text).catch(() => {})
}
</script>

<template>
  <div class="shell">
    <!-- ─── 左侧会话栏 ─── -->
    <aside :class="['sidebar', { collapsed: !sidebarOpen }]">
      <div class="sidebar-inner">
        <button class="new-btn" @click="createNewSession">
          <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M12 4v16m8-8H4"/></svg>
          新建对话
        </button>
        <div class="session-list">
          <div
            v-for="s in sessions" :key="s.id"
            :class="['session-item', { active: s.id === currentId }]"
            @click="switchSession(s.id)"
          >
            <svg class="w-4 h-4 shrink-0 session-icon" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.949-5.745A9.863 9.863 0 013 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"/></svg>
            <span class="truncate flex-1">{{ s.title }}</span>
            <button class="del-btn" @click.stop="deleteSession(s.id)">
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M6 18L18 6M6 6l12 12"/></svg>
            </button>
          </div>
        </div>
        <div class="sidebar-foot">
          <button class="collapse-btn" @click="toggleSidebar">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M11 19l-7-7 7-7m8 14l-7-7 7-7"/></svg>
            收起侧栏
          </button>
          <button class="theme-btn" @click="toggleTheme" title="切换主题">
            <svg v-if="!isDark" class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/></svg>
            <svg v-else class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M21 12.79A9 9 0 1111.21 3 7 7 0 0021 12.79z"/></svg>
          </button>
        </div>
      </div>
    </aside>

    <!-- ─── 折叠态展开按钮 ─── -->
    <button v-if="!sidebarOpen" class="expand-btn" @click="toggleSidebar">
      <svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M13 5l7 7-7 7M5 5l7 7-7 7"/></svg>
    </button>

    <!-- ─── 右侧对话区 ─── -->
    <main class="chat-main">
      <header class="chat-header">
        <h1 class="header-title">{{ currentSession()?.title ?? '智能电脑助手' }}</h1>
        <span class="header-tag">多轮对话 · 智能装机</span>
      </header>

      <div ref="chatContainer" class="msg-area">
        <div class="msg-center">
          <!-- 空态 -->
          <div v-if="!currentSession()?.messages.length" class="empty-state">
            <div class="empty-icon">
              <svg fill="none" stroke="currentColor" stroke-width="1.5" viewBox="0 0 24 24"><path d="M9.75 3.104v5.714a2.25 2.25 0 01-.659 1.591L5 14.5M9.75 3.104c-.251.023-.501.05-.75.082m.75-.082a24.301 24.301 0 014.5 0m0 0v5.714c0 .597.237 1.17.659 1.591L19.8 14.5M14.25 3.104c.251.023.501.05.75.082M19.8 14.5l-1.862 1.862a2.25 2.25 0 01-1.591.659H6.653a2.25 2.25 0 01-1.591-.659L3.2 14.5M19.8 14.5H3.2"/></svg>
            </div>
            <p class="empty-text">开始对话，告诉我你的装机需求</p>
            <p class="empty-sub">如「6000预算打游戏」「8000剪辑设计」</p>
          </div>

          <!-- 消息列表 -->
          <ChatMessage v-for="(msg, i) in currentSession()?.messages ?? []" :key="i" :message="msg" :on-copy="copyToClipboard" />

          <div v-if="errorMessage" class="error-notice">{{ errorMessage }}</div>
        </div>
      </div>

      <!-- ─── 底部输入框 ─── -->
      <div class="input-bar">
        <textarea
          v-model="inputText"
          :disabled="isLoading"
          placeholder="输入你的装机需求…"
          rows="1"
          @keydown="handleKeydown"
          @input="($event.target as HTMLTextAreaElement).style.height='auto';($event.target as HTMLTextAreaElement).style.height=Math.min(($event.target as HTMLTextAreaElement).scrollHeight,120)+'px'"
        />
        <button :disabled="isLoading || !inputText.trim()" @click="sendMessage" class="send-btn">
          <svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M5 12h14M12 5l7 7-7 7"/></svg>
        </button>
      </div>
      <p class="input-hint">Enter 发送 · Shift+Enter 换行</p>
    </main>
  </div>
</template>