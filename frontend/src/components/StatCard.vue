<script setup lang="ts">
import AppIcon from './AppIcon.vue'

defineProps<{
  label: string
  value: string
  unit?: string
  icon: InstanceType<typeof AppIcon>['$props']['name']
  hint?: string
  tone?: 'danger' | 'warning' | 'success' | 'info'
  dimmed?: boolean
}>()
</script>

<template>
  <div class="card stat" :class="[tone && `stat-${tone}`, { dimmed }]">
    <div class="row head">
      <span class="icon" :class="tone && `tone-${tone}`"><AppIcon :name="icon" /></span>
      <span class="label">{{ label }}</span>
    </div>
    <div class="value">
      {{ value }}<span v-if="unit && value !== '--'" class="unit">{{ unit }}</span>
    </div>
    <div v-if="hint" class="hint small" :class="tone ? `text-${tone}` : 'muted'">{{ hint }}</div>
  </div>
</template>

<style scoped>
.stat {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}
.head {
  gap: 0.5rem;
}
.icon {
  display: inline-flex;
  padding: 0.35rem;
  border-radius: 8px;
  background: var(--surface-2);
  color: var(--muted);
}
.label {
  font-weight: 600;
  color: var(--muted);
}
.value {
  font-size: 2rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.unit {
  font-size: 1rem;
  font-weight: 600;
  color: var(--muted);
  margin-left: 0.2rem;
}
.stat-danger {
  border-color: var(--danger);
}
.text-danger {
  color: var(--danger);
  font-weight: 600;
}
.text-warning {
  color: var(--warning);
  font-weight: 600;
}
.text-success {
  color: var(--success);
}
.text-info {
  color: var(--info);
}
.dimmed {
  opacity: 0.55;
}
</style>
