<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'

type Tone = 'danger' | 'warning' | 'success' | 'info'

const props = defineProps<{
  label: string
  icon: InstanceType<typeof AppIcon>['$props']['name']
  value: number | null | undefined
  unit?: string
  min: number
  max: number
  digits?: number
  /** Marked on the gauge as a tick (e.g. gas alarm threshold). */
  threshold?: number | null
  tone?: Tone
  hint?: string
  /** Replaces the number and the gauge (e.g. "Sáng"/"Tối" for a digital light sensor). */
  display?: string
  dimmed?: boolean
  /** Recent values for the sparkline, oldest first. */
  spark?: (number | null)[]
}>()

// 240° gauge, opening at the bottom.
const R = 42
const C = 2 * Math.PI * R
const SWEEP = 240 / 360
const arcLen = C * SWEEP

const frac = (v: number) => Math.min(1, Math.max(0, (v - props.min) / (props.max - props.min)))
const has = computed(() => props.value !== null && props.value !== undefined && !Number.isNaN(props.value))
const fill = computed(() => (has.value && !props.display ? frac(props.value as number) * arcLen : 0))
const text = computed(() => (props.display ?? (has.value ? (props.value as number).toFixed(props.digits ?? 1) : '--')))

/** Threshold tick position on the arc (angle measured clockwise from the gauge start). */
const tick = computed(() => {
  if (props.threshold === null || props.threshold === undefined) return null
  const startDeg = 150 // gauge starts at 150° (bottom-left) and sweeps clockwise
  const a = ((startDeg + frac(props.threshold) * 240) * Math.PI) / 180
  return {
    x1: 50 + (R - 7) * Math.cos(a),
    y1: 50 + (R - 7) * Math.sin(a),
    x2: 50 + (R + 7) * Math.cos(a),
    y2: 50 + (R + 7) * Math.sin(a),
  }
})

const SW = 120
const SH = 30
const sparkPath = computed(() => {
  const vals = (props.spark ?? []).filter((v): v is number => v !== null)
  if (vals.length < 2) return null
  let lo = Math.min(...vals)
  let hi = Math.max(...vals)
  if (hi - lo < 1e-9) {
    lo -= 1
    hi += 1
  }
  const pts = vals.map((v, i) => [(i / (vals.length - 1)) * SW, SH - 2 - ((v - lo) / (hi - lo)) * (SH - 4)])
  const line = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join('')
  const d = props.digits ?? 1
  return {
    line,
    area: `${line}L${SW},${SH}L0,${SH}Z`,
    summary: `10 phút gần nhất: thấp nhất ${Math.min(...vals).toFixed(d)}, cao nhất ${Math.max(...vals).toFixed(d)}`,
  }
})
</script>

<template>
  <article class="tile card" :class="[tone && `is-${tone}`, { dimmed }]">
    <header class="head">
      <span class="icon-chip"><AppIcon :name="icon" :size="18" /></span>
      <span class="label">{{ label }}</span>
    </header>

    <div class="gauge">
      <svg viewBox="0 0 100 100" aria-hidden="true">
        <circle
          class="track"
          cx="50"
          cy="50"
          :r="R"
          :stroke-dasharray="`${arcLen} ${C}`"
          transform="rotate(150 50 50)"
        />
        <circle
          class="fill"
          cx="50"
          cy="50"
          :r="R"
          :stroke-dasharray="`${fill} ${C}`"
          transform="rotate(150 50 50)"
        />
        <line v-if="tick" class="tick" v-bind="tick" />
      </svg>
      <div class="readout">
        <span class="value mono">{{ text }}</span>
        <span v-if="unit && has && !display" class="unit">{{ unit }}</span>
      </div>
      <template v-if="!display">
        <span class="range mono">{{ min }}</span>
        <span class="range mono right">{{ max }}</span>
      </template>
    </div>

    <svg v-if="sparkPath" class="spark" :viewBox="`0 0 ${SW} ${SH}`" preserveAspectRatio="none" role="img" :aria-label="sparkPath.summary">
      <title>{{ sparkPath.summary }}</title>
      <path class="spark-area" :d="sparkPath.area" />
      <path class="spark-line" :d="sparkPath.line" vector-effect="non-scaling-stroke" />
    </svg>
    <div v-else class="spark placeholder" />

    <footer class="hint small">{{ hint ?? ' ' }}</footer>
  </article>
</template>

<style scoped>
.tile {
  --c: var(--primary);
  container-type: inline-size;
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
  overflow: hidden;
  transition:
    border-color 0.2s,
    box-shadow 0.2s,
    opacity 0.2s;
}
.tile:hover {
  border-color: var(--border-strong);
}
.is-danger {
  --c: var(--danger);
  border-color: color-mix(in srgb, var(--danger) 55%, transparent);
  box-shadow:
    var(--shadow),
    0 0 28px -8px var(--danger);
}
.is-warning {
  --c: var(--warning);
  border-color: color-mix(in srgb, var(--warning) 40%, transparent);
}
.is-info {
  --c: var(--info);
}
.is-success {
  --c: var(--success);
}
.head {
  display: flex;
  align-items: center;
  gap: 0.6rem;
}
.head .icon-chip {
  color: var(--c);
  background: color-mix(in srgb, var(--c) 13%, transparent);
}
.label {
  font-weight: 650;
  color: var(--muted);
}

.gauge {
  position: relative;
  width: 100%;
  max-width: 170px;
  margin: 0.2rem auto -0.6rem;
  aspect-ratio: 1;
}
.gauge svg {
  width: 100%;
  height: 100%;
  overflow: visible;
}
.track,
.fill {
  fill: none;
  stroke-width: 7;
  stroke-linecap: round;
}
.track {
  stroke: var(--surface-3);
}
.fill {
  stroke: var(--c);
  filter: drop-shadow(0 0 4px color-mix(in srgb, var(--c) 60%, transparent));
  transition: stroke-dasharray 0.6s cubic-bezier(0.2, 0.8, 0.2, 1);
}
.tick {
  stroke: var(--text);
  stroke-width: 2;
  stroke-linecap: round;
  opacity: 0.7;
}
.readout {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: baseline;
  justify-content: center;
  padding-top: 38%;
  gap: 0.15rem;
}
.value {
  font-size: 1.9rem;
  font-weight: 700;
  letter-spacing: -0.03em;
}
.unit {
  font-weight: 600;
  color: var(--muted);
}
.range {
  position: absolute;
  bottom: 14%;
  left: 12%;
  font-size: 0.68rem;
  color: var(--faint);
}
.range.right {
  left: auto;
  right: 12%;
}

.spark {
  width: 100%;
  height: 30px;
  display: block;
}
.spark-line {
  fill: none;
  stroke: var(--c);
  stroke-width: 1.75;
  stroke-linejoin: round;
}
.spark-area {
  fill: color-mix(in srgb, var(--c) 12%, transparent);
}
.placeholder {
  border-bottom: 1px dashed var(--border-strong);
  height: 16px;
  margin-bottom: 14px;
}
.hint {
  color: var(--muted);
  min-height: 1.3em;
}
.is-danger .hint,
.is-warning .hint {
  color: var(--c);
  font-weight: 650;
}
@container (max-width: 200px) {
  .gauge {
    max-width: 140px;
  }
  .value {
    font-size: 1.5rem;
  }
  .label {
    font-size: 0.88rem;
  }
}
.dimmed {
  opacity: 0.5;
  filter: saturate(0.4);
}
</style>
