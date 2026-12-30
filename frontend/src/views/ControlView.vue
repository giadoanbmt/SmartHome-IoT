<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ActuatorVisual from '@/components/ActuatorVisual.vue'
import AlertBanner from '@/components/AlertBanner.vue'
import AppIcon from '@/components/AppIcon.vue'
import type { Actuator } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { useDeviceStore } from '@/stores/devices'
import { THREE_COLOR_PRESETS, hasCap, lampDisplayColor, lampName, threeColorLabel } from '@/utils/capabilities'
import { DOOR_LABEL } from '@/utils/messages'
import { useCommand } from '@/utils/useCommand'

const RGB_PRESETS = ['#FF8800', '#FF3355', '#22D3EE', '#4ADE80', '#818CF8', '#FFFFFF']

const auth = useAuthStore()
const store = useDeviceStore()
const { run } = useCommand()

const device = computed(() => store.current)
const s = computed(() => device.value?.state ?? null)
const has = (c: Parameters<typeof hasCap>[1]) => hasCap(device.value, c)
const lamp = computed(() => lampName(device.value))
const canControl = computed(() => auth.isAdmin && !!device.value?.online && !!s.value)
const busy = (a: Actuator) => !!device.value && store.isPending(device.value.id, a)
/** 3-LED lamp: only its three channels, no free colour picker. */
const threeColor = computed(() => has('rgb_3color'))
const presets = computed(() => (threeColor.value ? THREE_COLOR_PRESETS.map((p) => p.hex) : RGB_PRESETS))
const colorName = (hex: string | undefined) => threeColorLabel(hex)
const swatch = (hex: string) => lampDisplayColor(device.value, hex) ?? hex
/** 3-LED lamp: paint the LED really lit (the auto light uses the #FFFF00 channel). */
const visColor = computed(() =>
  threeColor.value && s.value
    ? lampDisplayColor(device.value, s.value.yard_light ? '#FFFF00' : s.value.rgb)
    : undefined,
)
const fanLocked = computed(() => !!s.value?.gas_alarm && !!s.value.relay)

// RGB form starts from the device's colour and follows it until the user edits it.
const color = ref('#ff8800')
const brightness = ref(80)
const rgbDirty = ref(false)
watch(
  () => [s.value?.rgb, s.value?.rgb_brightness] as const,
  ([rgb, br]) => {
    if (rgbDirty.value || rgb === undefined || br === undefined) return
    color.value = rgb.toLowerCase()
    brightness.value = br
  },
  { immediate: true },
)
function pick(c: string): void {
  color.value = c.toLowerCase()
  rgbDirty.value = true
}
function resetRgb(): void {
  rgbDirty.value = false
  if (s.value) {
    color.value = s.value.rgb.toLowerCase()
    brightness.value = s.value.rgb_brightness
  }
}

async function applyRgb(): Promise<void> {
  const ok = await run('rgb', { color: color.value.toUpperCase(), brightness: brightness.value }, 'Đã đổi màu đèn.')
  if (ok) rgbDirty.value = false
}
const doorState = computed(() => s.value?.door ?? 'closed')
const doorAngle = computed(() => s.value?.door_angle ?? (s.value?.door === 'open' ? 90 : 0))
</script>

<template>
  <div class="stack">
    <header class="page-head">
      <div>
        <div class="eyebrow">Thiết bị chấp hành</div>
        <h1>Điều khiển</h1>
        <p class="muted small">Trạng thái hiển thị là trạng thái thật do thiết bị báo về sau mỗi lệnh.</p>
      </div>
    </header>

    <AlertBanner
      v-if="!auth.isAdmin"
      tone="info"
      title="Tài khoản chỉ xem"
      text="Bạn có thể theo dõi nhưng không thể điều khiển thiết bị. Liên hệ admin nếu cần quyền."
    />
    <AlertBanner
      v-else-if="device && !device.online"
      tone="warning"
      title="Thiết bị mất kết nối"
      text="Không thể gửi lệnh cho tới khi thiết bị kết nối lại."
    />
    <div v-if="!device" class="card muted">Chưa có thiết bị.</div>

    <div v-else class="controls">
      <!-- Door -->
      <section v-if="has('door')" class="card ctl" :class="{ on: s && doorState !== 'closed' }">
        <div class="card-title">
          <span class="icon-chip"><AppIcon name="door" :size="18" /></span>
          <h2>Cửa chính</h2>
          <span v-if="has('presence') && s?.presence" class="badge tone-warning live">Có người</span>
        </div>
        <div class="hero">
          <ActuatorVisual kind="door" :state="s" :size="96" />
          <div>
            <p class="state">{{ s ? DOOR_LABEL[doorState] : '--' }}</p>
            <p class="mono small muted">Góc servo {{ doorAngle }}°</p>
          </div>
        </div>
        <div class="seg-actions">
          <button
            class="btn btn-primary"
            :disabled="!canControl || busy('door') || doorState === 'open'"
            @click="run('door', { action: 'open' }, 'Đã mở cửa.')"
          >
            Mở cửa
          </button>
          <button
            class="btn"
            :disabled="!canControl || busy('door') || doorState === 'closed'"
            @click="run('door', { action: 'close' }, 'Đã đóng cửa.')"
          >
            Đóng cửa
          </button>
        </div>
      </section>

      <!-- Fan -->
      <section v-if="has('relay')" class="card ctl" :class="{ on: s?.relay }">
        <div class="card-title">
          <span class="icon-chip"><AppIcon name="fan" :size="18" /></span>
          <h2>Quạt thông gió</h2>
          <label class="switch">
            <input
              type="checkbox"
              role="switch"
              :checked="!!s?.relay"
              :disabled="!canControl || busy('relay') || fanLocked"
              aria-label="Bật/tắt quạt"
              @click.prevent="run('relay', { on: !s?.relay }, s?.relay ? 'Đã tắt quạt.' : 'Đã bật quạt.')"
            />
            <span class="track" />
          </label>
        </div>
        <div class="hero">
          <ActuatorVisual kind="relay" :state="s" :size="96" />
          <div>
            <p class="state">{{ s ? (s.relay ? 'Đang chạy' : 'Đang tắt') : '--' }}</p>
            <p v-if="device?.variant !== 'room'" class="small muted">Relay GPIO 26</p>
          </div>
        </div>
        <p v-if="fanLocked" class="note warn">Quạt đang chạy do báo động gas và sẽ tự tắt khi hết gas.</p>
        <p v-else-if="busy('relay')" class="note muted">Đang chờ thiết bị xác nhận…</p>
      </section>

      <!-- RGB -->
      <section v-if="has('rgb')" class="card ctl wide" :class="{ on: s && (s.yard_light || s.rgb_brightness > 0) }">
        <div class="card-title">
          <span class="icon-chip"><AppIcon name="bulb" :size="18" /></span>
          <h2>{{ threeColor ? 'Đèn 3 màu' : 'Đèn RGB' }}</h2>
          <span v-if="s?.yard_light" class="badge tone-info">Chế độ {{ lamp.toLowerCase() }}</span>
        </div>
        <div class="rgb">
          <div class="hero">
            <ActuatorVisual kind="rgb" :state="s" :size="96" :lamp-color="visColor" />
            <div>
              <p class="state" :class="{ mono: !threeColor }">{{ s ? (threeColor ? colorName(s.rgb) : s.rgb) : '--' }}</p>
              <p class="small muted">Độ sáng {{ s?.rgb_brightness ?? '--' }}%</p>
            </div>
          </div>

          <div class="rgb-form">
            <div class="row presets" role="group" aria-label="Màu có sẵn">
              <button
                v-for="c in presets"
                :key="c"
                type="button"
                class="swatch"
                :class="{ sel: color.toLowerCase() === c.toLowerCase() }"
                :style="{ '--sw': swatch(c) }"
                :disabled="!canControl"
                :aria-label="`Chọn màu ${threeColor ? colorName(c) : c}`"
                :title="threeColor ? colorName(c) : c"
                @click="pick(c)"
              />
              <label v-if="!threeColor" class="swatch custom" title="Màu tuỳ chọn" :style="{ '--sw': color }">
                <input v-model="color" type="color" :disabled="!canControl" aria-label="Màu tuỳ chọn" @input="rgbDirty = true" />
              </label>
            </div>
            <label class="field">
              <span class="row"><span>Độ sáng</span><span class="spacer" /><span class="mono">{{ brightness }}%</span></span>
              <input
                v-model.number="brightness"
                type="range"
                min="0"
                max="100"
                step="5"
                class="range"
                :style="{ '--sw': swatch(color), '--pct': `${brightness}%` }"
                :disabled="!canControl"
                @input="rgbDirty = true"
              />
            </label>
            <div class="row">
              <button class="btn btn-primary" :disabled="!canControl || busy('rgb') || !rgbDirty" @click="applyRgb">
                {{ busy('rgb') ? 'Đang gửi…' : 'Áp dụng' }}
              </button>
              <button v-if="rgbDirty" class="btn" type="button" @click="resetRgb">Huỷ</button>
            </div>
          </div>
        </div>
        <p v-if="s?.yard_light" class="note muted">
          Trời đang tối nên đèn đang bật làm {{ lamp.toLowerCase() }}; màu bạn chọn sẽ hiện lại khi trời sáng
          (hoặc tắt "Tự bật {{ lamp.toLowerCase() }}" trong Cài đặt).
        </p>
      </section>

      <!-- Buzzer -->
      <section v-if="has('buzzer')" class="card ctl" :class="{ alarm: s?.buzzer }">
        <div class="card-title">
          <span class="icon-chip"><AppIcon name="bell" :size="18" /></span>
          <h2>Còi báo động</h2>
        </div>
        <div class="hero">
          <ActuatorVisual kind="buzzer" :state="s" :size="96" />
          <div>
            <p class="state" :class="{ danger: s?.buzzer }">{{ s ? (s.buzzer ? 'Đang hú' : 'Im lặng') : '--' }}</p>
            <p v-if="device?.variant !== 'room'" class="small muted">Buzzer GPIO 27</p>
          </div>
        </div>
        <div class="seg-actions">
          <button
            v-if="s?.buzzer"
            class="btn btn-danger"
            :disabled="!canControl || busy('buzzer')"
            @click="run('buzzer', { on: false }, 'Đã tắt còi.')"
          >
            Tắt còi
          </button>
          <button
            v-else
            class="btn"
            :disabled="!canControl || busy('buzzer')"
            @click="run('buzzer', { on: true }, 'Còi đang hú thử, bấm Tắt còi để dừng.')"
          >
            Thử còi
          </button>
        </div>
        <p v-if="s?.gas_alarm" class="note warn">Tắt còi chỉ tắt âm thanh; báo động gas vẫn còn cho tới khi hết gas.</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.controls {
  display: grid;
  gap: 1rem;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  grid-auto-flow: dense;
}
.ctl {
  display: flex;
  flex-direction: column;
  gap: 0.9rem;
  transition:
    border-color 0.25s,
    box-shadow 0.25s;
}
.ctl .card-title {
  margin-bottom: 0;
}
.ctl.on {
  border-color: color-mix(in srgb, var(--primary) 40%, transparent);
  box-shadow:
    var(--shadow),
    0 0 36px -16px var(--primary);
}
.ctl.alarm {
  border-color: color-mix(in srgb, var(--danger) 60%, transparent);
  box-shadow:
    var(--shadow),
    0 0 36px -12px var(--danger);
}
.wide {
  grid-column: 1 / -1;
}
.hero {
  display: flex;
  align-items: center;
  gap: 1.1rem;
}
.hero p {
  margin: 0;
}
.state {
  font-size: 1.45rem;
  font-weight: 750;
  letter-spacing: -0.02em;
}
.state.danger {
  color: var(--danger);
}
.seg-actions {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: 1fr;
  gap: 0.5rem;
  margin-top: auto;
}
.note {
  margin: 0;
  font-size: 0.85rem;
}
.warn {
  color: var(--warning);
  font-weight: 600;
}

/* RGB */
.rgb {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 1.5rem;
  align-items: center;
}
@media (max-width: 700px) {
  .rgb {
    grid-template-columns: minmax(0, 1fr);
  }
}
.rgb-form {
  display: flex;
  flex-direction: column;
  gap: 0.9rem;
}
.presets {
  gap: 0.5rem;
}
.swatch {
  position: relative;
  width: 34px;
  height: 34px;
  padding: 0;
  border-radius: 50%;
  border: 2px solid var(--border-strong);
  background: var(--sw);
  cursor: pointer;
  transition:
    transform 0.12s,
    box-shadow 0.15s;
}
.swatch:hover:not(:disabled) {
  transform: scale(1.08);
}
.swatch.sel {
  border-color: var(--text);
  box-shadow: 0 0 14px -2px var(--sw);
}
.swatch:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.swatch.custom {
  background: conic-gradient(red, yellow, lime, cyan, blue, magenta, red);
  overflow: hidden;
}
.swatch.custom input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}
.range {
  width: 100%;
  -webkit-appearance: none;
  appearance: none;
  height: 8px;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--sw) var(--pct), var(--surface-3) var(--pct));
}
.range::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #fff;
  border: 3px solid var(--sw);
  box-shadow: 0 0 10px -2px var(--sw);
  cursor: pointer;
}
.range::-moz-range-thumb {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #fff;
  border: 3px solid var(--sw);
  cursor: pointer;
}
.range:disabled {
  opacity: 0.45;
}
</style>
