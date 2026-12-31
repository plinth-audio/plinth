<script setup lang="ts">
// "Devices" area: lights with WLED in the same network (app/plinth/devices.py). The stand finds them, passes on/off,
// effect and brightness on and links to the device's own page for everything else.
// Only asks while the area is open: every request makes the stand ask the devices.
import type { SettingSchema, SettingValue } from '~/types'

interface Device {
  id: string
  title: string
  address: string
  version: string
  cube: string | null // plinth cube: version of its own effects
  online: boolean | null // null = not asked yet
  seen: number
  on: boolean
  brightness: number
  effect: number
  signal: number
  power: number
  colors: 'own' | 'view' | 'cover' | null // where it takes its colours from; null = cannot take any
  music: 'receiving' | 'waiting' | 'off' | null // null = this device has no sound effects
}
interface DevicesInfo { searching: boolean, devices: Device[] }
type Change = Partial<Pick<Device, 'on' | 'brightness' | 'effect' | 'colors'>>

const props = defineProps<{ active: boolean }>()
const { state, setGlobal } = useStand()

const info = ref<DevicesInfo | null>(null)
const effects = ref<Record<string, [number, string, boolean][]>>({})
const failure = ref<string | null>(null)
const forgetting = ref<string | null>(null)

const sending = computed(() => !!state.value?.settings.globals.wled)
const sendSetting = computed(() => state.value?.global_schema.find(g => g.key === 'wled'))

let timer: ReturnType<typeof setTimeout> | undefined
let round = 0
const queue = new Map<string, Change>()
const busy = new Set<string>()

async function load() {
  clearTimeout(timer)
  if (!props.active || document.visibilityState !== 'visible') return
  const mine = ++round
  try {
    const r = await $fetch<DevicesInfo>('/api/devices')
    // a change under way knows better than this answer
    if (mine === round && !busy.size) {
      info.value = r
      failure.value = null
    }
    for (const d of r.devices) if (d.online && !effects.value[d.id]) loadEffects(d.id)
  }
  catch {
    failure.value = tr('The devices could not be loaded.')
  }
  if (mine === round) timer = setTimeout(load, !info.value || info.value.searching || info.value.devices.some(d => d.online === null) ? 700 : 3000)
}
async function loadEffects(id: string) {
  effects.value[id] = []
  try {
    effects.value[id] = (await $fetch<{ effects: [number, string, boolean][] }>(`/api/devices/${id}/effects`)).effects
  }
  catch {
    delete effects.value[id] // the next round tries again
  }
}
watch(() => props.active, load)
onMounted(() => { load(); document.addEventListener('visibilitychange', load) })
onBeforeUnmount(() => { clearTimeout(timer); round++; document.removeEventListener('visibilitychange', load) })

// show at once, then send; while a request is under way only the newest value waits
async function change(d: Device, what: Change) {
  Object.assign(d, what)
  queue.set(d.id, { ...queue.get(d.id), ...what })
  if (busy.has(d.id)) return
  busy.add(d.id)
  let answer: DevicesInfo | null = null
  try {
    while (queue.has(d.id)) {
      const body = queue.get(d.id)!
      queue.delete(d.id)
      answer = await $fetch<DevicesInfo>(`/api/devices/${d.id}`, { method: 'PATCH', body })
    }
    failure.value = null
  }
  catch (e: any) {
    queue.delete(d.id)
    failure.value = `${d.title}: ${e?.data?.error ?? tr('That did not work.')}`
  }
  busy.delete(d.id)
  if (answer && !busy.size) info.value = answer
  load()
}
async function search() {
  try {
    info.value = await $fetch<DevicesInfo>('/api/devices/search', { method: 'POST' })
  }
  catch {
    failure.value = tr('The devices could not be loaded.')
  }
  load()
}
async function forget(d: Device) {
  if (forgetting.value !== d.id) { forgetting.value = d.id; return }
  forgetting.value = null
  info.value = await $fetch<DevicesInfo>(`/api/devices/${d.id}`, { method: 'DELETE' }).catch(() => info.value)
}

// ---------- texts ----------
function statusText(d: Device) {
  if (d.online === null) return tr('Checking …')
  if (!d.online) {
    const when = new Date(d.seen * 1000)
    const today = when.toDateString() === new Date().toDateString()
    return tr('Not reachable · last seen {when}', { when: when.toLocaleString(locale(), { ...(today ? {} : { day: 'numeric', month: 'short' }), hour: '2-digit', minute: '2-digit' }) })
  }
  if (!d.on) return tr('Off')
  if (d.music === 'receiving') return sending.value ? tr('Follows the music') : tr('Gets music from another device')
  if (d.music === 'waiting') return sending.value ? tr('Waiting for the music') : tr('On · the stand sends no music')
  if (d.music === 'off') return tr('On · not set to receive music')
  return tr('On')
}
function facts(d: Device) {
  const wifi = d.signal >= 60 ? tr('Wi-Fi good') : d.signal >= 35 ? tr('Wi-Fi medium') : tr('Wi-Fi weak')
  return [wifi, d.power ? tr('about {n} mA', { n: d.power }) : '', `WLED ${d.version}`].filter(Boolean).map(x => x.replaceAll(' ', '\u00A0')).join(' · ')
}

// ---------- controls (same look as all other settings) ----------
function effectSetting(d: Device): SettingSchema | null {
  const list = effects.value[d.id]
  if (!list?.length) return null
  const own = list.every(e => e[1].startsWith('plinth '))
  const options = [...list]
    .sort((a, b) => own ? 0 : Number(b[2]) - Number(a[2]) || a[1].localeCompare(b[1]))
    .map(e => ({ value: String(e[0]), label: own ? tr(e[1].slice(7)) : `${e[2] ? '♪ ' : ''}${e[1]}` }))
  // chosen in the device's own page
  if (!list.some(e => e[0] === d.effect)) options.push({ value: String(d.effect), label: tr('Another effect') })
  return { key: 'effect', label: tr('Effect'), type: 'choice', default: '', min: null, max: null, step: null, unit: '', options, help: '' }
}
const brightnessSetting = computed<SettingSchema>(() => (
  { key: 'brightness', label: tr('Brightness'), type: 'range', default: 100, min: 1, max: 100, step: 1, unit: '%', options: [], help: '' }))
const colorHelp = computed(() => ({
  own: '',
  view: tr('Takes the colors of the view on the display, also when you switch to another view. Views without a color choice leave the light its own colors.'),
  cover: tr('Takes the colors of the cover with every new song. Without a song the light shows its own colors.'),
}))
function colorSetting(d: Device): SettingSchema {
  const options = [{ value: 'own', label: tr('Its own') }, { value: 'view', label: tr('View') }, { value: 'cover', label: tr('Cover') }]
  return { key: 'colors', label: tr('Colors'), type: 'choice', default: 'own', min: null, max: null, step: null, unit: '', options, help: colorHelp.value[d.colors ?? 'own'] }
}
function setEffect(d: Device, v: SettingValue) {
  const n = Number(v)
  if (n !== d.effect) change(d, { effect: n })
}
</script>

<template>
  <div>
    <h2 id="devices">{{ tr('Devices') }}</h2>
    <p v-if="failure" class="card row warn" role="alert">
      {{ failure }}
    </p>

    <section v-for="d in info?.devices ?? []" :key="d.id" class="card device" :class="{ away: !d.online }" :aria-label="d.title">
      <div class="row">
        <span class="dot" :class="{ on: d.online && d.on }" />
        <div class="label">
          <strong>{{ d.title }}</strong>
          <span class="help" role="status">{{ statusText(d) }}</span>
        </div>
        <AppSwitch v-if="d.online" :label="tr('Switch {name} on', { name: d.title })" :model-value="d.on" @update:model-value="change(d, { on: $event })" />
        <button v-else-if="d.online === false" type="button" class="btn" :class="{ danger: forgetting === d.id }" @click="forget(d)">
          {{ forgetting === d.id ? tr('Really remove?') : tr('Remove') }}
        </button>
      </div>
      <template v-if="d.online && d.on">
        <SettingField v-if="effectSetting(d)" :setting="effectSetting(d)!" :value="String(d.effect)" @change="setEffect(d, $event)" />
        <SettingField v-if="d.colors !== null" :setting="colorSetting(d)" :value="d.colors" @change="change(d, { colors: $event as 'own' | 'view' | 'cover' })" />
        <SettingField :setting="brightnessSetting" :value="d.brightness" @change="change(d, { brightness: $event as number })" />
      </template>
      <div v-if="d.online" class="row">
        <span class="label help">{{ facts(d) }}</span>
        <a class="btn" :href="`http://${d.address}/`" target="_blank" rel="noopener noreferrer" :aria-label="tr('Open the page of {name}', { name: d.title })">
          {{ tr('Open') }} <span aria-hidden="true">↗</span>
        </a>
      </div>
    </section>

    <section class="card">
      <div class="row">
        <div class="label" role="status" aria-live="polite">
          {{ info?.searching || !info ? tr('Looking for devices …') : info.devices.length ? tr('Something missing?') : tr('No devices found') }}
          <span class="help">{{ tr('Lights with WLED in the same network appear here by themselves, for example plinth cubes.') }}</span>
        </div>
        <button type="button" class="btn" :disabled="info?.searching" @click="search">
          {{ tr('Search again') }}
        </button>
      </div>
    </section>

    <template v-if="sendSetting">
      <h2 id="lights">{{ tr('Music for lights') }}</h2>
      <section class="card">
        <SettingField :setting="sendSetting" :value="state?.settings.globals.wled" @change="setGlobal('wled', $event)" />
      </section>
    </template>
  </div>
</template>

<style scoped>
.device { margin-bottom: 12px; }
.dot { flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--fill); }
.dot.on { background: var(--ok); }
.away strong { color: var(--muted); }
a.btn { text-decoration: none; color: inherit; white-space: nowrap; }
.btn { flex: none; }
.btn.danger { background: var(--danger); color: #fff; }
.btn:disabled { opacity: 0.5; cursor: default; }
.warn { color: var(--danger); font-size: 14px; margin: 0 0 12px; }
</style>
