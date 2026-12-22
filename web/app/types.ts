// Data shapes of the API (see app/plinth/web.py)
// Widget (Effect, historically "effect") = plugin class (type). View = entry of the list (uid): name, palette
// and layouts per state (mic muted, idle, song recognized, not recognized) made of widgets on the 24 × 6 grid
// (siehe pi/app/plinth/layout.py).

// colour: free (#rrggbb) or from the palette ('top' | 'bottom' | 'peak'), with opacity 0–100
export interface ColorValue { color: string, alpha: number }
export interface GradientStop extends ColorValue { pos: number } // Stelle 0–100 %
export type SettingValue = boolean | number | string | ColorValue | GradientStop[]

export interface SettingSchema {
  key: string
  label: string
  type: 'bool' | 'range' | 'choice' | 'text' | 'color' | 'gradient'
  default: SettingValue
  min: number | null
  max: number | null
  step: number | null
  unit: string
  options: { value: string, label: string }[]
  help: string
  secret?: boolean
  visible_if?: Record<string, SettingValue> | null // only show when other values match
}

export interface Effect {
  type: string
  name: string
  order: number
  max_slots?: number | null
  builtin: boolean
  category: 'klang' | 'lied' | 'sonstiges' | string
  min_size: [number, number]
  default_size: [number, number]
  aspect: number | null
  needs_track: boolean
  floating?: boolean // may lie on top of other widgets (notification)
  uses_palette?: boolean // false: no colour choice
  transparent?: boolean // draws on a transparent background
  default_blend?: Blend // blend mode when added
  settings_schema: SettingSchema[]
}

export type Blend = 'normal' | 'lighten'

export interface Widget {
  id: string
  type: string
  x: number
  y: number
  w: number
  h: number
  palette: string | null
  opacity?: number // opacity of the layer 0–100 %
  blend?: Blend // "normal" or "lighten" (the brighter one wins)
  hidden?: boolean // ausgeblendet (Auge)
  settings: Record<string, SettingValue>
  available?: boolean
}

export interface Rect { x: number, y: number, w: number, h: number }

export interface Template {
  id: string
  name: string
  palette: string | null
  layouts: { name: string, states: StandState[], widgets: Pick<Widget, 'type' | 'x' | 'y' | 'w' | 'h'>[] }[]
  available: boolean
}

export interface Palette {
  id: string
  name: string
  background: string
  top: string
  bottom: string
  peak: string
  dynamic?: boolean
}

// states of the stand, checked in this order
export type StandState = 'muted' | 'idle' | 'track' | 'no_track'

export interface Layout {
  id: string
  name: string
  states: StandState[] // states actually shown (default: all others)
  widgets: Widget[]
}

export interface Slot {
  uid: string
  type: string // main widget (largest in the default layout)
  layouts: Layout[] // the first one is the default
  name: string
  palette: string
  enabled: boolean
  available: boolean
  settings: Record<string, SettingValue>
}

export interface Settings {
  version: number
  globals: Record<string, SettingValue>
  slots: Slot[]
  current: string
}

export interface Status {
  shown?: string | null
  selected?: string | null
  idle?: boolean
  state?: StandState
  layout?: string | null
  level_db?: number
  silent?: boolean
  no_signal?: boolean
  fps?: number
  broken?: string[]
  mic?: 'on' | 'off' | null
  overlay?: 'reboot' | 'poweroff' | 'restart' | null
  recognition?: RecognitionStatus
}

export interface State {
  api_version: number
  safe_mode?: boolean
  source: string
  global_schema: SettingSchema[]
  effects: Effect[]
  templates: Template[]
  grid: { cols: number, rows: number }
  states: StandState[]
  palettes: Palette[]
  settings: Settings
  status: Status
}

export interface AuthState {
  setup_required: boolean
  logged_in: boolean
  protected: boolean
  instance?: string
  language?: string
}

export interface UpdateRelease {
  version: string
  name: string
  notes: string
  published: string | null
  prerelease: boolean
  size: number
  failed_before?: boolean
}

export interface UpdateInfo {
  version: string
  installed: boolean
  repo: string
  previous: string | null
  settings: { beta: boolean, auto_check: boolean }
  checked_at: number | null
  available: UpdateRelease | null
  job: { state: 'idle' | 'checking' | 'downloading' | 'installing' | 'restarting' | 'error', progress: number | null, message: string }
  pending: { from: string, to: string, rollback: boolean } | null
  last_result: { ok: boolean, from: string | null, to: string | null, reason?: string, at: number, rollback: boolean } | null
}

export interface SystemInfo {
  name: string
  model: string
  os: string
  uptime: number | null
  temperature: number | null
  power: { undervoltage_now: boolean, undervoltage_seen: boolean, throttled_now: boolean, throttled_seen: boolean } | null
  memory: { total: number, available: number } | null
  disk: { total: number, free: number }
  wifi: { ssid: string, signal: number | null } | null
  ip: string | null
  mic_switch: 'on' | 'off' | null
  simulated: boolean
  can_restart_app: boolean
}

// plugins (app/plinth/plugins.py)
export interface PluginInfo {
  id: string
  name: string
  version: string
  description: string
  author: string
  api_version: number
  enabled: boolean
  effects: { type: string, name: string }[]
  recognizers: { id: string, name: string }[]
  sources?: { id: string, name: string }[]
  error: string
  deps: {
    state: 'none' | 'ok' | 'missing' | 'installing' | 'error'
    message: string
    detail?: string
    packages: string[]
    requirements: string[]
  }
}

export interface InstallJob {
  id: string
  state: 'running' | 'done' | 'error'
  filename: string
  step: string
  result: InstallResult | null
  error: string
  detail: string
}

export interface PluginsState {
  available: boolean
  safe_mode?: boolean
  safe_reason?: string
  api_version?: number
  job?: InstallJob | null
  plugins: PluginInfo[]
}

export interface InstallResult {
  plugin: { id: string, name: string, version: string }
  replaced: boolean
  added: string[]
  effects: { type: string, name: string }[]
  slow: { type: string, ms: number }[]
  recognizers: { id: string, name: string }[]
  sources?: { id: string, name: string }[]
  packages: string[]
}

// music recognition (app/plinth/recognition.py)
export interface Track {
  title: string
  artist: string
  album: string
  year: string
  link: string
  source: string
  since: number
  cover_id: string
  collection?: { title: string, artist: string, year: number, format: string } | null
  colors: Palette | null
}

export interface RecognitionStatus {
  state: 'off' | 'waiting' | 'searching' | 'found' | 'no_match' | 'error' | 'mic_off' | 'speech'
  message: string
  last_try: number
  track: Track | null
  track_version: number
  source_status?: SourceStatus
}

// title sources (app/plinth/tracksource.py): a player in the network reports the title itself
export interface SourceStatus {
  state: 'off' | 'waiting' | 'playing' | 'unknown' | 'paused' | 'error'
  message: string
  place: string
  active: boolean
}

export interface TitleSource {
  id: string
  name: string
  description: string
  settings_schema: SettingSchema[]
  settings: Record<string, SettingValue>
  secrets_set: string[]
}

export interface RecognitionService {
  id: string
  name: string
  description: string
  privacy: string
  sends_audio: boolean
  snippet_seconds: number
  min_interval: number
  builtin: boolean
  settings_schema: SettingSchema[]
  settings: Record<string, SettingValue>
  secrets_set: string[]
}

export interface RecognitionInfo extends RecognitionStatus {
  source: string
  source_missing: boolean
  source_fallback: boolean
  sources: TitleSource[]
  service: string
  service_missing: boolean
  interval: string
  detect_changes: boolean
  library: boolean
  intervals: { value: string, label: string }[]
  services: RecognitionService[]
}

// ---------- Katalog ----------
export interface CatalogEntry {
  id: string
  name: string
  version: string
  description: string
  author: string
  api_version: number
  official: boolean
  size: number
  views: string[]
  recognizers: { name: string, sends_audio: boolean }[]
  sources?: string[]
  requirements: string[]
  status: 'available' | 'installed' | 'update' | 'needs_update'
}

export interface CatalogInfo {
  available: boolean
  error: string
  checked: number
  updates: number
  plugins: CatalogEntry[]
}

// ---------- Eigene Bibliothek ----------
export interface LibrarySong {
  id: number
  title: string
  artist: string
  album: string
  year: string
  duration: number
  cover: boolean
  added: number
  learned: number
  parts: [number, number][]
  source: string
  codes: number
  hits: number
  last_hit: number | null
  share: number
}

export interface LibraryInfo {
  enabled: boolean
  service: string
  stats: { songs: number, codes: number, bytes: number, learned: number }
  learning: { title: string, artist: string, seconds: number } | null
  songs: LibrarySong[]
  total: number
  offset: number
  limit: number
}
