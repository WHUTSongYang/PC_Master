<script setup lang="ts">
import BuildCard from './BuildCard.vue'
import type { ChatMessage as ChatMessageType } from '../api/client'

const props = defineProps<{
  message: ChatMessageType
  onCopy?: (text: string) => void
}>()

const emit = defineEmits<{
  regenerate: []
}>()

function handleCopy() {
  if (props.message.content && props.onCopy) {
    props.onCopy(props.message.content)
  }
}
</script>

<template>
  <div :class="['msg-row', message.role]">
    <!-- 头像 -->
    <div v-if="message.role === 'assistant'" class="avatar bot">
      <svg fill="none" stroke="currentColor" stroke-width="1.5" viewBox="0 0 24 24"><path d="M9.75 3.104v5.714a2.25 2.25 0 01-.659 1.591L5 14.5M9.75 3.104c-.251.023-.501.05-.75.082m.75-.082a24.301 24.301 0 014.5 0m0 0v5.714c0 .597.237 1.17.659 1.591L19.8 14.5M14.25 3.104c.251.023.501.05.75.082M19.8 14.5l-1.862 1.862a2.25 2.25 0 01-1.591.659H6.653a2.25 2.25 0 01-1.591-.659L3.2 14.5M19.8 14.5H3.2"/></svg>
    </div>

    <!-- 消息体 -->
    <div class="bubble-wrapper">
      <div :class="['bubble', message.role]">
        <!-- thinking -->
        <div v-if="message.thinking" class="typing-indicator">
          <span></span><span></span><span></span>
        </div>

        <template v-else>
          <!-- 配置单 -->
          <BuildCard
            v-if="message.build?.length"
            :build="message.build"
            :price-report="message.price_report"
            :compatibility-report="message.compatibility_report"
          />
          <!-- 文本内容 -->
          <div v-if="message.content && !message.thinking" class="msg-text">{{ message.content }}</div>
        </template>
      </div>

      <!-- AI 消息操作按钮 -->
      <div v-if="message.role === 'assistant' && !message.thinking && message.content" class="msg-actions">
        <button class="action-btn" title="复制" @click="handleCopy">
          <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg>
        </button>
        <button class="action-btn" title="重新生成" @click="emit('regenerate')">
          <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
        </button>
      </div>
    </div>

    <!-- 用户头像 -->
    <div v-if="message.role === 'user'" class="avatar user">你</div>
  </div>
</template>