<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api } from '@/api/client'
import type { AlertKind, AlertRule, DeviceConfigBody, DeviceConfigStatus } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { useDeviceStore } from '@/stores/devices'
import { useToastStore } from '@/stores/toast'
import { BOOL_FIELDS, NUM_FIELDS, rejectionText, validateConfig, visibleFields, type BoolKey, type NumKey } from '@/utils/deviceConfig'
import { hasCap, lampName } from '@/utils/capabilities'
import { fmtTime } from '@/utils/format'
import { ALERT_KIND_LABEL, SEVERITY_INFO, errorMessage } from '@/utils/messages'

const auth = useAuthStore()
const store = useDeviceStore()
const toast = useToastStore()
const readonly = computed(() => !auth.isAdmin)

// ------------------------------------------------------------ device config
const status = ref<DeviceConfigStatus | null>(null)
const form = ref<DeviceConfigBody | null>(null)
const saving = ref(false)
const loadError = ref<string | null>(null)

const fields = computed(() => visibleFields(store.current))
/** auto_light drives the gate light (home) or the night light (room): name it after the device's lamp. */
function boolText(key: BoolKey): { label: string; help: string } {
  if (key !== 'auto_light' || store.current?.variant !== 'room') return BOOL_FIELDS[key]
  const lamp = lampName(store.current).toLowerCase()
  return { label: `Tự bật ${lamp} khi trời tối`, help: 'Đèn sáng mờ khi cảm biến báo tối; tắt để đèn luôn theo màu bạn chọn.' }
}
const errors = computed<Partial<Record<NumKey, string>>>(() => {
  // Hidden fields are not editable, so their (default) values must not block saving.
  const all = form.value ? validateConfig(form.value) : {}
  return Object.fromEntries(Object.entries(all).filter(([k]) => fields.value.num.includes(k as NumKey)))
})
const dirty = computed(() => {
  if (!form.value || !status.value) return false
  const cur = status.value.config
  return (Object.keys(form.value) as (keyof DeviceConfigBody)[]).some((k) => form.value![k] !== cur[k])
})

function toForm(s: DeviceConfigStatus): DeviceConfigBody {
  const { version: _v, ...body } = s.config
  return { ...body }
}

async function loadConfig(resetForm: boolean): Promise<void> {
  const id = store.current?.id
  if (!id) return
  try {
    const s = await api<DeviceConfigStatus>(`/devices/${encodeURIComponent(id)}/config`)
    status.value = s
    if (resetForm || !form.value) form.value = toForm(s)
    loadError.value = null
  } catch (err) {
    loadError.value = errorMessage(err)
  }
}

watch(
  () => store.current?.id,
  (id) => id && void loadConfig(true),
  { immediate: true },
)
// The device confirms with a new `config_version` in `state`, or rejects with an event.
watch(
  () => store.current?.state?.config_version,
  () => void loadConfig(false),
)
watch(
  () => {
    const id = store.current?.id
    return id ? store.events[id]?.find((e) => e.type === 'config_rejected')?.id : undefined
  },
  (id) => id !== undefined && void loadConfig(false),
)

const sync = computed(() => {
  const s = status.value
  if (!s) return null
  if (s.is_default) return { tone: 'info', text: 'Chưa từng gửi cấu hình: thiết bị dùng giá trị mặc định trong firmware.' }
  if (s.synced) return { tone: 'success', text: `Thiết bị đã áp dụng phiên bản ${s.config.version}.` }
  if (s.rejected)
    return { tone: 'danger', text: `Thiết bị từ chối phiên bản ${s.config.version}: ${rejectionText(s.rejected.detail)}.` }
  const online = store.current?.online
  return {
    tone: 'warning',
    text: online
      ? `Đang chờ thiết bị áp dụng phiên bản ${s.config.version}…`
      : `Thiết bị đang offline; sẽ nhận phiên bản ${s.config.version} khi kết nối lại.`,
  }
})

async function save(): Promise<void> {
  const id = store.current?.id
  if (!id || !form.value || Object.keys(errors.value).length) return
  saving.value = true
  try {
    status.value = await api<DeviceConfigStatus>(`/devices/${encodeURIComponent(id)}/config`, {
      method: 'PUT',
      body: form.value,
    })
    form.value = toForm(status.value)
    toast.push('success', `Đã gửi cấu hình phiên bản ${status.value.config.version} xuống thiết bị.`)
  } catch (err) {
    toast.push('danger', errorMessage(err), 8000)
  } finally {
    saving.value = false
  }
}

function setNum(key: NumKey, raw: string): void {
  if (form.value) form.value[key] = raw.trim() === '' ? Number.NaN : Number(raw)
}
function setBool(key: BoolKey, v: boolean): void {
  if (form.value) form.value[key] = v
}

// ------------------------------------------------------------ alert rules
const RULE_ORDER: AlertKind[] = ['gas_leak', 'high_temp', 'high_humidity', 'device_offline', 'presence', 'sensor_error']
/** Threshold meaning per kind; kinds without an entry have no numeric threshold. */
const THRESHOLD: Partial<Record<AlertKind, { label: string; unit: string; min: number; max: number }>> = {
  high_temp: { label: 'Cao hơn', unit: '°C', min: 0, max: 80 },
  high_humidity: { label: 'Cao hơn', unit: '%', min: 1, max: 100 },
  device_offline: { label: 'Im lặng quá', unit: 'giây', min: 10, max: 3600 },
}
const HAS_DURATION: AlertKind[] = ['high_temp', 'high_humidity']

const rules = ref<Record<string, AlertRule>>({})
const ruleDraft = ref<Record<string, AlertRule>>({})
const ruleSaving = ref<string | null>(null)

async function loadRules(): Promise<void> {
  try {
    const list = await api<AlertRule[]>('/alert-rules')
    rules.value = Object.fromEntries(list.map((r) => [r.kind, r]))
    ruleDraft.value = Object.fromEntries(list.map((r) => [r.kind, { ...r }]))
  } catch (err) {
    toast.push('danger', errorMessage(err))
  }
}
void loadRules()

function ruleError(r: AlertRule): string | null {
  const t = THRESHOLD[r.kind]
  if (t && (r.threshold === null || Number.isNaN(r.threshold) || r.threshold < t.min || r.threshold > t.max))
    return `Ngưỡng trong khoảng ${t.min}–${t.max}.`
  if (Number.isNaN(r.hysteresis) || r.hysteresis < 0) return 'Độ trễ phải ≥ 0.'
  if (!Number.isInteger(r.duration_s) || r.duration_s < 0 || r.duration_s > 86400) return 'Thời gian 0–86400 giây.'
  return null
}
function ruleDirty(kind: string): boolean {
  const a = rules.value[kind]
  const b = ruleDraft.value[kind]
  return !!a && !!b && (Object.keys(a) as (keyof AlertRule)[]).some((k) => a[k] !== b[k])
}
const num = (raw: string) => (raw.trim() === '' ? Number.NaN : Number(raw))

async function saveRule(kind: AlertKind): Promise<void> {
  const d = ruleDraft.value[kind]
  if (!d || ruleError(d)) return
  const body: Record<string, unknown> = { enabled: d.enabled, severity: d.severity, notify: d.notify }
  if (THRESHOLD[kind]) body.threshold = d.threshold
  if (HAS_DURATION.includes(kind)) {
    body.hysteresis = d.hysteresis
    body.duration_s = d.duration_s
  }
  ruleSaving.value = kind
  try {
    const saved = await api<AlertRule>(`/alert-rules/${kind}`, { method: 'PUT', body })
    rules.value[kind] = saved
    ruleDraft.value[kind] = { ...saved }
    toast.push('success', `Đã lưu quy tắc "${ALERT_KIND_LABEL[kind]}".`)
  } catch (err) {
    toast.push('danger', errorMessage(err))
  } finally {
    ruleSaving.value = null
  }
}
</script>

<template>
  <div class="stack">
    <header class="page-head">
      <div>
        <div class="eyebrow">Cấu hình hệ thống</div>
        <h1>Cài đặt</h1>
      </div>
    </header>
    <p v-if="readonly" class="card muted small">Bạn đang dùng tài khoản chỉ xem: có thể xem cấu hình nhưng không sửa được.</p>

    <!-- ===================== device config ===================== -->
    <section class="card stack">
      <div class="row">
        <div>
          <h2>Cấu hình thiết bị {{ store.current?.name ?? '' }}</h2>
          <p class="muted small">
            Các quy tắc này chạy ngay trên ESP8266 (kể cả khi máy chủ tắt). Cấu hình được lưu trên broker và trong bộ nhớ
            của thiết bị.
          </p>
        </div>
      </div>

      <p v-if="!store.current" class="muted">Chưa có thiết bị.</p>
      <p v-else-if="loadError" class="tone-danger">{{ loadError }}</p>
      <template v-else-if="form && status">
        <p v-if="sync" class="badge" :class="`tone-${sync.tone}`" aria-live="polite">{{ sync.text }}</p>
        <p v-if="status.updated_at" class="small muted">
          Lần sửa cuối: {{ fmtTime(status.updated_at) }} bởi {{ status.updated_by ?? '?' }}
        </p>

        <form class="fields" @submit.prevent="save">
          <label v-for="key in fields.num" :key="key" class="field">
            <span class="label">{{ NUM_FIELDS[key].label }}</span>
            <span class="input-row">
              <input
                type="number"
                inputmode="decimal"
                :min="NUM_FIELDS[key].min"
                :max="NUM_FIELDS[key].max"
                :step="NUM_FIELDS[key].step"
                :value="Number.isNaN(form[key]) ? '' : form[key]"
                :disabled="readonly"
                :aria-invalid="!!errors[key]"
                @input="setNum(key, ($event.target as HTMLInputElement).value)"
              />
              <span v-if="NUM_FIELDS[key].unit" class="muted small">{{ NUM_FIELDS[key].unit }}</span>
            </span>
            <span v-if="errors[key]" class="err small">{{ errors[key] }}</span>
            <span v-else class="muted small">{{ NUM_FIELDS[key].help }}</span>
          </label>

          <label v-for="key in fields.bool" :key="key" class="field check">
            <input
              type="checkbox"
              :checked="form[key]"
              :disabled="readonly"
              @change="setBool(key, ($event.target as HTMLInputElement).checked)"
            />
            <span>
              <span class="label">{{ boolText(key).label }}</span>
              <span class="muted small block">{{ boolText(key).help }}</span>
            </span>
          </label>

          <div v-if="!readonly" class="row actions">
            <button class="btn" type="button" :disabled="!dirty || saving" @click="form = toForm(status)">Huỷ thay đổi</button>
            <button class="btn btn-primary" type="submit" :disabled="!dirty || saving || Object.keys(errors).length > 0">
              {{ saving ? 'Đang gửi…' : 'Lưu và gửi xuống thiết bị' }}
            </button>
          </div>
        </form>
      </template>
    </section>

    <!-- ===================== alert rules ===================== -->
    <section class="card stack">
      <div>
        <h2>Quy tắc cảnh báo</h2>
        <p class="muted small">
          Máy chủ dùng các quy tắc này để tạo cảnh báo trên web và gửi Telegram. Không ảnh hưởng đến còi/quạt trên thiết
          bị.
        </p>
      </div>

      <div class="rules">
        <template v-for="kind in RULE_ORDER" :key="kind">
          <div v-if="ruleDraft[kind] && (kind !== 'presence' || hasCap(store.current, 'presence'))" class="rule" :class="{ off: !ruleDraft[kind].enabled }">
            <div class="row">
              <label class="row check-inline">
                <input v-model="ruleDraft[kind].enabled" type="checkbox" :disabled="readonly" />
                <strong>{{ ALERT_KIND_LABEL[kind] }}</strong>
              </label>
              <span class="spacer" />
              <select v-model="ruleDraft[kind].severity" :disabled="readonly" aria-label="Mức độ">
                <option v-for="(s, key) in SEVERITY_INFO" :key="key" :value="key">{{ s.label }}</option>
              </select>
            </div>

            <div class="row params small">
              <label v-if="THRESHOLD[kind]" class="row">
                {{ THRESHOLD[kind]!.label }}
                <input
                  type="number"
                  class="narrow"
                  :min="THRESHOLD[kind]!.min"
                  :max="THRESHOLD[kind]!.max"
                  :value="ruleDraft[kind].threshold ?? ''"
                  :disabled="readonly"
                  @input="ruleDraft[kind].threshold = num(($event.target as HTMLInputElement).value)"
                />
                {{ THRESHOLD[kind]!.unit }}
              </label>
              <template v-if="HAS_DURATION.includes(kind)">
                <label class="row">
                  liên tục
                  <input
                    type="number"
                    class="narrow"
                    min="0"
                    max="86400"
                    :value="ruleDraft[kind].duration_s"
                    :disabled="readonly"
                    @input="ruleDraft[kind].duration_s = num(($event.target as HTMLInputElement).value)"
                  />
                  giây
                </label>
                <label class="row" title="Cảnh báo chỉ kết thúc khi giá trị xuống dưới (ngưỡng − độ trễ)">
                  độ trễ
                  <input
                    type="number"
                    class="narrow"
                    min="0"
                    step="0.5"
                    :value="ruleDraft[kind].hysteresis"
                    :disabled="readonly"
                    @input="ruleDraft[kind].hysteresis = num(($event.target as HTMLInputElement).value)"
                  />
                  {{ THRESHOLD[kind]!.unit }}
                </label>
              </template>
              <label class="row">
                <input v-model="ruleDraft[kind].notify" type="checkbox" :disabled="readonly" />
                Gửi Telegram
              </label>
              <span class="spacer" />
              <span v-if="ruleError(ruleDraft[kind])" class="err">{{ ruleError(ruleDraft[kind]) }}</span>
              <button
                v-if="!readonly"
                class="btn"
                type="button"
                :disabled="!ruleDirty(kind) || !!ruleError(ruleDraft[kind]) || ruleSaving === kind"
                @click="saveRule(kind)"
              >
                {{ ruleSaving === kind ? 'Đang lưu…' : 'Lưu' }}
              </button>
            </div>
          </div>
        </template>
      </div>
    </section>
  </div>
</template>

<style scoped>
.stack > .badge {
  align-self: flex-start;
  white-space: normal;
  margin: 0;
}
h2 {
  font-size: 1.1rem;
  margin: 0 0 0.2rem;
}
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 1rem 1.5rem;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.field.check {
  flex-direction: row;
  align-items: flex-start;
  gap: 0.6rem;
}
.label {
  font-weight: 600;
}
.block {
  display: block;
}
.input-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}
input[type='number'],
select {
  font: inherit;
  padding: 0.4rem 0.55rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  color: var(--text);
  width: 100%;
  max-width: 12rem;
}
input[type='number'].narrow {
  width: 5.5rem;
  padding: 0.25rem 0.4rem;
}
input[aria-invalid='true'] {
  border-color: var(--danger);
}
input[type='checkbox'] {
  width: 1.05rem;
  height: 1.05rem;
  margin-top: 0.15rem;
}
.err {
  color: var(--danger);
}
.actions {
  grid-column: 1 / -1;
  justify-content: flex-end;
  gap: 0.5rem;
}
.rules {
  display: flex;
  flex-direction: column;
  gap: 0.6rem;
}
.rule {
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 0.7rem 0.9rem;
}
.rule.off strong {
  color: var(--muted);
}
.params {
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  margin-top: 0.5rem;
}
.params label {
  gap: 0.35rem;
}
.check-inline {
  gap: 0.5rem;
}
select {
  width: auto;
}
</style>
