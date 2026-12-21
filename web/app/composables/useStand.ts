// Connection to the stand: loads the state, keeps the live channel open and sends changes.
// One shared state for the whole app (useState), so that all components see the same.
import type { AuthState, SettingValue, Settings, Slot, StandState, State, Status, Widget } from '~/types'

let socket: WebSocket | null = null
let retry = 0

const isUnauthorized = (e: any) => (e?.status ?? e?.response?.status) === 401

export function useStand() {
  const state = useState<State | null>('stand', () => null)
  const status = useState<Status>('status', () => ({}))
  const preview = useState<string | null>('preview', () => null) // object URL of the latest display image
  const connected = useState('connected', () => false)
  const error = useState<string | null>('error', () => null)
  const auth = useState<AuthState | null>('auth', () => null)

  // ---------- access ----------
  function signedOut() {
    if (auth.value) auth.value = { ...auth.value, logged_in: false }
    state.value = null
    socket?.close()
  }

  async function loadAuth() {
    try {
      auth.value = await $fetch<AuthState>('/api/auth')
      error.value = null
      // before the first setup the browser's language, afterwards the stand's
      await setLanguage(auth.value.setup_required ? browserLanguage() : (auth.value.language ?? 'en'))
    }
    catch {
      error.value = tr('The stand is not responding.')
    }
  }

  async function start() {
    await loadAuth()
    if (auth.value?.logged_in) {
      await load()
      connect()
    }
  }

  // setup, login, password change: throws an understandable message (Error.message)
  async function authCall(url: string, body: object) {
    try {
      await $fetch(url, { method: 'POST', body })
    }
    catch (e: any) {
      throw new Error(e?.data?.error ?? tr('The stand is not responding.'))
    }
  }
  async function setup(password: string) {
    await authCall('/api/setup', { password, language: lang.value })
    await start()
  }
  async function login(password: string) {
    await authCall('/api/login', { password })
    await start()
  }
  async function changePassword(old: string, neu: string) {
    await authCall('/api/password', { old, new: neu })
  }
  async function logout() {
    await $fetch('/api/logout', { method: 'POST' }).catch(() => {})
    signedOut()
  }

  // ---------- data ----------
  async function load() {
    try {
      state.value = await $fetch<State>('/api/state')
      status.value = state.value.status
      error.value = null
    }
    catch (e) {
      if (isUnauthorized(e)) signedOut()
      else error.value = tr('The stand is not responding.')
    }
  }

  function connect() {
    if (import.meta.server || socket || !auth.value?.logged_in) return
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    socket = new WebSocket(`${proto}://${location.host}/api/live`)
    socket.binaryType = 'blob'
    socket.onopen = () => {
      connected.value = true
      retry = 0
    }
    socket.onmessage = (ev) => {
      if (ev.data instanceof Blob) { // preview image of the display
        const old = preview.value
        preview.value = URL.createObjectURL(ev.data)
        if (old) setTimeout(() => URL.revokeObjectURL(old), 1000)
        return
      }
      const msg = JSON.parse(ev.data)
      if (msg.type === 'status') {
        const { type: _type, ...rest } = msg
        status.value = rest
      }
      else if (msg.type === 'changed' && state.value && msg.version !== state.value.settings.version) {
        load() // changed elsewhere (button on the stand, another device)
      }
    }
    socket.onclose = () => {
      connected.value = false
      socket = null
      if (!auth.value?.logged_in) return
      retry = Math.min(retry + 1, 6)
      setTimeout(async () => {
        await loadAuth() // maybe logged out (password changed elsewhere)
        if (auth.value?.logged_in) connect()
        else signedOut()
      }, 500 * retry)
    }
  }

  // Sends a change and takes over the new state. On error: show the message and reload.
  async function send(method: 'PATCH' | 'PUT' | 'POST' | 'DELETE', url: string, body?: object): Promise<Settings | null> {
    try {
      const settings = await $fetch<Settings>(url, { method, body })
      if (state.value) state.value.settings = settings
      error.value = null
      return settings
    }
    catch (e: any) {
      if (isUnauthorized(e)) {
        signedOut()
        return null
      }
      error.value = e?.data?.error ?? tr('Change failed.')
      await load()
      return null
    }
  }

  const slot = (uid: string) => state.value?.settings.slots.find(s => s.uid === uid)

  async function setGlobal(key: string, value: SettingValue) {
    if (state.value) state.value.settings.globals[key] = value
    const r = await send('PATCH', '/api/settings', { [key]: value })
    if (key === 'language' && r) { // everything the stand describes (labels, names) comes in the new language
      await setLanguage(String(value))
      await load()
    }
    return r
  }

  function updateSlot(uid: string, changes: Partial<Pick<Slot, 'name' | 'palette' | 'enabled'>> & { settings?: Record<string, SettingValue> }) {
    const s = slot(uid)
    if (s) { // show right away
      const { settings, ...rest } = changes
      Object.assign(s, rest)
      if (settings) Object.assign(s.settings, settings)
    }
    return send('PATCH', `/api/slots/${uid}`, changes)
  }

  // new view: from a template ({ template }) or with one widget across the whole display ({ type })
  async function addSlot(what: { type: string } | { template: string }) {
    const settings = await send('POST', '/api/slots', what)
    return settings?.slots.at(-1)?.uid ?? null
  }

  // ---------- layouts of a view ----------
  const layoutOf = (uid: string, lid: string) => slot(uid)?.layouts.find(l => l.id === lid)

  type WidgetDraft = Partial<Widget> & Pick<Widget, 'x' | 'y' | 'w' | 'h'>
  function setWidgets(uid: string, lid: string, widgets: WidgetDraft[]) {
    const l = layoutOf(uid, lid)
    if (l) l.widgets = widgets.map(w => ({ settings: {}, palette: null, id: '', type: '', ...w })) as Widget[]
    return send('PUT', `/api/slots/${uid}/widgets`, { layout: lid, widgets })
  }
  async function addWidget(uid: string, lid: string, type: string, place?: Partial<Pick<Widget, 'x' | 'y' | 'w' | 'h'>>) {
    const before = new Set(layoutOf(uid, lid)?.widgets.map(w => w.id))
    await send('POST', `/api/slots/${uid}/widgets`, { type, layout: lid, ...place })
    return layoutOf(uid, lid)?.widgets.find(w => !before.has(w.id))?.id ?? null
  }

  // new layout: a copy (from), empty (blank) or from a layout of a template (template + template_layout);
  // optionally assign states right away → id of the new one
  async function addLayout(uid: string, opts: { from?: string, states?: StandState[], blank?: boolean,
    template?: string, template_layout?: number } = {}) {
    const before = new Set(slot(uid)?.layouts.map(l => l.id))
    await send('POST', `/api/slots/${uid}/layouts`, opts)
    return slot(uid)?.layouts.find(l => !before.has(l.id))?.id ?? null
  }
  function updateLayout(uid: string, lid: string, changes: { name?: string, states?: StandState[] }) {
    return send('PATCH', `/api/slots/${uid}/layouts/${lid}`, changes)
  }
  function deleteLayout(uid: string, lid: string) {
    return send('DELETE', `/api/slots/${uid}/layouts/${lid}`)
  }

  // editor open: the display shows this layout in state `state` (track: with a sample song). uid null = normal again
  function editorPreview(uid: string | null, layout?: string, state?: StandState) {
    return $fetch('/api/editor', { method: 'POST', body: { uid, layout, state } }).catch(() => {})
  }

  // editor: trigger the notifications in the shown layout once
  function notifyPreview() {
    return $fetch('/api/editor/notify', { method: 'POST' }).catch(() => {})
  }

  async function duplicateSlot(uid: string) {
    const settings = await send('POST', `/api/slots/${uid}/duplicate`)
    const i = settings?.slots.findIndex(s => s.uid === uid) ?? -1
    return i >= 0 ? settings!.slots[i + 1]?.uid ?? null : null
  }

  function deleteSlot(uid: string) {
    return send('DELETE', `/api/slots/${uid}`)
  }

  function setOrder(order: string[]) {
    if (state.value) {
      const by = Object.fromEntries(state.value.settings.slots.map(s => [s.uid, s]))
      state.value.settings.slots = order.map(u => by[u]!)
    }
    return send('PUT', '/api/slots/order', { order })
  }

  function setCurrent(uid: string) {
    if (state.value) state.value.settings.current = uid
    return send('PUT', '/api/current', { uid })
  }

  function next() {
    return send('POST', '/api/next')
  }

  return {
    state, status, preview, connected, error, auth,
    start, setup, login, logout, changePassword,
    load, connect, setGlobal, updateSlot, addSlot, duplicateSlot, deleteSlot, setOrder, setCurrent, next,
    setWidgets, addWidget, addLayout, updateLayout, deleteLayout, editorPreview, notifyPreview,
  }
}
