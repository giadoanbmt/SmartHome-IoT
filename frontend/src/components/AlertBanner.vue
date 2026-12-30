<script setup lang="ts">
import AppIcon from './AppIcon.vue'

defineProps<{ tone: 'danger' | 'warning' | 'info'; title: string; text?: string }>()
</script>

<template>
  <div class="banner" :class="`b-${tone}`" :role="tone === 'danger' ? 'alert' : 'status'">
    <span class="sign"><AppIcon :name="tone === 'info' ? 'activity' : 'alert'" :size="22" /></span>
    <div class="body">
      <strong>{{ title }}</strong>
      <div v-if="text" class="small">{{ text }}</div>
    </div>
    <div class="actions"><slot /></div>
  </div>
</template>

<style scoped>
.banner {
  --c: var(--info);
  display: flex;
  align-items: center;
  gap: 0.9rem;
  padding: 0.85rem 1rem;
  border-radius: var(--radius);
  border: 1px solid color-mix(in srgb, var(--c) 45%, transparent);
  background: linear-gradient(90deg, color-mix(in srgb, var(--c) 16%, transparent), var(--surface) 70%);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}
.b-danger {
  --c: var(--danger);
  box-shadow: 0 0 32px -10px var(--danger);
}
.b-danger .sign {
  animation: blink 1.2s ease-in-out infinite;
}
.b-warning {
  --c: var(--warning);
}
.sign {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: color-mix(in srgb, var(--c) 18%, transparent);
  color: var(--c);
  flex: none;
}
.body {
  flex: 1;
  color: var(--text);
}
.body strong {
  color: var(--c);
}
.body .small {
  color: var(--muted);
}
.actions {
  display: flex;
  gap: 0.5rem;
}
@media (max-width: 560px) {
  .banner {
    flex-wrap: wrap;
  }
  .actions {
    width: 100%;
  }
}
</style>
