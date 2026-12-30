<script setup lang="ts">
import type { Alert } from '@/api/types'
import { fmtAgo, fmtTime } from '@/utils/format'
import { ALERT_KIND_LABEL, ALERT_STATUS_LABEL, SEVERITY_INFO } from '@/utils/messages'

defineProps<{ alert: Alert; canAck?: boolean; busy?: boolean }>()
defineEmits<{ ack: [id: number] }>()
</script>

<template>
  <article class="item" :class="[`sev-${alert.severity}`, { resolved: alert.status === 'resolved' }]">
    <div class="row">
      <span class="badge" :class="`tone-${SEVERITY_INFO[alert.severity].tone}`">
        {{ SEVERITY_INFO[alert.severity].label }}
      </span>
      <strong>{{ ALERT_KIND_LABEL[alert.kind] }}</strong>
      <span class="spacer" />
      <span class="small muted">{{ ALERT_STATUS_LABEL[alert.status] }}</span>
    </div>
    <p class="msg">{{ alert.message }}</p>
    <div class="row small muted">
      <time :datetime="alert.started_at" :title="fmtTime(alert.started_at)">Bắt đầu {{ fmtAgo(alert.started_at) }}</time>
      <span v-if="alert.acknowledged_at">
        · Xác nhận bởi {{ alert.acknowledged_by ?? '?' }} lúc {{ fmtTime(alert.acknowledged_at) }}
      </span>
      <span v-if="alert.resolved_at">· Kết thúc {{ fmtTime(alert.resolved_at) }}</span>
      <span v-if="alert.notified">· Đã gửi Telegram</span>
      <span class="spacer" />
      <button
        v-if="canAck && alert.status === 'active'"
        class="btn"
        type="button"
        :disabled="busy"
        @click="$emit('ack', alert.id)"
      >
        Xác nhận đã xem
      </button>
    </div>
  </article>
</template>

<style scoped>
.item {
  padding: 0.8rem 1rem;
  border: 1px solid var(--border);
  border-left: 4px solid var(--info);
  border-radius: 10px;
  background: var(--surface);
}
.sev-critical {
  border-left-color: var(--danger);
}
.sev-warning {
  border-left-color: var(--warning);
}
.resolved {
  opacity: 0.7;
}
.msg {
  margin: 0.35rem 0;
}
</style>
