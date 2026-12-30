<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '@/api/client'
import type { AlertRule, Bucket, DeviceConfigStatus, ReadingPoint, ReadingsOut } from '@/api/types'
import LineChart, { type ChartPoint } from '@/components/LineChart.vue'
import { useDeviceStore } from '@/stores/devices'
import { errorMessage } from '@/utils/messages'

/** Each range uses a bucket that keeps charts at ~60–170 points. */
const RANGES = [
  { key: '1h', label: '1 giờ', ms: 3600_000, bucket: '1m', stepMs: 60_000, bucketLabel: '1 phút' },
  { key: '6h', label: '6 giờ', ms: 6 * 3600_000, bucket: '5m', stepMs: 300_000, bucketLabel: '5 phút' },
  { key: '24h', label: '24 giờ', ms: 24 * 3600_000, bucket: '15m', stepMs: 900_000, bucketLabel: '15 phút' },
  { key: '7d', label: '7 ngày', ms: 7 * 24 * 3600_000, bucket: '1h', stepMs: 3600_000, bucketLabel: '1 giờ' },
] as const satisfies readonly { key: string; label: string; ms: number; bucket: Bucket; stepMs: number; bucketLabel: string }[]
type RangeKey = (typeof RANGES)[number]['key']

const store = useDeviceStore()
const rangeKey = ref<RangeKey>('1h')
const range = computed(() => RANGES.find((r) => r.key === rangeKey.value)!)
const points = ref<ReadingPoint[]>([])
const window_ = ref({ from: Date.now() - 3600_000, to: Date.now() })
const loading = ref(false)
const error = ref<string | null>(null)
const gasThreshold = ref<number | null>(null)
const tempThreshold = ref<number | null>(null)
const humThreshold = ref<number | null>(null)

async function load(): Promise<void> {
  const device = store.current
  if (!device) return
  const to = Date.now()
  const from = to - range.value.ms
  loading.value = true
  try {
    const q = new URLSearchParams({
      from: new Date(from).toISOString(),
      to: new Date(to).toISOString(),
      bucket: range.value.bucket,
    })
    const r = await api<ReadingsOut>(`/devices/${encodeURIComponent(device.id)}/readings?${q}`)
    points.value = r.points
    window_.value = { from, to }
    error.value = null
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

async function loadThresholds(): Promise<void> {
  const device = store.current
  if (!device) return
  // Reference lines only: failures here never block the charts.
  const [cfg, rules] = await Promise.allSettled([
    api<DeviceConfigStatus>(`/devices/${encodeURIComponent(device.id)}/config`),
    api<AlertRule[]>('/alert-rules'),
  ])
  if (cfg.status === 'fulfilled') gasThreshold.value = cfg.value.config.gas_threshold
  if (rules.status === 'fulfilled') {
    const by = Object.fromEntries(rules.value.map((r) => [r.kind, r]))
    tempThreshold.value = by.high_temp?.enabled ? by.high_temp.threshold : null
    humThreshold.value = by.high_humidity?.enabled ? by.high_humidity.threshold : null
  }
}

watch(
  () => store.current?.id,
  (id) => {
    if (!id) return
    void load()
    void loadThresholds()
  },
  { immediate: true },
)
watch(rangeKey, () => void load())

// Refresh once per bucket (at most every minute) while the page is open.
const timer = setInterval(() => void load(), 60_000)
onBeforeUnmount(() => clearInterval(timer))

function series(key: keyof Omit<ReadingPoint, 'ts'>): ChartPoint[] {
  return points.value.map((p) => ({ t: Date.parse(p.ts), v: p[key] }))
}
const common = computed(() => ({ from: window_.value.from, to: window_.value.to, stepMs: range.value.stepMs }))
</script>

<template>
  <div class="stack">
    <div class="row wrap">
      <div>
        <div class="eyebrow">Dữ liệu cảm biến</div>
        <h1>Lịch sử</h1>
        <p class="muted small">Mỗi điểm là trung bình của một khoảng {{ range.bucketLabel }}; riêng gas là giá trị cao nhất trong khoảng.</p>
      </div>
      <span class="spacer" />
      <div class="seg" role="radiogroup" aria-label="Khoảng thời gian">
        <button
          v-for="r in RANGES"
          :key="r.key"
          type="button"
          role="radio"
          :aria-checked="rangeKey === r.key"
          :disabled="loading"
          @click="rangeKey = r.key"
        >
          {{ r.label }}
        </button>
      </div>
    </div>

    <p v-if="!store.current" class="card muted">Chưa có thiết bị nào gửi dữ liệu.</p>
    <p v-else-if="error" class="card tone-danger">{{ error }}</p>

    <div v-if="store.current" class="charts" :class="{ busy: loading }">
      <LineChart
        title="Nhiệt độ"
        unit="°C"
        :points="series('temp_c')"
        v-bind="common"
        :threshold="tempThreshold !== null ? { value: tempThreshold, label: `Ngưỡng cảnh báo ${tempThreshold}°C` } : null"
      />
      <LineChart
        title="Độ ẩm"
        unit="%"
        :digits="0"
        :points="series('humidity')"
        v-bind="common"
        :y-min="0"
        :y-max="100"
        :threshold="humThreshold !== null ? { value: humThreshold, label: `Ngưỡng cảnh báo ${humThreshold}%` } : null"
      />
      <LineChart
        title="Khí gas (MQ-2, cao nhất)"
        unit=""
        :digits="0"
        :points="series('gas_max')"
        v-bind="common"
        :y-min="0"
        :threshold="gasThreshold !== null ? { value: gasThreshold, label: `Ngưỡng báo động ${gasThreshold}` } : null"
      />
      <LineChart
        title="Ánh sáng"
        unit="%"
        :digits="0"
        :points="series('light_pct')"
        v-bind="common"
        :y-min="0"
        :y-max="100"
      />
    </div>
  </div>
</template>

<style scoped>
.wrap {
  flex-wrap: wrap;
  gap: 0.75rem;
}
.charts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 460px), 1fr));
  gap: 1rem;
  transition: opacity 0.15s;
}
.busy {
  opacity: 0.6;
}
.seg {
  display: inline-flex;
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
}
.seg button {
  font: inherit;
  font-weight: 600;
  padding: 0.4rem 0.8rem;
  border: none;
  background: var(--surface);
  color: var(--muted);
  cursor: pointer;
}
.seg button + button {
  border-left: 1px solid var(--border);
}
.seg button[aria-checked='true'] {
  background: var(--primary);
  color: var(--primary-text);
}
</style>
