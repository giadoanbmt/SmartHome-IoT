<script setup lang="ts">
import { computed } from 'vue'
import type { DeviceState } from '@/api/types'

/** Animated pictogram of an actuator, driven only by the device-reported state. */
const props = defineProps<{
  kind: 'door' | 'relay' | 'rgb' | 'buzzer'
  state: DeviceState | null
  size?: number
  /** Lamp colour to paint instead of `state.rgb` / the white auto light (e.g. a 3-LED lamp's real LED colour). */
  lampColor?: string
}>()

const s = computed(() => props.state)
const doorAngle = computed(() => {
  const st = s.value
  if (!st) return 0
  if (typeof st.door_angle === 'number') return Math.max(0, Math.min(90, st.door_angle))
  return st.door === 'open' ? 90 : st.door === 'moving' ? 45 : 0
})
const lampColor = computed(() => props.lampColor ?? (s.value?.yard_light ? '#ffffff' : (s.value?.rgb ?? '#000000')))
const lampOn = computed(() => !!s.value && (s.value.yard_light || s.value.rgb_brightness > 0) && lampColor.value !== '#000000')
const lampLevel = computed(() => (s.value?.yard_light ? 1 : (s.value?.rgb_brightness ?? 0) / 100))
</script>

<template>
  <div class="vis" :style="{ '--size': `${size ?? 64}px` }" aria-hidden="true">
    <!-- Gate: the leaf swings with door_angle (0 closed … 90 open) -->
    <svg v-if="kind === 'door'" viewBox="0 0 64 64" :class="{ active: !!s?.door && s.door !== 'closed' }">
      <rect class="frame" x="8" y="8" width="48" height="50" rx="3" />
      <g class="leaf" :style="{ transform: `perspective(120px) rotateY(${-doorAngle * 0.8}deg)` }">
        <rect x="10" y="10" width="44" height="46" rx="2" />
        <line x1="21" y1="12" x2="21" y2="54" />
        <line x1="32" y1="12" x2="32" y2="54" />
        <line x1="43" y1="12" x2="43" y2="54" />
      </g>
      <line class="ground" x1="2" y1="60" x2="62" y2="60" />
    </svg>

    <!-- Fan: blades spin while the relay is on -->
    <svg v-else-if="kind === 'relay'" viewBox="0 0 64 64" :class="{ active: s?.relay }">
      <circle class="ring" cx="32" cy="32" r="28" />
      <g class="blades" :class="{ spinning: s?.relay }">
        <path d="M32 32c-2-9 0-18 6-19 5-1 6 6 2 11-2 3-5 6-8 8z" />
        <path d="M32 32c-2-9 0-18 6-19 5-1 6 6 2 11-2 3-5 6-8 8z" transform="rotate(120 32 32)" />
        <path d="M32 32c-2-9 0-18 6-19 5-1 6 6 2 11-2 3-5 6-8 8z" transform="rotate(240 32 32)" />
      </g>
      <circle class="hub" cx="32" cy="32" r="4" />
    </svg>

    <!-- Lamp: glows with the reported colour and brightness -->
    <div v-else-if="kind === 'rgb'" class="lamp" :class="{ active: lampOn }" :style="{ '--lamp': lampColor, '--level': lampLevel }">
      <span class="orb" />
    </div>

    <!-- Buzzer: shakes and emits waves while sounding -->
    <svg v-else viewBox="0 0 64 64" :class="{ active: s?.buzzer, alarm: s?.buzzer }">
      <g class="bell">
        <path d="M20 42V29a12 12 0 0 1 24 0v13l4 5H16z" />
        <path d="M28 51a4 4 0 0 0 8 0" />
      </g>
      <g v-if="s?.buzzer" class="waves">
        <path d="M10 22a22 22 0 0 0 0 20" />
        <path d="M54 22a22 22 0 0 1 0 20" />
        <path d="M4 17a30 30 0 0 0 0 30" />
        <path d="M60 17a30 30 0 0 1 0 30" />
      </g>
    </svg>
  </div>
</template>

<style scoped>
.vis {
  width: var(--size);
  height: var(--size);
  display: grid;
  place-items: center;
  flex: none;
}
svg {
  width: 100%;
  height: 100%;
  overflow: visible;
  fill: none;
  stroke: var(--faint);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
  transition: stroke 0.3s;
}
svg.active {
  stroke: var(--primary);
  filter: drop-shadow(0 0 6px color-mix(in srgb, var(--primary) 55%, transparent));
}
svg.alarm {
  stroke: var(--danger);
  filter: drop-shadow(0 0 8px var(--danger));
}

/* gate */
.frame {
  stroke-dasharray: 3 3;
}
.leaf {
  transform-origin: 10px 33px;
  transition: transform 0.9s cubic-bezier(0.3, 0.7, 0.2, 1);
}
.leaf rect {
  fill: color-mix(in srgb, currentColor 0%, transparent);
}
.active .leaf rect {
  fill: var(--primary-soft);
}
.ground {
  stroke-width: 1.5;
  opacity: 0.6;
}

/* fan */
.ring {
  stroke-width: 1.5;
  opacity: 0.6;
}
.blades {
  transform-origin: 32px 32px;
}
.blades path {
  fill: color-mix(in srgb, var(--faint) 25%, transparent);
}
.active .blades path {
  fill: var(--primary-soft);
}
.spinning {
  animation: spin 0.9s linear infinite;
}
.hub {
  fill: currentColor;
}

/* lamp */
.lamp {
  width: 78%;
  height: 78%;
  border-radius: 50%;
  display: grid;
  place-items: center;
  border: 2px solid var(--border-strong);
  background: var(--surface-3);
  transition:
    background 0.3s,
    box-shadow 0.3s;
}
.orb {
  width: 58%;
  height: 58%;
  border-radius: 50%;
  background: var(--surface-solid);
  transition:
    background 0.3s,
    box-shadow 0.3s;
}
.lamp.active {
  border-color: color-mix(in srgb, var(--lamp) 70%, transparent);
  background: radial-gradient(circle, color-mix(in srgb, var(--lamp) 35%, transparent), transparent 70%);
  box-shadow: 0 0 calc(10px + 30px * var(--level)) calc(2px * var(--level)) color-mix(in srgb, var(--lamp) calc(25% + 45% * var(--level)), transparent);
}
.lamp.active .orb {
  background: var(--lamp);
  opacity: calc(0.45 + 0.55 * var(--level));
  box-shadow: 0 0 16px var(--lamp);
}

/* buzzer */
.bell {
  transform-origin: 32px 18px;
}
.alarm .bell {
  animation: ring 0.35s ease-in-out infinite alternate;
}
.waves {
  animation: blink 0.8s ease-in-out infinite;
}
@keyframes ring {
  from {
    transform: rotate(-10deg);
  }
  to {
    transform: rotate(10deg);
  }
}
</style>
