<script setup lang="ts">
import { computed, watch } from 'vue'
import ActuatorVisual from '@/components/ActuatorVisual.vue'
import AlertBanner from '@/components/AlertBanner.vue'
import AppIcon from '@/components/AppIcon.vue'
import EventList from '@/components/EventList.vue'
import SensorTile from '@/components/SensorTile.vue'
import { useAlertStore } from '@/stores/alerts'
import { useAuthStore } from '@/stores/auth'
import { useDeviceStore, type TrendPoint } from '@/stores/devices'
import { useToastStore } from '@/stores/toast'
import { ageSeconds, fmtAgo, fmtNumber, now } from '@/utils/format'
import { hasCap, isDigitalLight, lampDisplayColor, lampName, lightWord, threeColorLabel } from '@/utils/capabilities'
import { DOOR_LABEL, errorMessage } from '@/utils/messages'
import { useCommand } from '@/utils/useCommand'
import { useThresholds } from '@/utils/useThresholds'

const STALE_AFTER_S = 15

const auth = useAuthStore()
const store = useDeviceStore()
const toast = useToastStore()
const alertStore = useAlertStore()
// Gas and presence already have their own banners; summarise the rest.
const otherAlerts = computed(() => alertStore.open.filter((a) => a.kind !== 'gas_leak' && a.kind !== 'presence'))
const { run } = useCommand()

const device = computed(() => store.current)
const t = computed(() => device.value?.telemetry ?? null)
const s = computed(() => device.value?.state ?? null)
const events = computed(() => (device.value ? (store.events[device.value.id] ?? []) : []))
const stale = computed(() => !device.value?.online || ageSeconds(device.value.telemetry_updated_at) > STALE_AFTER_S)
const busy = (a: 'door' | 'relay' | 'buzzer') => !!device.value && store.isPending(device.value.id, a)
const has = (c: Parameters<typeof hasCap>[1]) => hasCap(device.value, c)
const colorLabel = (hex: string) => threeColorLabel(hex)
/** 3-LED lamp: paint the LED really lit (the auto light uses the #FFFF00 channel). */
const lampVis = computed(() =>
  has('rgb_3color') && s.value
    ? lampDisplayColor(device.value, s.value.yard_light ? '#FFFF00' : s.value.rgb)
    : undefined,
)
const digitalLight = computed(() => isDigitalLight(device.value))
const lamp = computed(() => lampName(device.value))
const hw = computed(() =>
  device.value?.variant === 'room'
    ? ['ESP8266', 'DHT11', 'MQ-2', 'Cảm biến ánh sáng', ...(has('presence') ? ['HY-SRF05'] : [])].join(' · ')
    : 'ESP32 · DHT11 · MQ-2 · LDR · HY-SRF05',
)
const doorState = computed(() => s.value?.door ?? 'closed')
const canControl = computed(() => auth.isAdmin && !!device.value?.online && !!s.value)
const th = useThresholds(
  computed(() => device.value?.id),
  computed(() => s.value?.config_version),
)

watch(
  () => device.value?.id,
  (id) => {
    if (!id) return
    store.loadEvents(id).catch((err) => toast.push('danger', errorMessage(err)))
    store.seedTrend(id).catch(() => {}) // sparklines just start empty
  },
  { immediate: true },
)

const trend = computed(() => (device.value ? (store.trend[device.value.id] ?? []) : []))
const spark = (k: keyof Omit<TrendPoint, 't'>) => trend.value.map((p) => p[k])

const gasHint = computed(() => {
  if (!t.value) return undefined
  if (t.value.gas_warmup) return 'Cảm biến đang làm nóng…'
  return s.value?.gas_alarm ? 'Vượt ngưỡng an toàn!' : `An toàn · ngưỡng ${th.value.gas}`
})
const tempHot = computed(() => th.value.tempC !== null && (t.value?.temp_c ?? -Infinity) > th.value.tempC)
const tempHint = computed(() => {
  if (!t.value) return undefined
  if (t.value.temp_c === null) return 'Không đọc được cảm biến'
  return tempHot.value ? `Trên ngưỡng ${th.value.tempC}°C` : 'Bình thường'
})
const humHint = computed(() => {
  const h = t.value?.humidity
  if (h === null || h === undefined) return undefined
  return h < 40 ? 'Khô' : h > 70 ? 'Ẩm' : 'Dễ chịu'
})

// ---------- device header ----------
const signal = computed(() => {
  const r = t.value?.rssi
  if (r === null || r === undefined) return { bars: 0, text: '--' }
  const bars = r > -55 ? 4 : r > -67 ? 3 : r > -75 ? 2 : r > -85 ? 1 : 0
  const label = ['Rất yếu', 'Yếu', 'Khá', 'Tốt', 'Rất tốt'][bars]
  return { bars, text: `${r} dBm · ${label}` }
})
const uptime = computed(() => {
  const u = t.value?.uptime_s
  if (u === null || u === undefined) return '--'
  const d = Math.floor(u / 86400)
  const h = Math.floor((u % 86400) / 3600)
  const m = Math.floor((u % 3600) / 60)
  return d ? `${d} ngày ${h} giờ` : h ? `${h} giờ ${m} phút` : `${m} phút`
})
const clock = computed(() =>
  new Date(now.value).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
)
const today = computed(() =>
  new Date(now.value).toLocaleDateString('vi-VN', { weekday: 'long', day: '2-digit', month: '2-digit', year: 'numeric' }),
)
const greeting = computed(() => {
  const h = new Date(now.value).getHours()
  return h < 11 ? 'Chào buổi sáng' : h < 14 ? 'Chào buổi trưa' : h < 18 ? 'Chào buổi chiều' : 'Chào buổi tối'
})

function toggleDoor(): void {
  const open = s.value?.door === 'open'
  void run('door', { action: open ? 'close' : 'open' }, open ? 'Đã đóng cửa.' : 'Đã mở cửa.')
}
function toggleFan(): void {
  const on = !!s.value?.relay
  void run('relay', { on: !on }, on ? 'Đã tắt quạt.' : 'Đã bật quạt.')
}
</script>

<template>
  <div class="stack">
    <header class="page-head">
      <div>
        <div class="eyebrow">Bảng điều khiển</div>
        <h1>{{ greeting }}, {{ auth.user?.username }}</h1>
      </div>
      <span class="spacer" />
      <div class="clock">
        <span class="mono">{{ clock }}</span>
        <span class="small muted">{{ today }}</span>
      </div>
    </header>

    <div v-if="store.wsStatus !== 'open' && !device" class="card muted">Đang kết nối tới máy chủ…</div>
    <div v-else-if="!device" class="card empty">
      <span class="icon-chip"><AppIcon name="cpu" /></span>
      <div>
        <h2>Chưa có thiết bị</h2>
        <p class="muted">Bật ESP8266 (hoặc simulator) để thiết bị tự xuất hiện ở đây.</p>
      </div>
    </div>

    <template v-else>
      <!-- ============ alerts ============ -->
      <AlertBanner
        v-if="s?.gas_alarm"
        tone="danger"
        title="Phát hiện rò rỉ khí gas!"
        :text="`Nồng độ hiện tại ${fmtNumber(t?.gas_raw, 0)}. ${s.buzzer ? 'Còi đang hú, quạt thông gió đã bật.' : 'Còi đã được tắt.'}`"
      >
        <button
          v-if="auth.isAdmin && s.buzzer"
          class="btn btn-danger"
          :disabled="busy('buzzer')"
          @click="run('buzzer', { on: false }, 'Đã tắt còi.')"
        >
          Tắt còi
        </button>
      </AlertBanner>
      <AlertBanner
        v-if="!device.online"
        tone="warning"
        title="Thiết bị mất kết nối"
        :text="`Lần cuối nhận dữ liệu: ${fmtAgo(device.last_seen_at)}. Số liệu bên dưới có thể đã cũ.`"
      />
      <AlertBanner
        v-if="otherAlerts.length"
        :tone="otherAlerts.some((a) => a.severity === 'critical') ? 'danger' : 'warning'"
        :title="`${otherAlerts.length} cảnh báo đang mở`"
        :text="otherAlerts.map((a) => a.message).join(' · ')"
      >
        <RouterLink to="/alerts" class="btn">Xem cảnh báo</RouterLink>
      </AlertBanner>
      <AlertBanner
        v-if="has('presence') && s?.presence"
        tone="info"
        :title="has('door') ? 'Có người trước cổng' : 'Có người trong phòng'"
        :text="`Cách cảm biến ${fmtNumber(t?.distance_cm, 0)} cm`"
      >
        <button
          v-if="has('door') && auth.isAdmin && s.door !== 'open'"
          class="btn btn-primary"
          :disabled="busy('door') || !device.online"
          @click="run('door', { action: 'open' }, 'Đã mở cửa.')"
        >
          Mở cửa
        </button>
      </AlertBanner>

      <!-- ============ device header ============ -->
      <section class="card device" aria-label="Thiết bị">
        <div class="chip" :class="{ online: device.online }">
          <AppIcon name="cpu" :size="30" />
        </div>
        <div class="device-id">
          <div class="row">
            <h2>{{ device.name }}</h2>
            <span class="badge" :class="device.online ? 'tone-success live' : 'tone-danger'">
              {{ device.online ? 'Trực tuyến' : 'Ngoại tuyến' }}
            </span>
          </div>
          <span class="small muted">
            <span v-if="device.name !== device.id" class="mono">{{ device.id }} · </span>{{ hw }}
          </span>
        </div>
        <dl class="metrics">
          <div>
            <dt><AppIcon name="wifi" :size="15" /> WiFi</dt>
            <dd>
              <span class="bars" :data-bars="signal.bars" aria-hidden="true"><i /><i /><i /><i /></span>
              <span class="mono">{{ signal.text }}</span>
            </dd>
          </div>
          <div>
            <dt><AppIcon name="clock" :size="15" /> Thời gian chạy</dt>
            <dd class="mono">{{ uptime }}</dd>
          </div>
          <div>
            <dt><AppIcon name="activity" :size="15" /> Dữ liệu</dt>
            <dd>{{ fmtAgo(device.telemetry_updated_at) }}</dd>
          </div>
          <div>
            <dt><AppIcon name="shield" :size="15" /> Cấu hình</dt>
            <dd class="mono">v{{ s?.config_version ?? '--' }}</dd>
          </div>
        </dl>
      </section>

      <!-- ============ sensors ============ -->
      <section aria-label="Cảm biến">
        <div class="section-title">
          <h2>Cảm biến</h2>
          <span class="badge" :class="stale ? '' : 'tone-info live'">{{ stale ? 'Dữ liệu cũ' : 'Thời gian thực' }}</span>
          <span class="spacer" />
          <RouterLink to="/history" class="small">Xem lịch sử →</RouterLink>
        </div>
        <div class="sensors">
          <SensorTile
            label="Nhiệt độ"
            icon="thermometer"
            :value="t?.temp_c"
            unit="°C"
            :min="0"
            :max="50"
            :threshold="th.tempC"
            :tone="tempHot ? 'warning' : undefined"
            :hint="tempHint"
            :spark="spark('temp_c')"
            :dimmed="stale"
          />
          <SensorTile
            label="Độ ẩm"
            icon="droplet"
            :value="t?.humidity"
            unit="%"
            :digits="0"
            :min="0"
            :max="100"
            :threshold="th.humidity"
            :hint="humHint"
            :spark="spark('humidity')"
            :dimmed="stale"
          />
          <SensorTile
            label="Khí gas"
            icon="flame"
            :value="t?.gas_raw"
            :digits="0"
            :min="0"
            :max="4095"
            :threshold="th.gas"
            :tone="s?.gas_alarm ? 'danger' : t?.gas_warmup ? 'warning' : undefined"
            :hint="gasHint"
            :spark="spark('gas_raw')"
            :dimmed="stale"
          />
          <SensorTile
            label="Ánh sáng"
            icon="sun"
            :value="t?.light_pct"
            unit="%"
            :digits="0"
            :min="0"
            :max="100"
            :display="digitalLight ? lightWord(t?.light_pct) : undefined"
            :tone="s?.yard_light ? 'info' : undefined"
            :hint="t ? (s?.yard_light ? `Trời tối · ${lamp.toLowerCase()} đang bật` : 'Đủ sáng') : undefined"
            :spark="spark('light_pct')"
            :dimmed="stale"
          />
          <SensorTile
            v-if="has('presence')"
            :label="has('door') ? 'Khoảng cách cổng' : 'Khoảng cách'"
            icon="ruler"
            :value="t?.distance_cm"
            unit="cm"
            :digits="0"
            :min="0"
            :max="200"
            :threshold="th.presenceCm"
            :tone="s?.presence ? 'warning' : undefined"
            :hint="t ? (s?.presence ? (has('door') ? 'Có người trước cổng' : 'Có người trong phòng') : 'Không có ai') : undefined"
            :spark="spark('distance_cm')"
            :dimmed="stale"
          />
        </div>
      </section>

      <div class="split">
        <!-- ============ actuators ============ -->
        <section class="card" aria-label="Thiết bị điều khiển">
          <div class="card-title">
            <span class="icon-chip"><AppIcon name="sliders" :size="18" /></span>
            <h2>Thiết bị</h2>
            <RouterLink to="/control" class="small">Điều khiển chi tiết →</RouterLink>
          </div>
          <div v-if="s" class="actuators">
            <div v-if="has('door')" class="act" :class="{ on: doorState !== 'closed' }">
              <ActuatorVisual kind="door" :state="s" :size="52" />
              <div class="act-text">
                <span class="act-name">Cửa chính</span>
                <strong>{{ DOOR_LABEL[doorState] }}</strong>
              </div>
              <button
                v-if="auth.isAdmin"
                class="btn"
                :disabled="!canControl || busy('door') || doorState === 'moving'"
                @click="toggleDoor"
              >
                {{ s.door === 'open' ? 'Đóng' : 'Mở' }}
              </button>
            </div>
            <div v-if="has('relay')" class="act" :class="{ on: s.relay }">
              <ActuatorVisual kind="relay" :state="s" :size="52" />
              <div class="act-text">
                <span class="act-name">Quạt thông gió</span>
                <strong>{{ s.relay ? 'Đang chạy' : 'Tắt' }}</strong>
              </div>
              <label v-if="auth.isAdmin" class="switch" :title="s.gas_alarm && s.relay ? 'Đang có báo động gas' : undefined">
                <input
                  type="checkbox"
                  role="switch"
                  :checked="s.relay"
                  :disabled="!canControl || busy('relay') || (s.gas_alarm && s.relay)"
                  aria-label="Bật/tắt quạt"
                  @click.prevent="toggleFan"
                />
                <span class="track" />
              </label>
            </div>
            <div v-if="has('rgb')" class="act" :class="{ on: s.yard_light || s.rgb_brightness > 0 }">
              <ActuatorVisual kind="rgb" :state="s" :size="52" :lamp-color="lampVis" />
              <div class="act-text">
                <span class="act-name">{{ has('rgb_3color') ? 'Đèn 3 màu' : 'Đèn RGB' }}</span>
                <strong v-if="s.yard_light">{{ device.variant === 'room' ? (has('rgb_3color') ? 'Đèn ngủ (xanh dương mờ)' : 'Đèn ngủ (ánh vàng)') : 'Đèn sân (trắng)' }}</strong>
                <strong v-else-if="has('rgb_3color')">{{ colorLabel(s.rgb) }} · {{ s.rgb_brightness }}%</strong>
                <strong v-else class="mono">{{ s.rgb }} · {{ s.rgb_brightness }}%</strong>
              </div>
            </div>
            <div v-if="has('buzzer')" class="act" :class="{ on: s.buzzer, alarm: s.buzzer }">
              <ActuatorVisual kind="buzzer" :state="s" :size="52" />
              <div class="act-text">
                <span class="act-name">Còi báo động</span>
                <strong>{{ s.buzzer ? 'Đang hú' : 'Im lặng' }}</strong>
              </div>
              <button
                v-if="auth.isAdmin && s.buzzer"
                class="btn btn-danger"
                :disabled="!canControl || busy('buzzer')"
                @click="run('buzzer', { on: false }, 'Đã tắt còi.')"
              >
                Tắt
              </button>
            </div>
          </div>
          <p v-else class="muted">Chưa nhận được trạng thái từ thiết bị.</p>
        </section>

        <!-- ============ events ============ -->
        <section class="card" aria-label="Sự kiện gần đây">
          <div class="card-title">
            <span class="icon-chip"><AppIcon name="activity" :size="18" /></span>
            <h2>Hoạt động gần đây</h2>
          </div>
          <EventList :events="events.slice(0, 12)" />
        </section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.clock {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}
.clock .mono {
  font-size: 1.35rem;
  font-weight: 650;
  letter-spacing: -0.02em;
}
.empty {
  display: flex;
  gap: 1rem;
  align-items: center;
}
.empty p {
  margin: 0.2rem 0 0;
}

/* device header */
.device {
  display: flex;
  align-items: center;
  gap: 1.1rem;
  flex-wrap: wrap;
  background:
    linear-gradient(120deg, var(--primary-soft), transparent 45%),
    var(--surface);
}
.chip {
  display: grid;
  place-items: center;
  width: 60px;
  height: 60px;
  border-radius: 16px;
  background: var(--surface-3);
  color: var(--muted);
  border: 1px solid var(--border-strong);
  flex: none;
}
.chip.online {
  color: var(--primary);
  border-color: color-mix(in srgb, var(--primary) 45%, transparent);
  box-shadow: var(--glow);
}
.device-id {
  min-width: 180px;
}
.metrics {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 0.75rem 1.25rem;
  margin: 0;
}
.metrics dt {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  color: var(--muted);
  font-size: 0.78rem;
  font-weight: 600;
}
.metrics dd {
  margin: 0.15rem 0 0;
  display: flex;
  align-items: center;
  gap: 0.45rem;
  font-weight: 650;
  font-size: 0.92rem;
}
.bars {
  display: inline-flex;
  align-items: flex-end;
  gap: 2px;
  height: 14px;
}
.bars i {
  width: 4px;
  border-radius: 1px;
  background: var(--surface-3);
}
.bars i:nth-child(1) {
  height: 25%;
}
.bars i:nth-child(2) {
  height: 50%;
}
.bars i:nth-child(3) {
  height: 75%;
}
.bars i:nth-child(4) {
  height: 100%;
}
.bars[data-bars='1'] i:nth-child(-n + 1),
.bars[data-bars='2'] i:nth-child(-n + 2),
.bars[data-bars='3'] i:nth-child(-n + 3),
.bars[data-bars='4'] i:nth-child(-n + 4) {
  background: var(--primary);
}

/* sensors */
.section-title {
  display: flex;
  align-items: center;
  gap: 0.7rem;
  margin: 0.3rem 0 0.75rem;
}
.sensors {
  display: grid;
  gap: 0.8rem;
  /* five tiles fit in one row from ~760px of content; below that the layout drops to 2 columns */
  grid-template-columns: repeat(5, minmax(0, 1fr));
}
@media (max-width: 1100px) {
  .sensors {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .sensors {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.7rem;
  }
  .sensors > :last-child {
    grid-column: 1 / -1;
  }
}

/* actuators + events */
.split {
  display: grid;
  gap: 1rem;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
}
@media (max-width: 1000px) {
  .split {
    grid-template-columns: minmax(0, 1fr);
  }
}
.actuators {
  display: grid;
  gap: 0.7rem;
}
.act {
  display: flex;
  align-items: center;
  gap: 0.9rem;
  padding: 0.65rem 0.8rem;
  border-radius: 13px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  transition:
    border-color 0.2s,
    background 0.2s;
}
.act.on {
  border-color: color-mix(in srgb, var(--primary) 35%, transparent);
  background: linear-gradient(90deg, var(--primary-soft), var(--surface-2));
}
.act.alarm {
  border-color: color-mix(in srgb, var(--danger) 55%, transparent);
  background: linear-gradient(90deg, var(--danger-bg), var(--surface-2));
}
.act-text {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.act-name {
  color: var(--muted);
  font-size: 0.8rem;
  font-weight: 600;
}
.act-text strong {
  font-size: 0.98rem;
}
@media (max-width: 640px) {
  .clock {
    display: none;
  }
  .device {
    gap: 0.8rem;
  }
}
</style>
