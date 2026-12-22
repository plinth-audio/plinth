<script setup lang="ts">
// "Plugins" section: upload your own or shared widgets (.zip or .py), switch them on/off, remove them.
// New widgets appear right away, without a restart (the display reloads the effects).
import type { PluginInfo, PluginsState } from '~/types'

const { state } = useStand()
const data = ref<PluginsState | null>(null)
// other sections (music recognition) reload when the plugins change
const pluginsChanged = useState('pluginsChanged', () => 0)
const signature = computed(() => JSON.stringify((data.value?.plugins ?? [])
  .map(p => [p.id, p.version, p.enabled, p.deps?.state, p.recognizers?.length, p.sources?.length])))
watch(signature, () => pluginsChanged.value++)
const loadError = ref<string | null>(null)

async function load() {
  try {
    data.value = await $fetch<PluginsState>('/api/plugins')
    loadError.value = null
  }
  catch {
    loadError.value = tr('The plugins could not be loaded.')
  }
}

// while installing (upload or packages in the background) ask every second
let timer: ReturnType<typeof setTimeout> | undefined
const busy = computed(() => data.value?.job?.state === 'running'
  || (data.value?.plugins ?? []).some(p => p.deps?.state === 'installing'))
function poll() {
  clearTimeout(timer)
  timer = setTimeout(async () => {
    await load()
    finishJob()
    if (busy.value) poll()
  }, 1000)
}
onMounted(async () => {
  await load()
  if (data.value?.job?.state === 'running') watchJob.value = data.value.job.id
  if (busy.value) poll()
})
onBeforeUnmount(() => clearTimeout(timer))

// ---------- upload ----------
const input = ref<HTMLInputElement | null>(null)
const watchJob = ref<string | null>(null)        // id of the installation whose result we show
const dragging = ref(false)
const message = ref<{ ok: boolean, text: string, detail?: string, hint?: string } | null>(null)
const job = computed(() => data.value?.job ?? null)
const uploading = computed(() => (job.value?.state === 'running' ? job.value.filename : null))

async function upload(file: File | undefined) {
  if (!file || uploading.value) return
  if (!/\.(zip|py)$/i.test(file.name)) {
    message.value = { ok: false, text: tr('Please choose a .zip or .py file.') }
    return
  }
  if (file.size > 2 * 1024 * 1024) {
    message.value = { ok: false, text: tr('The file is too big (at most 2 MB).') }
    return
  }
  message.value = null
  const form = new FormData()
  form.append('file', file)
  try {
    data.value = await $fetch<PluginsState>('/api/plugins', { method: 'POST', body: form })
    watchJob.value = data.value.job?.id ?? null
    poll()
  }
  catch (e: any) {
    message.value = { ok: false, text: e?.data?.error ?? tr('Uploading did not work.'), detail: e?.data?.detail || undefined }
  }
  finally {
    if (input.value) input.value.value = ''
  }
}

function catalogStarted(state: PluginsState) {
  message.value = null
  data.value = state
  watchJob.value = state.job?.id ?? null
  poll()
}

function finishJob() {
  const j = job.value
  if (!j || j.id !== watchJob.value || j.state === 'running') return
  watchJob.value = null
  if (j.state === 'error') {
    message.value = { ok: false, text: j.error, detail: j.detail || undefined }
    return
  }
  const r = j.result!
  const names = r.effects.map(e => quoted(e.name)).join(', ')
  let text = r.replaced ? tr('{name} updated.', { name: r.plugin.name }) : tr('{name} installed.', { name: r.plugin.name })
  if (r.added.length) text += ` ${tr('New view {names} is now running on the display.', { names })}`
  if (r.recognizers.length) text += ` ${tr('Recognition service {names} can be chosen under "Music recognition".', { names: r.recognizers.map(x => quoted(x.name)).join(', ') })}`
  if (r.sources?.length) text += ` ${tr('Title source {names} can be chosen under "Music recognition".', { names: r.sources.map(x => quoted(x.name)).join(', ') })}`
  message.value = {
    ok: true,
    text,
    hint: r.slow.length
      ? tr('Note: {list} is slow ({ms} ms per frame). The display on the stand may stutter.', { list: r.slow.map(s => s.type).join(', '), ms: Math.max(...r.slow.map(s => s.ms)) })
      : undefined,
  }
}

async function retryDeps(p: PluginInfo) {
  try {
    data.value = await $fetch<PluginsState>(`/api/plugins/${encodeURIComponent(p.id)}/deps`, { method: 'POST' })
    poll()
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('That did not work.')
  }
}

const pkgName = (pin: string) => pin.replace('==', ' ')

function onDrop(ev: DragEvent) {
  dragging.value = false
  upload(ev.dataTransfer?.files?.[0])
}

// ---------- on/off, remove ----------
const failure = ref<string | null>(null)
async function call(method: 'PATCH' | 'DELETE', id: string, body?: object) {
  try {
    data.value = await $fetch<PluginsState>(`/api/plugins/${encodeURIComponent(id)}`, { method, body })
    failure.value = null
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('That did not work.')
    load()
  }
}

// how many views of the list use widgets of this plugin? (they go too when it is removed)
function slotCount(p: PluginInfo) {
  const types = new Set(p.effects.map(e => e.type))
  return (state.value?.settings.slots ?? []).filter(s => types.has(s.type)).length
}

const confirmRemove = ref<string | null>(null)
let removeTimer: ReturnType<typeof setTimeout> | undefined
function remove(p: PluginInfo) {
  if (confirmRemove.value !== p.id) {
    confirmRemove.value = p.id
    clearTimeout(removeTimer)
    removeTimer = setTimeout(() => (confirmRemove.value = null), 8000)
    return
  }
  confirmRemove.value = null
  call('DELETE', p.id)
}
function removeLabel(p: PluginInfo) {
  if (confirmRemove.value !== p.id) return tr('Remove')
  const n = slotCount(p)
  return n ? (n === 1 ? tr('Really? 1 view goes too') : tr('Really? {n} views go too', { n })) : tr('Really remove?')
}

// ---------- safe mode: restart normally ----------
const restarting = ref(false)
async function restartNormal() {
  restarting.value = true
  failure.value = null
  try {
    const before = (await $fetch<{ instance?: string }>('/api/auth')).instance
    await $fetch('/api/system/restart-app', { method: 'POST' })
    const started = Date.now()
    while (Date.now() - started < 3 * 60_000) {
      await new Promise(r => setTimeout(r, 1500))
      const now = await $fetch<{ instance?: string }>('/api/auth').then(a => a.instance).catch(() => null)
      if (now && now !== before) {
        location.reload()
        return
      }
    }
    failure.value = tr('The display does not answer. Please reload the page in a moment.')
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('Restarting did not work.')
  }
  restarting.value = false
}

const effectNames = (p: PluginInfo) => p.effects.map(e => e.name).join(', ')
</script>

<template>
  <section id="plugins" class="card">
    <p v-if="loadError" class="row error" role="alert">
      {{ loadError }}
    </p>

    <template v-if="data?.available">
      <!-- safe mode -->
      <div v-if="data.safe_mode" class="row safe" role="status">
        <div class="label">
          <strong>{{ tr('Safe mode') }}</strong>
          <span class="help">
            {{ tr('The display crashed several times right after starting. That is why only the built-in widgets are running now. Switch off or remove the plugin you installed last, then start normally.') }}
          </span>
        </div>
        <button class="btn primary" type="button" :disabled="restarting" @click="restartNormal()">
          {{ restarting ? tr('Starting …') : tr('Start normally') }}
        </button>
      </div>

      <!-- list -->
      <div v-for="p in data.plugins" :key="p.id" class="row plugin" :class="{ off: !p.enabled }">
        <div class="label">
          <span class="title">
            <strong>{{ p.name }}</strong>
            <span v-if="p.version" class="muted ver">{{ p.version }}</span>
          </span>
          <span v-if="p.description" class="help">{{ p.description }}</span>
          <span v-if="p.effects.length" class="help">{{ tr('Widgets: {list}', { list: effectNames(p) }) }}</span>
          <span v-if="p.recognizers?.length" class="help">{{ tr('Music recognition: {name}', { name: p.recognizers.map(r => r.name).join(', ') }) }}</span>
          <span v-if="p.sources?.length" class="help">{{ tr('Title source: {name}', { name: p.sources.map(s => s.name).join(', ') }) }}</span>
          <span v-if="p.author" class="help">{{ tr('by {author}', { author: p.author }) }}</span>
          <span v-if="p.error" class="help warn">{{ tr('Error: {msg}', { msg: p.error }) }}</span>
          <span v-if="p.deps?.state === 'installing'" class="help" role="status">{{ p.deps.message || tr('Installing packages …') }}</span>
          <span v-else-if="p.deps?.state === 'missing'" class="help">{{ tr('Packages will be installed in a moment …') }}</span>
          <template v-else-if="p.deps?.state === 'error'">
            <span class="help warn">{{ p.deps.message }}</span>
            <details v-if="p.deps.detail" class="detail"><summary>{{ tr('Technical details') }}</summary><pre>{{ p.deps.detail }}</pre></details>
            <button type="button" class="btn small" @click="retryDeps(p)">{{ tr('Install packages again') }}</button>
          </template>
          <details v-if="p.deps?.state === 'ok' && p.deps.packages.length" class="detail">
            <summary>{{ p.deps.packages.length === 1 ? tr('1 extra package') : tr('{n} extra packages', { n: p.deps.packages.length }) }}</summary>
            <span class="help">{{ p.deps.packages.map(pkgName).join(', ') }}</span>
          </details>
        </div>
        <button class="btn" :class="{ danger: confirmRemove === p.id }" type="button" @click="remove(p)">
          {{ removeLabel(p) }}
        </button>
        <AppSwitch :label="tr('Switch on {name}', { name: p.name })" :model-value="p.enabled" @update:model-value="call('PATCH', p.id, { enabled: $event })" />
      </div>

      <CatalogList :busy="!!uploading" @started="catalogStarted" />

      <!-- upload -->
      <div
        class="row drop"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave="dragging = false"
        @drop.prevent="onDrop"
      >
        <div class="label">
          <span v-if="uploading" role="status" aria-live="polite">
            {{ quoted(uploading) }}: {{ job?.step || tr('checking …') }}
          </span>
          <template v-else>
            <span>{{ data.plugins.length ? tr('Add another plugin') : tr('Add your own widgets') }}</span>
            <span class="help">{{ tr('Drag a file (.zip or .py) here or choose one. It is checked before it is switched on.') }}</span>
          </template>
        </div>
        <input ref="input" type="file" accept=".zip,.py" class="sr-only" tabindex="-1" @change="upload(($event.target as HTMLInputElement).files?.[0])">
        <button class="btn" type="button" :disabled="!!uploading" @click="input?.click()">
          {{ tr('Choose file …') }}
        </button>
      </div>

      <div v-if="message" class="row msg" :class="message.ok ? 'ok' : 'bad'" :role="message.ok ? 'status' : 'alert'">
        <div class="label">
          <span>{{ message.text }}</span>
          <span v-if="message.hint" class="help">{{ message.hint }}</span>
          <details v-if="message.detail" class="detail">
            <summary>{{ tr('Technical details') }}</summary>
            <pre>{{ message.detail }}</pre>
          </details>
        </div>
        <button class="btn" type="button" @click="message = null">
          OK
        </button>
      </div>

      <p v-if="failure" class="row error" role="alert">
        {{ failure }}
      </p>
    </template>
    <p v-else-if="data" class="row muted">
      {{ tr('Plugins are not available here.') }}
    </p>
  </section>
  <p v-if="data?.available" class="note muted">
    {{ tr('Plugins are small programs. Only install files from sources you trust.') }}
  </p>
</template>

<style scoped>
.plugin { align-items: flex-start; gap: 10px; }
.plugin .label, .safe .label, .msg .label { display: grid; gap: 3px; }
.plugin.off .label { opacity: 0.5; }
.title { display: inline-flex; align-items: baseline; gap: 8px; }
.ver { font-size: 13px; }
.warn { color: var(--danger); }
.btn:disabled { opacity: 0.45; cursor: default; }
.btn.danger { background: var(--danger); color: #fff; }
.safe { background: color-mix(in srgb, var(--danger) 12%, var(--card)); align-items: flex-start; }
.drop { border-top: 1px solid var(--line); transition: background 0.15s; }
.drop.dragging { background: color-mix(in srgb, var(--accent) 14%, var(--card)); outline: 2px dashed var(--accent); outline-offset: -6px; }
.msg { align-items: flex-start; }
.msg.ok { background: color-mix(in srgb, var(--ok) 14%, var(--card)); }
.msg.bad { background: color-mix(in srgb, var(--danger) 12%, var(--card)); }
.detail summary { cursor: pointer; color: var(--accent); font-size: 13px; }
.detail pre { font-size: 12px; white-space: pre-wrap; max-height: 220px; overflow: auto; margin: 6px 0 0; }
.btn.small { justify-self: start; font-size: 13px; padding: 4px 10px; margin-top: 4px; }
.error { margin: 0; color: var(--danger); font-size: 14px; }
.note { font-size: 13px; margin: 8px 4px 0; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
</style>
