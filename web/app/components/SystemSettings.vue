<script setup lang="ts">
// "System" section: microphone, network name, state of the Pi, restart and switching off.
import type { SystemInfo } from '~/types'

const { status } = useStand()
const info = ref<SystemInfo | null>(null)
const message = ref<{ text: string, ok: boolean } | null>(null)
const phase = ref<null | 'reboot' | 'poweroff' | 'restart'>(null)   // full-page notice

async function load() {
  try {
    info.value = await $fetch<SystemInfo>('/api/system')
  }
  catch {}
}
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  load()
  timer = setInterval(() => document.visibilityState === 'visible' && !phase.value && load(), 10_000)
})
onBeforeUnmount(() => clearInterval(timer))

// ---------- microphone ----------
const mic = computed(() => {
  if (status.value.mic === 'off') return { text: tr('Off'), help: tr('Switched off with the button on the left (older stands: slider on the left).'), bad: true }
  if (status.value.no_signal) return { text: tr('No signal'), help: tr('Is the microphone or the sound card connected?'), bad: true }
  const lvl = status.value.level_db
  return { text: status.value.silent ? `${tr('On')} · ${tr('Silence')}` : tr('On'), help: lvl != null ? tr('Level {db} dBFS', { db: lvl.toFixed(0) }) : '', bad: false }
})

// ---------- name ----------
const editing = ref(false)
const newName = ref('')
const nameOk = computed(() => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(newName.value))
function editName() {
  newName.value = info.value?.name.toLowerCase() ?? ''
  editing.value = true
}
async function saveName() {
  if (!nameOk.value) return
  try {
    const r = await $fetch<{ name: string, simulated: boolean }>('/api/system/name', { method: 'PUT', body: { name: newName.value } })
    editing.value = false
    message.value = r.simulated
      ? { text: tr('Only simulated on the Mac: the name would now be "{name}".', { name: r.name }), ok: true }
      : { text: tr('The stand is now called "{name}". This page can now be reached at http://{name}.local – log in there once more.', { name: r.name }), ok: true }
    load()
  }
  catch (e: any) {
    message.value = { text: e?.data?.error ?? tr('That did not work.'), ok: false }
  }
}

// ---------- actions (click twice) ----------
const armed = ref<string | null>(null)
let armTimer: ReturnType<typeof setTimeout> | undefined
// Wi-Fi: open the setup hotspot (second click confirms)
const wifiArmed = ref(false)
let wifiTimer: ReturnType<typeof setTimeout> | undefined
async function changeWifi() {
  if (!wifiArmed.value) {
    wifiArmed.value = true
    clearTimeout(wifiTimer)
    wifiTimer = setTimeout(() => { wifiArmed.value = false }, 6000)
    return
  }
  wifiArmed.value = false
  try {
    await $fetch('/api/wifi/setup', { method: 'POST' })
    message.value = { ok: true, text: tr('Setup Wi-Fi opened – follow the steps on the display.') }
  }
  catch (e: any) {
    message.value = { ok: false, text: e?.data?.error ?? tr('The stand is not responding.') }
  }
}

async function act(kind: 'reboot' | 'poweroff' | 'restart') {
  if (armed.value !== kind) {
    armed.value = kind
    clearTimeout(armTimer)
    armTimer = setTimeout(() => (armed.value = null), 8000)
    return
  }
  armed.value = null
  const before = await instance()
  const url = { reboot: '/api/system/reboot', poweroff: '/api/system/poweroff', restart: '/api/system/restart-app' }[kind]
  try {
    const r = await $fetch<{ simulated: boolean }>(url, { method: 'POST' })
    if (r.simulated) {
      message.value = { text: tr('Only simulated on the Mac: the display shows the screen briefly and then carries on.'), ok: true }
      return
    }
    phase.value = kind
    if (kind !== 'poweroff') waitForReturn(before)
  }
  catch (e: any) {
    message.value = { text: e?.data?.error ?? tr('That did not work.'), ok: false }
  }
}

// after a restart: wait until a new program instance answers, then reload
async function instance(): Promise<string | null> {
  try {
    return (await $fetch<{ instance: string }>('/api/auth', { timeout: 2000 })).instance
  }
  catch {
    return null
  }
}
async function waitForReturn(before: string | null) {
  const started = Date.now()
  while (Date.now() - started < 5 * 60_000) {
    await new Promise(r => setTimeout(r, 1500))
    const now = await instance()
    if (now && now !== before) {
      location.reload()
      return
    }
  }
}

// ---------- display ----------
function duration(s: number) {
  const d = Math.floor(s / 86400)
  const h = Math.floor((s % 86400) / 3600)
  const m = Math.floor((s % 3600) / 60)
  if (d) return d === 1 ? tr('1 day, {h} hr', { h }) : tr('{d} days, {h} hr', { d, h })
  if (h) return tr('{h} hr {m} min', { h, m })
  return tr('{m} min', { m })
}
const gb = (b: number) => b >= 1e9 ? `${(b / 1e9).toLocaleString(locale(), { maximumFractionDigits: 1 })} GB` : `${Math.round(b / 1e6)} MB`
const power = computed(() => {
  const p = info.value?.power
  if (!p) return null
  if (p.undervoltage_now) return { text: tr('Too weak – check the power supply or cable'), bad: true }
  if (p.undervoltage_seen) return { text: tr('Was too weak at times (since the start)'), bad: true }
  if (p.throttled_now) return { text: tr('Throttled (too warm?)'), bad: true }
  return { text: tr('OK'), bad: false }
})
const details = computed(() => {
  const i = info.value
  if (!i) return []
  const rows: [string, string, boolean?][] = [[tr('Device'), i.model], [tr('System'), i.os]]
  if (i.wifi) rows.push([tr('Wi-Fi'), i.wifi.signal != null ? `${i.wifi.ssid} · ${tr('Signal')} ${i.wifi.signal} %` : i.wifi.ssid, (i.wifi.signal ?? 100) < 30])
  if (i.ip) rows.push([tr('IP address'), i.ip])
  if (i.temperature != null) rows.push([tr('Temperature'), `${i.temperature.toFixed(0)} °C`, i.temperature > 75])
  if (i.memory) rows.push([tr('Free memory'), tr('{a} of {b}', { a: gb(i.memory.available), b: gb(i.memory.total) })])
  rows.push([tr('Free storage'), tr('{a} of {b}', { a: gb(i.disk.free), b: gb(i.disk.total) }), i.disk.free < 500e6])
  if (i.uptime != null) rows.push([tr('Running for'), duration(i.uptime)])
  return rows
})
</script>

<template>
  <section v-if="info" class="card">
    <div class="row">
      <div class="label">
        <span>{{ tr('Microphone') }}</span>
        <span class="help">{{ mic.help }}</span>
      </div>
      <span class="value" :class="{ bad: mic.bad }">{{ mic.text }}</span>
    </div>

    <div class="row">
      <div class="label">
        <span>{{ tr('Network name') }}</span>
        <span class="help">http://{{ info.name.toLowerCase() }}.local</span>
      </div>
      <button v-if="!editing" class="btn" type="button" @click="editName()">
        {{ tr('Change') }}
      </button>
    </div>
    <form v-if="editing" class="row name-form" @submit.prevent="saveName()">
      <label class="visually-hidden" for="np-name">{{ tr('New name') }}</label>
      <div class="name-box">
        <input id="np-name" v-model.trim="newName" maxlength="63" autocomplete="off" spellcheck="false" autocapitalize="off">
        <span class="muted">.local</span>
      </div>
      <span class="help">{{ tr('Lower-case letters, digits and hyphens, e.g. "livingroom". Afterwards you have to log in once more at the new address.') }}</span>
      <div class="actions">
        <button class="btn primary" type="submit" :disabled="!nameOk">
          {{ tr('Save') }}
        </button>
        <button class="btn" type="button" @click="editing = false">
          {{ tr('Cancel') }}
        </button>
      </div>
    </form>

    <div class="row">
      <div class="label">
        <span>{{ tr('Wi-Fi') }}</span>
        <span class="help">{{ wifiArmed ? tr('The stand leaves this network and opens its own setup Wi-Fi. The display shows how to go on.') : (info.wifi?.ssid ?? tr('Not connected by Wi-Fi')) }}</span>
      </div>
      <button class="btn" :class="{ danger: wifiArmed }" type="button" @click="changeWifi()">
        {{ wifiArmed ? tr('Really change?') : tr('Change network') }}
      </button>
    </div>

    <div v-if="power" class="row">
      <span class="label">{{ tr('Power supply') }}</span>
      <span class="value" :class="{ bad: power.bad }">{{ power.text }}</span>
    </div>

    <details class="row more">
      <summary>{{ tr('More details') }}</summary>
      <dl>
        <template v-for="[k, v, bad] in details" :key="k">
          <dt>{{ k }}</dt>
          <dd :class="{ bad }">
            {{ v }}
          </dd>
        </template>
      </dl>
    </details>

    <p v-if="message" class="row msg" :class="{ bad: !message.ok }" role="status">
      {{ message.text }}
    </p>

    <div class="row buttons">
      <button v-if="info.can_restart_app" class="btn" :class="{ danger: armed === 'restart' }" type="button" @click="act('restart')">
        {{ armed === 'restart' ? tr('Really?') : tr('Restart display') }}
      </button>
      <button class="btn" :class="{ danger: armed === 'reboot' }" type="button" @click="act('reboot')">
        {{ armed === 'reboot' ? tr('Really restart?') : tr('Restart') }}
      </button>
      <button class="btn" :class="{ danger: armed === 'poweroff' }" type="button" @click="act('poweroff')">
        {{ armed === 'poweroff' ? tr('Really switch off?') : tr('Switch off') }}
      </button>
    </div>
  </section>

  <Teleport to="body">
    <div v-if="phase" class="phase" role="alertdialog" aria-live="assertive">
      <div v-if="phase === 'poweroff'">
        <h2>{{ tr('Switched off') }}</h2>
        <p>{{ tr('Wait until the display is dark before you pull the plug. Press the button on the right to switch on.') }}</p>
      </div>
      <div v-else>
        <h2>{{ phase === 'reboot' ? tr('Restarting …') : tr('Display restarting …') }}</h2>
        <p>{{ phase === 'reboot' ? tr('This page reloads by itself as soon as the stand is back (about a minute).') : tr('This page reloads by itself as soon as the stand is back.') }}</p>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.value { color: var(--muted); text-align: right; }
.value.bad, dd.bad, .msg.bad { color: var(--danger); }
.name-form { display: grid; gap: 8px; }
.name-box { display: flex; align-items: center; gap: 4px; background: var(--fill); border-radius: 12px; padding-right: 14px; }
.name-box:focus-within { outline: 3px solid var(--accent); }
.name-box input { flex: 1; min-width: 0; font: inherit; color: inherit; background: transparent; border: 0; padding: 12px 14px; }
.name-box input:focus { outline: none; }
.help { color: var(--muted); font-size: 13px; }
.actions { display: flex; gap: 8px; }
.btn:disabled { opacity: 0.45; cursor: default; }
.btn.danger { background: var(--danger); color: #fff; }
.more { display: block; }
.more summary { cursor: pointer; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 6px 16px; margin: 12px 0 0; font-size: 14px; }
dt { color: var(--muted); }
dd { margin: 0; text-align: right; }
.msg { margin: 0; font-size: 14px; color: var(--ok); }
.buttons { flex-wrap: wrap; justify-content: flex-end; }
.phase {
  position: fixed; inset: 0; z-index: 10; display: grid; place-items: center; padding: 24px;
  background: var(--bg); text-align: center;
}
.phase h2 { font-size: 28px; text-transform: none; letter-spacing: -0.01em; color: var(--text); margin: 0 0 8px; }
.phase p { color: var(--muted); max-width: 420px; margin: 0 auto; }
</style>
