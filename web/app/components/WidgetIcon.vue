<script setup lang="ts">
// Icon per widget type. Unknown ones (from plugins) get a neutral puzzle piece.
const props = defineProps<{ type: string, size?: number }>()

const PATHS: Record<string, string> = {
  spectrum: 'M5 22V14M10 22V6M15 22V10M20 22V4M25 22V16',
  vfd: 'M5 23h3M5 18h3M5 13h3M12.5 23h3M12.5 18h3M12.5 13h3M12.5 8h3M20 23h3M20 18h3',
  xmas: 'M14 3l5 7h-3l5 6h-3l4 6H6l4-6H7l5-6H9zM14 22v4',
  ledtext: 'M4 8v.01M9 8v.01M14 8v.01M4 14v.01M9 14v.01M14 14v.01M19 14v.01M24 14v.01M4 20v.01M14 20v.01M24 20v.01M24 8v.01',
  waveform: 'M2 14c2.5 0 2.5-8 5-8s2.5 16 5 16 2.5-12 5-12 2.5 8 5 8 2.5-4 4-4',
  vu: 'M4 19a10 10 0 0 1 20 0M14 19l5-8',
  cover: 'M7 4h14a3 3 0 0 1 3 3v14a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3zM14 10a4 4 0 1 0 0 8 4 4 0 0 0 0-8z',
  title: 'M5 10h18M5 16h12',
  progress: 'M4 14h20',
  clock: 'M14 4a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM14 8v6l4 2',
  track: 'M4 7h8v14H4zM16 10h8M16 15h6',
  notify: 'M8 18v-6a6 6 0 0 1 12 0v6l2 3H6zM12 24h4',
  ambient: 'M4 18c3-6 6-6 9 0s6 6 9 0M4 11c3-6 6-6 9 0s6 6 9 0',
  fill: 'M5 5h18v18H5zM9 23 23 9M5 17 17 5M15 23l8-8',
  timeline: 'M3 14h2M7 11v6M10 8v12M13 10v8M16 6v16M19 12v4M22 14h3',
  spectrogram: 'M4 6h4M11 6h3M18 6h6M4 11h7M14 11h4M21 11h3M4 16h2M9 16h9M21 16h3M4 21h5M12 21h3M18 21h6',
  beat: 'M14 7a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM14 2v2M14 24v2M2 14h2M24 14h2',
  mosaic: 'M4 4h8v8H4zM16 4h8v8h-8zM4 16h8v8H4zM16 16h8v8h-8z',
  indicator: 'M7 10a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM21 10a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM14 10v4M14 17v.5',
  turntable: 'M13 5a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM13 11a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM24 3v9l-4 6',
}
const FALLBACK = 'M10 5h8v4a2 2 0 1 0 0 4v6h-4a2 2 0 1 0-4 0H5v-6a2 2 0 1 0 0-4V5z'
const d = computed(() => PATHS[props.type] ?? FALLBACK)
</script>

<template>
  <svg
    :width="size ?? 24"
    :height="size ?? 24"
    viewBox="0 0 28 28"
    fill="none"
    stroke="currentColor"
    stroke-width="2.2"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="d" />
    <path v-if="type === 'progress'" d="M4 14h9" stroke-width="3.2" />
  </svg>
</template>
