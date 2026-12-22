<script setup lang="ts">
// Catalog: install or update reviewed plugins with one click.
// The installation itself runs like an upload (PluginsSettings shows the progress via the "started" event).
import type { CatalogEntry, CatalogInfo, PluginsState } from '~/types'

const props = defineProps<{ busy: boolean }>()
const emit = defineEmits<{ started: [state: PluginsState] }>()

const info = ref<CatalogInfo | null>(null)
const loading = ref(false)
const failure = ref<string | null>(null)
const open = ref(false)

async function load(refresh = false) {
  loading.value = true
  try {
    info.value = await $fetch<CatalogInfo>(`/api/catalog${refresh ? '?refresh=1' : ''}`)
  }
  catch {
    info.value = null
    failure.value = tr('The catalog could not be loaded.')
  }
  loading.value = false
}
onMounted(() => load())
// fetch the state again after installing/removing
watch(useState('pluginsChanged', () => 0), () => load())

// community plugins: ask once
const asking = ref<string | null>(null)
async function install(e: CatalogEntry) {
  if (!e.official && asking.value !== e.id && e.status === 'available') {
    asking.value = e.id
    return
  }
  asking.value = null
  failure.value = null
  try {
    emit('started', await $fetch<PluginsState>(`/api/catalog/${encodeURIComponent(e.id)}`, { method: 'POST' }))
  }
  catch (err: any) {
    failure.value = err?.data?.error ?? tr('Installing did not work.')
  }
}

const label = (e: CatalogEntry) => ({
  available: tr('Install'),
  update: tr('Update to {v}', { v: e.version }),
  installed: tr('Installed'),
  needs_update: tr('Stand too old'),
}[e.status])

function facts(e: CatalogEntry) {
  const out: string[] = []
  if (e.views.length) out.push(tr('Widgets: {list}', { list: e.views.join(', ') }))
  for (const r of e.recognizers) out.push(r.sends_audio ? tr('Music recognition: {name} (uses the internet, only after you confirm)', { name: r.name }) : tr('Music recognition: {name}', { name: r.name }))
  if (e.sources?.length) out.push(tr('Title source: {name}', { name: e.sources.join(', ') }))
  if (e.requirements.length) out.push(tr('downloads extra packages when installing (a few minutes)'))
  return out
}
</script>

<template>
  <div class="catalog">
    <button type="button" class="row head" :aria-expanded="open" @click="open = !open">
      <span class="label">
        <span>{{ tr('Catalog') }}</span>
        <span class="help">{{ tr('Reviewed plugins to install with one click.') }}</span>
      </span>
      <span v-if="info?.updates" class="badge">{{ info.updates === 1 ? tr('1 update') : tr('{n} updates', { n: info.updates }) }}</span>
      <span class="chev" aria-hidden="true">{{ open ? '▾' : '▸' }}</span>
    </button>

    <template v-if="open">
      <p v-if="info?.error" class="row muted msg">
        {{ info.error }}
        <button v-if="info.available" type="button" class="btn small" :disabled="loading" @click="load(true)">
          {{ tr('Try again') }}
        </button>
      </p>
      <p v-else-if="info && !info.plugins.length" class="row muted msg">
        {{ tr('There is nothing in the catalog yet.') }}
      </p>

      <div v-for="e in info?.plugins ?? []" :key="e.id" class="row entry">
        <div class="label">
          <span class="title">
            <strong>{{ e.name }}</strong>
            <span class="muted ver">{{ e.version }}</span>
            <span class="tag" :class="{ official: e.official }">{{ e.official ? tr('Official') : tr('Community') }}</span>
          </span>
          <span v-if="e.description" class="help">{{ e.description }}</span>
          <span v-for="f in facts(e)" :key="f" class="help">{{ f }}</span>
          <span v-if="e.author" class="help">{{ tr('by {author}', { author: e.author }) }}</span>
          <span v-if="asking === e.id" class="help ask" role="alert">
            {{ tr('From the community: it was reviewed before it was added to the catalog, but it is not from the project itself. Install anyway?') }}
          </span>
          <span v-if="e.status === 'needs_update'" class="help">{{ tr('Needs a newer version of the stand (under "Software").') }}</span>
        </div>
        <button v-if="asking === e.id" type="button" class="btn" @click="asking = null">
          {{ tr('Cancel') }}
        </button>
        <button
          type="button"
          class="btn"
          :class="{ primary: e.status === 'update' || asking === e.id }"
          :disabled="props.busy || e.status === 'installed' || e.status === 'needs_update'"
          @click="install(e)"
        >
          {{ asking === e.id ? tr('Install') : label(e) }}
        </button>
      </div>

      <div v-if="info?.plugins.length" class="row foot">
        <span class="help">{{ info.checked ? tr('As of {when}', { when: new Date(info.checked * 1000).toLocaleString(locale(), { dateStyle: 'short', timeStyle: 'short' }) }) : '' }}</span>
        <button type="button" class="btn small" :disabled="loading" @click="load(true)">
          {{ loading ? tr('Loading …') : tr('Reload') }}
        </button>
      </div>
      <p v-if="failure" class="row warn" role="alert">
        {{ failure }}
      </p>
    </template>
  </div>
</template>

<style scoped>
.catalog { border-top: 1px solid var(--line); }
.head { width: 100%; background: none; border: 0; font: inherit; color: inherit; cursor: pointer; text-align: left; gap: 10px; }
.head .label, .entry .label { display: grid; gap: 3px; }
.chev { color: var(--muted, inherit); opacity: 0.6; }
.badge { background: var(--accent); color: #fff; border-radius: 999px; font-size: 12px; padding: 2px 8px; }
.entry { align-items: flex-start; gap: 10px; }
.title { display: inline-flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.ver { font-size: 13px; }
.tag { font-size: 11px; padding: 1px 7px; border-radius: 999px; background: var(--fill); }
.tag.official { background: color-mix(in srgb, var(--ok) 22%, var(--card)); }
.ask { color: inherit; font-weight: 500; }
.msg { margin: 0; display: flex; gap: 10px; align-items: center; font-size: 14px; }
.foot { justify-content: space-between; }
.btn:disabled { opacity: 0.45; cursor: default; }
.btn.small { font-size: 13px; padding: 4px 10px; }
.warn { color: var(--danger); margin: 0; }
</style>
