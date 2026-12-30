<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

export interface ChartPoint {
  t: number // epoch ms
  v: number | null
}

const props = defineProps<{
  title: string
  unit: string
  points: ChartPoint[]
  from: number
  to: number
  /** Bucket size in ms: consecutive points further apart than 1.5 steps are drawn as a gap. */
  stepMs: number
  digits?: number
  threshold?: { value: number; label: string } | null
  /** Optional fixed y-domain (e.g. 0–100 for percentages). */
  yMin?: number
  yMax?: number
}>()

const H = 200
const M = { top: 12, right: 16, bottom: 26, left: 44 }
const box = ref<HTMLDivElement | null>(null)
const width = ref(640)
let ro: ResizeObserver | null = null
onMounted(() => {
  ro = new ResizeObserver(([e]) => (width.value = Math.max(280, Math.round(e.contentRect.width))))
  if (box.value) ro.observe(box.value)
})
onBeforeUnmount(() => ro?.disconnect())

const digits = computed(() => props.digits ?? 1)
const valid = computed(() => props.points.filter((p): p is { t: number; v: number } => p.v !== null))

/** "Nice" y-domain and ticks that include the threshold so the reference line is always visible. */
const yScale = computed(() => {
  const vals = valid.value.map((p) => p.v)
  if (props.threshold) vals.push(props.threshold.value)
  let lo = props.yMin ?? (vals.length ? Math.min(...vals) : 0)
  let hi = props.yMax ?? (vals.length ? Math.max(...vals) : 1)
  if (hi - lo < 1e-9) {
    lo -= 1
    hi += 1
  }
  const raw = (hi - lo) / 4
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  if (props.yMin === undefined) lo = Math.floor(lo / step) * step
  if (props.yMax === undefined) hi = Math.ceil(hi / step) * step
  const ticks: number[] = []
  for (let v = lo; v <= hi + step / 1000; v += step) ticks.push(Number(v.toFixed(6)))
  return { lo, hi, ticks }
})

const plotW = computed(() => width.value - M.left - M.right)
const plotH = H - M.top - M.bottom
const x = (t: number) => M.left + ((t - props.from) / (props.to - props.from)) * plotW.value
const y = (v: number) => M.top + (1 - (v - yScale.value.lo) / (yScale.value.hi - yScale.value.lo)) * plotH

const path = computed(() => {
  let d = ''
  let prev: number | null = null
  for (const p of valid.value) {
    const gap = prev === null || p.t - prev > props.stepMs * 1.5
    d += `${gap ? 'M' : 'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`
    prev = p.t
  }
  return d
})
/** Isolated points (no neighbour within a step) are invisible as a path: draw them as dots. */
const lonely = computed(() =>
  valid.value.filter((p, i, a) => {
    const near = (q?: { t: number }) => q !== undefined && Math.abs(q.t - p.t) <= props.stepMs * 1.5
    return !near(a[i - 1]) && !near(a[i + 1])
  }),
)

const xTicks = computed(() => {
  const span = props.to - props.from
  const n = Math.max(2, Math.min(6, Math.floor(plotW.value / 110)))
  const long = span > 36 * 3600_000
  return Array.from({ length: n + 1 }, (_, i) => {
    const t = props.from + (span * i) / n
    const d = new Date(t)
    const label = long
      ? d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' }) +
        ' ' +
        d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })
      : d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })
    return { t, label, anchor: i === 0 ? 'start' : i === n ? 'end' : 'middle' }
  })
})

const fmt = (v: number) => v.toFixed(digits.value)
const fmtWhen = (t: number) =>
  new Date(t).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' })

// ---- hover: crosshair snaps to the nearest point in x ----
const hover = ref<{ t: number; v: number } | null>(null)
function onMove(ev: PointerEvent) {
  const svg = ev.currentTarget as SVGSVGElement
  const px = ev.clientX - svg.getBoundingClientRect().left
  const t = props.from + ((px - M.left) / plotW.value) * (props.to - props.from)
  let best: { t: number; v: number } | null = null
  for (const p of valid.value) if (!best || Math.abs(p.t - t) < Math.abs(best.t - t)) best = p
  hover.value = best
}
const tip = computed(() => {
  if (!hover.value) return null
  const left = x(hover.value.t)
  return { left, flip: left > width.value - 150, top: y(hover.value.v) }
})

const latest = computed(() => valid.value.at(-1) ?? null)
</script>

<template>
  <figure class="card chart">
    <figcaption class="row">
      <strong>{{ title }}</strong>
      <span class="spacer" />
      <span v-if="latest" class="small muted">Mới nhất: {{ fmt(latest.v) }} {{ unit }}</span>
    </figcaption>

    <div ref="box" class="plot">
      <p v-if="!valid.length" class="empty muted small">Không có dữ liệu trong khoảng thời gian này.</p>
      <svg
        v-else
        :width="width"
        :height="H"
        role="img"
        :aria-label="`${title}, ${valid.length} điểm dữ liệu`"
        @pointermove="onMove"
        @pointerleave="hover = null"
      >
        <g class="grid">
          <line v-for="v in yScale.ticks" :key="v" :x1="M.left" :x2="width - M.right" :y1="y(v)" :y2="y(v)" />
        </g>
        <g class="axis">
          <text v-for="v in yScale.ticks" :key="`y${v}`" :x="M.left - 6" :y="y(v) + 4" text-anchor="end">
            {{ v.toLocaleString('vi-VN') }}
          </text>
          <text v-for="tk in xTicks" :key="tk.t" :x="x(tk.t)" :y="H - 6" :text-anchor="tk.anchor">{{ tk.label }}</text>
        </g>
        <g v-if="threshold" class="threshold">
          <line :x1="M.left" :x2="width - M.right" :y1="y(threshold.value)" :y2="y(threshold.value)" />
          <!-- label above the line, or below it when the line sits at the top of the plot -->
          <text
            :x="width - M.right"
            :y="y(threshold.value) - M.top < 14 ? y(threshold.value) + 14 : y(threshold.value) - 5"
            text-anchor="end"
          >
            {{ threshold.label }}
          </text>
        </g>
        <path class="line" :d="path" />
        <circle v-for="p in lonely" :key="p.t" class="dot" :cx="x(p.t)" :cy="y(p.v)" r="3" />
        <g v-if="hover && tip">
          <line class="cross" :x1="tip.left" :x2="tip.left" :y1="M.top" :y2="M.top + plotH" />
          <circle class="hover-dot" :cx="tip.left" :cy="tip.top" r="4.5" />
        </g>
      </svg>
      <div
        v-if="hover && tip"
        class="tooltip small"
        :style="{ left: `${tip.left}px`, transform: tip.flip ? 'translateX(calc(-100% - 10px))' : 'translateX(10px)' }"
      >
        <div class="muted">{{ fmtWhen(hover.t) }}</div>
        <strong>{{ fmt(hover.v) }} {{ unit }}</strong>
      </div>
    </div>

    <details v-if="valid.length" class="small">
      <summary class="muted">Xem bảng số liệu</summary>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Thời điểm</th>
              <th>{{ title }} ({{ unit }})</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in [...valid].reverse()" :key="p.t">
              <td>{{ fmtWhen(p.t) }}</td>
              <td class="num">{{ fmt(p.v) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </figure>
</template>

<style scoped>
.chart {
  margin: 0;
  /* categorical slot 1 of the validated default palette, light / dark steps */
  --series: #257de0;
}
@media (prefers-color-scheme: dark) {
  .chart {
    --series: #338ced;
  }
}
.plot {
  position: relative;
  margin-top: 0.5rem;
  min-height: 200px;
}
svg {
  display: block;
  touch-action: pan-y;
}
.empty {
  padding: 4rem 0;
  text-align: center;
  margin: 0;
}
.grid line {
  stroke: var(--border);
  stroke-width: 1;
}
.axis text {
  fill: var(--muted);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}
.threshold line {
  stroke: var(--warning);
  stroke-width: 1.5;
  stroke-dasharray: 5 4;
}
.threshold text {
  fill: var(--text);
  font-size: 11px;
  paint-order: stroke;
  stroke: var(--surface);
  stroke-width: 3px;
}
.line {
  fill: none;
  stroke: var(--series);
  stroke-width: 2;
  stroke-linejoin: round;
  stroke-linecap: round;
}
.dot {
  fill: var(--series);
}
.cross {
  stroke: var(--muted);
  stroke-width: 1;
}
.hover-dot {
  fill: var(--series);
  stroke: var(--surface);
  stroke-width: 2;
}
.tooltip {
  position: absolute;
  top: 8px;
  pointer-events: none;
  padding: 0.35rem 0.55rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  box-shadow: var(--shadow);
  white-space: nowrap;
}
.table-wrap {
  max-height: 220px;
  overflow: auto;
  margin-top: 0.4rem;
}
table {
  border-collapse: collapse;
  width: 100%;
}
th,
td {
  text-align: left;
  padding: 0.2rem 0.5rem;
  border-bottom: 1px solid var(--border);
}
.num {
  font-variant-numeric: tabular-nums;
}
</style>
