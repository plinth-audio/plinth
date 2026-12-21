<script setup lang="ts">
// Wi-Fi setup in the stand's own hotspot (app/plinth/wifi.py): choose a network, enter its password.
// The phone loses the connection to the stand right after sending – the display shows the result.
interface Net { ssid: string, signal: number, secure: boolean }
const props = defineProps<{ info: { networks: Net[], error: string | null, target: string | null } }>()

const COUNTRIES = ['DE', 'AT', 'CH', 'NL', 'BE', 'LU', 'FR', 'IT', 'ES', 'PT', 'GB', 'IE', 'DK', 'SE', 'NO', 'FI',
  'PL', 'CZ', 'SK', 'HU', 'SI', 'HR', 'GR', 'US', 'CA', 'MX', 'BR', 'AU', 'NZ', 'JP', 'KR', 'CN', 'TW', 'IN', 'ZA']
const region = (navigator.language.split('-')[1] ?? '').toUpperCase()
const country = ref(COUNTRIES.includes(region) ? region : 'DE')
const names = computed(() => {
  let dn: Intl.DisplayNames | null = null
  try { dn = new Intl.DisplayNames([locale()], { type: 'region' }) }
  catch {}
  return COUNTRIES.map(c => ({ code: c, name: dn?.of(c) ?? c })).sort((a, b) => a.name.localeCompare(b.name, locale()))
})
const choosingCountry = ref(false)

const ERRORS: Record<string, string> = {
  'wrong-password': 'The password for “{ssid}” is not right.',
  'not-found': 'The stand could not find “{ssid}”.',
  'failed': 'Connecting to “{ssid}” did not work.',
}
const errorText = computed(() => props.info.error ? tr(ERRORS[props.info.error] ?? ERRORS.failed!, { ssid: props.info.target ?? '' }) : null)

const selected = ref<string | null>(props.info.error ? props.info.target : null)
const hidden = ref(false)
const hiddenName = ref('')
const password = ref('')
const busy = ref(false)
const sent = ref<string | null>(null)
const message = ref<string | null>(null)

function pick(n: Net | null) {
  hidden.value = n === null
  selected.value = n ? n.ssid : null
  password.value = ''
  message.value = null
}
const net = computed(() => props.info.networks.find(n => n.ssid === selected.value) ?? null)
const needsPassword = computed(() => hidden.value || (net.value?.secure ?? true))
const problem = computed(() => {
  if (hidden.value && !hiddenName.value.trim()) return tr('Enter the name of the network')
  if (needsPassword.value && password.value.length < 8) return tr('Wi-Fi passwords have 8 to 63 characters')
  return null
})

async function connect() {
  if (problem.value || busy.value) return
  const ssid = hidden.value ? hiddenName.value.trim() : selected.value!
  busy.value = true
  message.value = null
  try {
    await $fetch('/api/wifi/portal/connect', {
      method: 'POST',
      body: { ssid, password: needsPassword.value ? password.value : '', hidden: hidden.value, country: country.value },
    })
    sent.value = ssid
  }
  catch (e: any) {
    message.value = e?.data?.error ?? tr('The stand is not responding.')
  }
  finally {
    busy.value = false
  }
}
const bars = (s: number) => s >= 67 ? 3 : s >= 34 ? 2 : 1
</script>

<template>
  <div class="setup">
    <div class="panel">
      <span class="logo" role="img" aria-label="plinth" />

      <template v-if="sent">
        <h1>{{ tr('The stand is connecting') }}</h1>
        <p class="muted">
          {{ tr('Your phone is disconnected from the stand now and goes back to your usual Wi-Fi.') }}
        </p>
        <p class="muted">
          {{ tr('The display shows in a moment whether it worked, and the address of the stand.') }}
        </p>
      </template>

      <template v-else>
        <p v-if="errorText" class="error" role="alert">
          {{ errorText }}
        </p>
        <h1>{{ tr('Set up Wi-Fi') }}</h1>
        <p class="muted">
          {{ tr('Choose the network your stand should connect to.') }}
        </p>

        <form class="list" @submit.prevent="connect">
          <div v-for="n in info.networks" :key="n.ssid" class="net" :class="{ on: selected === n.ssid && !hidden }">
            <button type="button" class="pick" :aria-expanded="selected === n.ssid && !hidden" @click="pick(n)">
              <span class="sig" :aria-label="tr('Signal {n} of 3', { n: bars(n.signal) })">
                <i v-for="b in 3" :key="b" :class="{ lit: b <= bars(n.signal) }" />
              </span>
              <span class="name">{{ n.ssid }}</span>
              <span v-if="n.secure" class="lock" :aria-label="tr('With password')">
                <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor" /><path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" fill="none" stroke="currentColor" stroke-width="1.5" /></svg>
              </span>
            </button>
            <div v-if="selected === n.ssid && !hidden" class="form">
              <PasswordField v-if="n.secure" v-model="password" :label="tr('Wi-Fi password')" autocomplete="off" autofocus />
              <button class="btn primary" type="submit" :disabled="!!problem || busy">
                {{ busy ? tr('One moment …') : tr('Connect') }}
              </button>
            </div>
          </div>
          <p v-if="!info.networks.length" class="muted empty">
            {{ tr('No networks found. Enter the name of your network by hand.') }}
          </p>

          <div class="net" :class="{ on: hidden }">
            <button type="button" class="pick other" :aria-expanded="hidden" @click="pick(null)">
              {{ tr('Other network (hidden) …') }}
            </button>
            <div v-if="hidden" class="form">
              <label class="field">
                <span>{{ tr('Name of the network') }}</span>
                <input v-model="hiddenName" maxlength="32" autocomplete="off" autocapitalize="off" spellcheck="false">
              </label>
              <PasswordField v-model="password" :label="tr('Wi-Fi password')" autocomplete="off" />
              <button class="btn primary" type="submit" :disabled="!!problem || busy">
                {{ busy ? tr('One moment …') : tr('Connect') }}
              </button>
            </div>
          </div>
        </form>

        <p v-if="message" class="error" role="alert">
          {{ message }}
        </p>

        <p class="country muted">
          <template v-if="!choosingCountry">
            {{ tr('Country') }}: {{ names.find(c => c.code === country)?.name }} ·
            <button type="button" class="link" @click="choosingCountry = true">{{ tr('change') }}</button>
          </template>
          <select v-else v-model="country" :aria-label="tr('Country')" @change="choosingCountry = false">
            <option v-for="c in names" :key="c.code" :value="c.code">{{ c.name }}</option>
          </select>
        </p>
      </template>
    </div>
  </div>
</template>

<style scoped>
.setup { min-height: 100vh; display: grid; place-items: start center; padding: 28px 16px; }
.panel { width: min(440px, 100%); display: grid; gap: 14px; }
.logo { display: block; height: 26px; aspect-ratio: 3871 / 1080; background: currentColor; margin-bottom: 8px;
  mask: url('/logo.svg') no-repeat left center / contain; -webkit-mask: url('/logo.svg') no-repeat left center / contain; }
h1 { margin: 0; font-size: 22px; }
p { margin: 0; }
.error { color: var(--danger); font-size: 14px; }
.list { border: 1px solid var(--line); border-radius: 14px; overflow: hidden; }
.net { border-bottom: 1px solid var(--line); }
.net:last-child { border-bottom: 0; }
.net.on { background: var(--fill); }
.pick { all: unset; box-sizing: border-box; width: 100%; display: flex; align-items: center; gap: 12px; padding: 14px; cursor: pointer; font-size: 16px; }
.pick:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.pick.other { color: var(--accent); font-size: 15px; }
.name { flex: 1; overflow-wrap: anywhere; }
.on .name { font-weight: 600; }
.lock { color: var(--muted); display: flex; }
.sig { display: flex; align-items: flex-end; gap: 2px; height: 14px; }
.sig i { width: 4px; border-radius: 1px; background: var(--line); }
.sig i:nth-child(1) { height: 5px; } .sig i:nth-child(2) { height: 9px; } .sig i:nth-child(3) { height: 14px; }
.sig i.lit { background: currentColor; }
.form { display: grid; gap: 10px; padding: 0 14px 14px; }
.field { display: grid; gap: 6px; font-size: 14px; }
.field input { font: inherit; font-size: 16px; padding: 10px 12px; border-radius: 10px; border: 1px solid var(--line); background: var(--bg); color: inherit; }
.btn { padding: 11px 16px; font-size: 16px; }
.btn:disabled { opacity: 0.45; cursor: default; }
.empty { padding: 14px; font-size: 14px; }
.country { font-size: 13px; }
.link { all: unset; color: var(--accent); cursor: pointer; }
.country select { font: inherit; }
</style>
