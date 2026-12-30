<script setup lang="ts">
import type { DeviceEvent } from '@/api/types'
import { fmtAgo, fmtNumber, fmtTime } from '@/utils/format'
import { EVENT_INFO } from '@/utils/messages'

defineProps<{ events: DeviceEvent[] }>()

function valueText(ev: DeviceEvent): string {
  if (ev.value === null) return ''
  if (ev.type.startsWith('gas')) return `gas ${fmtNumber(ev.value, 0)}`
  if (ev.type.startsWith('presence')) return `${fmtNumber(ev.value)} cm`
  return fmtNumber(ev.value)
}
</script>

<template>
  <p v-if="!events.length" class="muted">Chưa có sự kiện nào.</p>
  <ol v-else class="timeline">
    <li v-for="ev in events" :key="ev.id" :class="`t-${EVENT_INFO[ev.type].tone}`">
      <span class="dot" aria-hidden="true" />
      <div class="body">
        <div class="line">
          <strong>{{ EVENT_INFO[ev.type].label }}</strong>
          <time class="small muted" :datetime="ev.ts" :title="fmtTime(ev.ts)">{{ fmtAgo(ev.ts) }}</time>
        </div>
        <span v-if="valueText(ev) || ev.detail" class="small muted mono">
          {{ valueText(ev) }}<template v-if="ev.detail">{{ valueText(ev) ? ' · ' : '' }}{{ ev.detail }}</template>
        </span>
      </div>
    </li>
  </ol>
</template>

<style scoped>
.timeline {
  --c: var(--info);
  list-style: none;
  margin: 0;
  padding: 0;
  position: relative;
}
.timeline li {
  --c: var(--info);
  position: relative;
  display: flex;
  gap: 0.85rem;
  padding: 0 0 0.85rem;
}
.timeline li::before {
  content: '';
  position: absolute;
  left: 5px;
  top: 16px;
  bottom: 0;
  width: 2px;
  background: var(--border);
}
.timeline li:last-child::before {
  display: none;
}
.t-success {
  --c: var(--success) !important;
}
.t-danger {
  --c: var(--danger) !important;
}
.t-warning {
  --c: var(--warning) !important;
}
.dot {
  flex: none;
  width: 12px;
  height: 12px;
  margin-top: 5px;
  border-radius: 50%;
  background: var(--c);
  box-shadow:
    0 0 0 3px color-mix(in srgb, var(--c) 20%, transparent),
    0 0 10px var(--c);
}
.body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.line {
  display: flex;
  align-items: baseline;
  gap: 0.6rem;
}
.line strong {
  flex: 1;
  font-size: 0.92rem;
  font-weight: 650;
}
.line time {
  white-space: nowrap;
}
</style>
