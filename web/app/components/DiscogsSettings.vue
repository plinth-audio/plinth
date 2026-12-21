<script setup lang="ts">
// "Discogs" section: connect your own record collection (for the "Discogs collection" widget).
// Discogs wants a personal token for every request; the stand reads the user name from it.
interface DiscogsInfo {
  connected: boolean
  username: string
  records: number
  covers: number
  last_sync: number
  syncing: boolean
  progress: string
  error: string
}

const info = ref<DiscogsInfo | null>(null)
const token = ref('')
const busy = ref(false)
const failure = ref<string | null>(null)
const confirming = ref(false)

async function load() {
  try {
    info.value = await $fetch<DiscogsInfo>('/api/discogs')
  }
  catch {
    failure.value = tr('The Discogs status could not be loaded.')
  }
}
onMounted(load)
// while syncing, look every 3 s
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  timer = setInterval(() => {
    if (info.value?.syncing && document.visibilityState === 'visible') load()
  }, 3000)
})
onBeforeUnmount(() => clearInterval(timer))

async function call(fn: () => Promise<DiscogsInfo>) {
  busy.value = true
  failure.value = null
  try {
    info.value = await fn()
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('That did not work.')
  }
  finally {
    busy.value = false
  }
}
const connect = () => call(async () => {
  const r = await $fetch<DiscogsInfo>('/api/discogs', { method: 'PUT', body: { token: token.value } })
  token.value = ''
  return r
})
const sync = () => call(() => $fetch<DiscogsInfo>('/api/discogs/sync', { method: 'POST' }))
function disconnect() {
  if (!confirming.value) { confirming.value = true; return }
  confirming.value = false
  call(() => $fetch<DiscogsInfo>('/api/discogs', { method: 'DELETE' }))
}

const statusText = computed(() => {
  const i = info.value
  if (!i) return ''
  if (i.syncing && i.progress) return i.progress
  if (i.syncing) return tr('Syncing …')
  const parts = [i.records === 1 ? tr('1 record') : tr('{n} records', { n: i.records })]
  if (i.covers < i.records) parts.push(tr('{n} with cover', { n: i.covers }))
  if (i.last_sync) {
    const d = new Date(i.last_sync * 1000)
    parts.push(tr('synced {when}', { when: d.toLocaleString(locale(), { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) }))
  }
  return parts.join(' · ')
})
</script>

<template>
  <section id="discogs" class="card">
    <template v-if="info?.connected">
      <div class="row">
        <div class="label">
          <strong>{{ tr('Connected as {user}', { user: info.username }) }}</strong>
          <span class="help" role="status">{{ statusText }}</span>
        </div>
        <button type="button" class="btn" :disabled="busy || info.syncing" @click="sync">
          {{ tr('Sync now') }}
        </button>
      </div>
      <p v-if="info.error" class="row warn">
        {{ info.error }}
      </p>
      <div class="row">
        <span class="label help">
          {{ tr('To show it: put the "Discogs collection" widget into a view, e.g. into the layout for idle times – or add a new view with the "My collection" template.') }}
        </span>
        <button type="button" class="btn" :class="{ danger: confirming }" :disabled="busy" @click="disconnect">
          {{ confirming ? tr('Really disconnect?') : tr('Disconnect') }}
        </button>
      </div>
    </template>

    <form v-else-if="info" class="connect" @submit.prevent="connect">
      <div class="label">
        <strong>{{ tr('Connect your Discogs collection') }}</strong>
        <span class="help">
          {{ tr('Then the stand shows the covers of your records, for example when no music is playing. You need a personal token from Discogs for this: log in on discogs.com, open') }}
          <a href="https://www.discogs.com/settings/developers" target="_blank" rel="noopener">{{ tr('Settings → Developers') }}</a>,
          {{ tr('choose "Generate new token" and paste it here.') }}
        </span>
      </div>
      <PasswordField v-model="token" :label="tr('Personal token')" autocomplete="off" />
      <div>
        <button type="submit" class="btn primary" :disabled="busy || token.trim().length < 20">
          {{ busy ? tr('Connecting …') : tr('Connect') }}
        </button>
      </div>
    </form>
    <p v-if="failure" class="row warn" role="alert">
      {{ failure }}
    </p>
  </section>
</template>

<style scoped>
.connect { display: flex; flex-direction: column; gap: 12px; padding: 16px; }
.connect .help { display: block; color: var(--muted); font-size: 13px; margin-top: 2px; }
.connect a { color: var(--accent); }
.warn { color: var(--danger); font-size: 14px; margin: 0; }
.btn.danger { background: var(--danger); color: #fff; }
.btn:disabled { opacity: 0.5; cursor: default; }
</style>
