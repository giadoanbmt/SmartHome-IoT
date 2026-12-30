import { ref, watch, type Ref } from 'vue'
import { api } from '@/api/client'
import type { AlertRule, DeviceConfigStatus } from '@/api/types'

/** Firmware defaults, used until the server answers (or if it is an older version without /config). */
const DEFAULTS = { gas: 1500, presenceCm: 30, tempC: 35 as number | null, humidity: 85 as number | null }

/** Reference values for gauges: gas/presence from the device config, temperature/humidity from alert rules. */
export function useThresholds(deviceId: Ref<string | undefined>, configVersion?: Ref<number | undefined>) {
  const t = ref({ ...DEFAULTS })

  async function load(id: string): Promise<void> {
    const [cfg, rules] = await Promise.allSettled([
      api<DeviceConfigStatus>(`/devices/${encodeURIComponent(id)}/config`),
      api<AlertRule[]>('/alert-rules'),
    ])
    if (cfg.status === 'fulfilled') {
      t.value.gas = cfg.value.config.gas_threshold
      t.value.presenceCm = cfg.value.config.presence_distance_cm
    }
    if (rules.status === 'fulfilled') {
      const by = Object.fromEntries(rules.value.map((r) => [r.kind, r]))
      t.value.tempC = by.high_temp?.enabled ? by.high_temp.threshold : null
      t.value.humidity = by.high_humidity?.enabled ? by.high_humidity.threshold : null
    }
  }

  // Reload when the device reports a new config version (someone saved settings).
  watch([deviceId, () => configVersion?.value], ([id]) => id && void load(id), { immediate: true })
  return t
}
