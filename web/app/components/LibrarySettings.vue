<script setup lang="ts">
// "Library" section: songs the stand has learned itself (only fingerprints, no music).
// Table with search, filter, sorting and pages – the stand does the searching/sorting, so that even
// thousands of songs stay smooth.
import type { LibraryInfo, LibrarySong } from '~/types'

const { status } = useStand()
const info = ref<LibraryInfo | null>(null)
const failure = ref<string | null>(null)
const busy = ref(false)

// query
const query = ref('')
const filter = ref<'all' | 'complete' | 'partial' | 'never' | 'recognized'>('all')
const sort = ref<'added' | 'title' | 'artist' | 'album' | 'learned' | 'hits' | 'last_hit'>('added')
const desc = ref(true)
const page = ref(0)
const LIMIT = 50

let seq = 0
async function load() {
  const my = ++seq
  try {
    const res = await $fetch<LibraryInfo>('/api/library', {
      query: { q: query.value, filter: filter.value, sort: sort.value, desc: desc.value ? 1 : 0, offset: page.value * LIMIT, limit: LIMIT },
    })
    if (my !== seq) return          // older answer, a new search has started since
    info.value = res
    failure.value = null
    if (res.total && page.value * LIMIT >= res.total) {
      page.value = Math.max(0, Math.ceil(res.total / LIMIT) - 1)
    }
  }
  catch {
    if (my === seq) failure.value = tr('The library could not be loaded.')
  }
}
onMounted(load)
let typing: ReturnType<typeof setTimeout> | undefined
watch(query, () => {
  clearTimeout(typing)
  typing = setTimeout(() => { page.value = 0; load() }, 250)
})
watch([filter, sort, desc], () => { page.value = 0; load() })
watch(page, load)
// reload when a song was recognized, and every 15 s while learning
watch(() => status.value.recognition?.track_version, () => load())
let timer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  timer = setInterval(() => {
    if (info.value?.learning && document.visibilityState === 'visible' && !selected.value.size) load()
  }, 15000)
})
onBeforeUnmount(() => { clearInterval(timer); clearTimeout(typing) })

async function setEnabled(on: boolean) {
  try {
    await $fetch('/api/recognition', { method: 'PATCH', body: { library: on } })
    await load()
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('That did not work.')
  }
}

// columns for sorting; first click: sensible direction (text ascending, numbers/time descending)
const columns = [
  { key: 'title', label: 'Title', text: true },
  { key: 'artist', label: 'Artist', text: true },
  { key: 'album', label: 'Album', text: true, wide: true },
  { key: 'learned', label: 'Learned', text: false },
  { key: 'hits', label: 'Recognized', text: false },
  { key: 'added', label: 'Added', text: false, wide: true },
] as const
function sortBy(key: typeof sort.value, text: boolean) {
  if (sort.value === key) desc.value = !desc.value
  else {
    sort.value = key
    desc.value = !text
  }
}
function ariaSort(key: string) {
  return sort.value === key ? (desc.value ? 'descending' : 'ascending') : 'none'
}
const filters = [
  { value: 'all', label: 'All' },
  { value: 'partial', label: 'Partly learned' },
  { value: 'complete', label: 'Almost complete' },
  { value: 'recognized', label: 'Recognized again' },
  { value: 'never', label: 'Never recognized again' },
] as const

// selection (to remove several at once)
const selected = ref(new Set<number>())
const pageIds = computed(() => info.value?.songs.map(s => s.id) ?? [])
const allOnPage = computed(() => pageIds.value.length > 0 && pageIds.value.every(id => selected.value.has(id)))
function toggle(id: number) {
  const next = new Set(selected.value)
  next.has(id) ? next.delete(id) : next.add(id)
  selected.value = next
}
function togglePage() {
  const next = new Set(selected.value)
  if (allOnPage.value) pageIds.value.forEach(id => next.delete(id))
  else pageIds.value.forEach(id => next.add(id))
  selected.value = next
}

// delete with a confirmation right on the button
const confirming = ref<'selected' | 'all' | null>(null)
async function remove(what: 'selected' | 'all') {
  if (confirming.value !== what) {
    confirming.value = what
    return
  }
  busy.value = true
  try {
    if (what === 'all') await $fetch('/api/library', { method: 'DELETE' })
    else await $fetch('/api/library/delete', { method: 'POST', body: { ids: [...selected.value] } })
    selected.value = new Set()
    confirming.value = null
    await load()
  }
  catch (e: any) {
    failure.value = e?.data?.error ?? tr('Deleting did not work.')
  }
  finally {
    busy.value = false
  }
}

// display helpers
function mmss(sec: number) {
  const s = Math.max(0, Math.round(sec))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
function minutes(sec: number) {
  if (sec < 90) return tr('{n} seconds', { n: Math.round(sec) })
  if (sec < 5400) return tr('{n} minutes', { n: Math.round(sec / 60) })
  return tr('{n} hours', { n: (sec / 3600).toLocaleString(locale(), { maximumFractionDigits: 1 }) })
}
function size(bytes: number) {
  if (bytes < 1e6) return `${Math.max(1, Math.round(bytes / 1e3))} KB`
  if (bytes < 1e9) return `${(bytes / 1e6).toLocaleString(locale(), { maximumFractionDigits: 1 })} MB`
  return `${(bytes / 1e9).toLocaleString(locale(), { maximumFractionDigits: 2 })} GB`
}
function ago(t: number | null) {
  if (!t) return ''
  const d = Date.now() / 1000 - t
  if (d < 120) return tr('just now')
  if (d < 7200) return tr('{n} min ago', { n: Math.round(d / 60) })
  if (d < 172800) return tr('{n} h ago', { n: Math.round(d / 3600) })
  if (d < 60 * 86400) return tr('{n} d ago', { n: Math.round(d / 86400) })
  return tr('{n} mo ago', { n: Math.round(d / 30 / 86400) })
}
function date(t: number) {
  return new Date(t * 1000).toLocaleDateString(locale(), { day: 'numeric', month: 'short', year: '2-digit' })
}
function total(s: LibrarySong) {
  return Math.max(s.duration, s.parts.at(-1)?.[1] ?? 0, 1)
}
function learnedText(s: LibrarySong) {
  return s.duration > 0 ? tr('{a} of {b}', { a: mmss(Math.min(s.learned, s.duration)), b: mmss(s.duration) }) : mmss(s.learned)
}
const pages = computed(() => Math.max(1, Math.ceil((info.value?.total ?? 0) / LIMIT)))
const searching = computed(() => !!query.value.trim() || filter.value !== 'all')
const serviceOff = computed(() => info.value?.service === 'off')
</script>

<template>
  <section id="library" class="card">
    <template v-if="info">
      <div class="row">
        <div class="label">
          {{ tr('Learn and recognize songs by itself') }}
          <span class="help">
            {{ tr('When the service recognizes a song, the stand keeps listening and remembers its fingerprint – no music. When it plays again, the stand recognizes it by itself: right away, without the internet and without asking the service.') }}
          </span>
        </div>
        <AppSwitch :label="tr('Learn and recognize songs by itself')" :model-value="info.enabled" @update:model-value="setEnabled" />
      </div>
      <p v-if="info.enabled && serviceOff" class="row muted hint">
        {{ tr('It only learns and recognizes while a recognition service is chosen above.') }}
      </p>

      <div v-if="info.learning" class="row learning" role="status">
        <span class="pulse" aria-hidden="true" />
        <span class="label">
          {{ tr('Learning now: {song}', { song: `${info.learning.artist} – ${info.learning.title}` }) }}
          <span class="help">{{ info.learning.seconds ? tr('{time} new in this play', { time: mmss(info.learning.seconds) }) : tr('waiting for a stretch without talking or pauses') }}</span>
        </span>
      </div>

      <template v-if="info.stats.songs">
        <!-- toolbar: search, filter, numbers -->
        <div class="row tools">
          <input v-model="query" type="search" class="search" :placeholder="tr('Search title, artist or album')" :aria-label="tr('Search the library')">
          <select v-model="filter" :aria-label="tr('Filter')">
            <option v-for="f in filters" :key="f.value" :value="f.value">{{ tr(f.label) }}</option>
          </select>
        </div>
        <div class="row summary">
          <span class="label muted">
            <template v-if="selected.size">
              <strong class="sel">{{ tr('{n} selected', { n: selected.size }) }}</strong>
              · <button type="button" class="link" @click="selected = new Set()">{{ tr('Clear selection') }}</button>
            </template>
            <template v-else-if="searching">{{ tr('{a} of {b} songs', { a: info.total, b: info.stats.songs }) }}</template>
            <template v-else>
              {{ info.stats.songs === 1 ? tr('1 song') : tr('{n} songs', { n: info.stats.songs }) }} · {{ tr('{time} learned', { time: minutes(info.stats.learned) }) }} · {{ size(info.stats.bytes) }}
            </template>
          </span>
          <button
            v-if="selected.size"
            type="button"
            class="btn small-btn"
            :class="{ danger: confirming === 'selected' }"
            :disabled="busy"
            @click="remove('selected')"
            @blur="confirming === 'selected' && (confirming = null)"
          >
            {{ confirming === 'selected' ? tr('Really remove {n}', { n: selected.size }) : tr('Remove') }}
          </button>
        </div>

        <!-- table -->
        <div class="scroll">
          <table class="tbl">
            <thead>
              <tr>
                <th class="check">
                  <input type="checkbox" :checked="allOnPage" :disabled="!pageIds.length" :aria-label="tr('Select all on this page')" @change="togglePage">
                </th>
                <th class="cover-col" aria-hidden="true" />
                <th v-for="c in columns" :key="c.key" :aria-sort="ariaSort(c.key)" :class="[c.key, { wide: 'wide' in c && c.wide }]">
                  <button type="button" class="sort" :class="{ on: sort === c.key }" @click="sortBy(c.key, c.text)">
                    {{ tr(c.label) }}
                    <span class="arrow" aria-hidden="true">{{ sort === c.key ? (desc ? '↓' : '↑') : '' }}</span>
                  </button>
                </th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="s in info.songs" :key="s.id" :class="{ picked: selected.has(s.id) }" @click="toggle(s.id)">
                <td class="check" @click.stop>
                  <input type="checkbox" :checked="selected.has(s.id)" :aria-label="tr('Select {name}', { name: s.title })" @change="toggle(s.id)">
                </td>
                <td class="cover-col">
                  <img v-if="s.cover" :src="`/api/library/${s.id}/cover`" alt="" class="cover" loading="lazy">
                  <span v-else class="cover none" aria-hidden="true">♪</span>
                </td>
                <td class="title">
                  <div class="t">{{ s.title }}</div>
                  <div class="sub">{{ s.artist }}<template v-if="s.hits"> · {{ tr('{n}× recognized', { n: s.hits }) }}</template></div>
                </td>
                <td class="artist">{{ s.artist }}</td>
                <td class="album wide">{{ s.album }}</td>
                <td class="learned">
                  <div class="bar" role="img" :aria-label="tr('{time} learned', { time: learnedText(s) })">
                    <span
                      v-for="(p, i) in s.parts"
                      :key="i"
                      :style="{ left: `${(p[0] / total(s)) * 100}%`, width: `${(Math.min(p[1], total(s)) - p[0]) / total(s) * 100}%` }"
                    />
                  </div>
                  <div class="num">{{ learnedText(s) }}</div>
                </td>
                <td class="hits">
                  <template v-if="s.hits">{{ s.hits }}×<div class="num">{{ ago(s.last_hit) }}</div></template>
                  <span v-else class="muted">–</span>
                </td>
                <td class="added wide num">{{ date(s.added) }}</td>
              </tr>
            </tbody>
          </table>
          <p v-if="!info.songs.length" class="row muted hint">{{ tr('Nothing found.') }}</p>
        </div>

        <!-- pages -->
        <div v-if="pages > 1" class="row pager">
          <button type="button" class="btn small-btn" :disabled="page === 0" @click="page--">‹ {{ tr('Back') }}</button>
          <span class="muted">{{ tr('Page {a} of {b}', { a: page + 1, b: pages }) }}</span>
          <button type="button" class="btn small-btn" :disabled="page >= pages - 1" @click="page++">{{ tr('Next') }} ›</button>
        </div>

        <div class="row foot">
          <span class="label help">
            {{ tr('A song gets more complete every time it plays. Remove it if something was learned wrongly – it is learned again the next time it is recognized.') }}
          </span>
          <button
            type="button"
            class="btn small-btn"
            :class="{ danger: confirming === 'all' }"
            :disabled="busy"
            @click="remove('all')"
            @blur="confirming === 'all' && (confirming = null)"
          >
            {{ confirming === 'all' ? tr('Really delete all {n}', { n: info.stats.songs }) : tr('Delete all') }}
          </button>
        </div>
      </template>
      <p v-else class="row muted hint">
        {{ tr('Still empty. As soon as the recognition service recognizes a song, the stand learns it while listening.') }}
      </p>
    </template>
    <p v-if="failure" class="row warn" role="alert">
      {{ failure }}
    </p>
  </section>
</template>

<style scoped>
.hint { margin: 0; font-size: 13px; }
.warn { color: var(--danger); margin: 0; }
.row + .hint, .row + .scroll, .scroll + .row { border-top: 1px solid var(--line); }
.tools { gap: 8px; }
.search, select {
  font: inherit; color: inherit; background: var(--fill); border: 0; border-radius: 10px; padding: 8px 12px;
}
.search { flex: 1; min-width: 0; }
.tools select { flex: none; }
.search:focus-visible, select:focus-visible { outline: 3px solid var(--accent); }
.summary { min-height: 44px; padding-top: 8px; padding-bottom: 8px; font-size: 14px; }
.sel { color: var(--text); }
.link { border: 0; background: none; padding: 0; color: var(--accent); font: inherit; cursor: pointer; }

.scroll { overflow-x: auto; }
.tbl { width: 100%; border-collapse: collapse; font-size: 14px; }
.tbl th, .tbl td { padding: 8px 8px; text-align: left; vertical-align: middle; }
.tbl th:first-child, .tbl td:first-child { padding-left: 16px; }
.tbl th:last-child, .tbl td:last-child { padding-right: 16px; }
.tbl thead th { font-size: 12px; font-weight: 500; color: var(--muted); border-bottom: 1px solid var(--line); white-space: nowrap; }
.tbl tbody tr { cursor: pointer; }
.tbl tbody tr + tr td { border-top: 1px solid var(--line); }
.tbl tbody tr:hover { background: color-mix(in srgb, var(--fill) 45%, transparent); }
.tbl tbody tr.picked { background: color-mix(in srgb, var(--accent) 10%, transparent); }
.sort { border: 0; background: none; padding: 2px 0; font: inherit; color: inherit; cursor: pointer; display: inline-flex; gap: 4px; }
.sort.on { color: var(--text); font-weight: 600; }
.sort:focus-visible { outline: 3px solid var(--accent); border-radius: 4px; }
.arrow { width: 0.8em; }
.check { width: 20px; }
.check input { width: 16px; height: 16px; accent-color: var(--accent); cursor: pointer; }
.cover-col { width: 40px; padding-right: 0 !important; }
.cover { width: 40px; height: 40px; border-radius: 5px; object-fit: cover; display: block; }
.cover.none { display: grid; place-items: center; background: var(--fill); color: var(--muted); font-size: 16px; }
td.title { max-width: 260px; }
.t { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sub { display: none; color: var(--muted); font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
td.artist, td.album { max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
td.learned { width: 120px; }
.bar { position: relative; height: 4px; border-radius: 2px; background: var(--fill); overflow: hidden; margin-bottom: 4px; }
.bar span { position: absolute; top: 0; bottom: 0; background: var(--accent); }
.num { font-size: 12px; color: var(--muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
td.hits { white-space: nowrap; }

.pager { justify-content: center; gap: 12px; font-size: 14px; }
.small-btn { font-size: 13px; padding: 6px 12px; flex: none; }
.btn.danger { background: var(--danger); color: #fff; }
.btn:disabled { opacity: 0.45; cursor: default; }
.learning { gap: 12px; }
.pulse { width: 10px; height: 10px; border-radius: 50%; background: var(--ok); flex: none; animation: pulse 1.6s ease-in-out infinite; }
@keyframes pulse { 50% { opacity: 0.3; transform: scale(0.8); } }
@media (prefers-reduced-motion: reduce) { .pulse { animation: none; } }
.foot { flex-wrap: wrap; }

/* narrow: hide album/date, artist below the title (by the width of the section, not of the window) */
#library { container-type: inline-size; }
@container (max-width: 860px) {
  .wide { display: none; }
}
@container (max-width: 560px) {
  th.artist, td.artist, th.hits, td.hits { display: none; }
  .sub { display: block; }
  td.title { max-width: 150px; }
  td.learned { width: 80px; }
  .tools { flex-wrap: wrap; }
  .tools .search { flex: 1 1 100%; }
  .tools select { flex: 1 1 100%; }
}
</style>
