export type AppState = "ok" | "degraded" | "down" | "unconfigured";
export type Tone = "neutral" | "good" | "warning" | "critical";
export type Category = "assistant" | "work" | "engineering" | "life";

export interface AppStatus {
  state: AppState;
  detail: string;
  latency_ms: number | null;
  version: string | null;
  checked_at: string;
}

export interface Metric {
  label: string;
  value: string;
  tone: Tone;
}

export interface WidgetItem {
  title: string;
  subtitle: string;
  url: string | null;
  tone: Tone;
}

export interface Widget {
  title: string;
  metrics: Metric[];
  items: WidgetItem[];
  empty: string;
  updated_at: string;
}

export type WidgetResult = Widget | { error: string };

export interface HubApp {
  id: string;
  name: string;
  category: Category;
  icon: string;
  description: string;
  launch_url: string | null;
  launch_only: boolean;
  configured: boolean;
  status: AppStatus;
  widget?: WidgetResult | null;
}

export interface PendingToolCall {
  name: string;
  arguments: Record<string, unknown>;
}

export interface ToolCallResult {
  name: string;
  arguments: Record<string, unknown>;
  result: unknown;
}

export interface ChatResponse {
  conversation_id: string;
  response: string | null;
  tool_call: ToolCallResult | null;
  confirmation_required: PendingToolCall | null;
  plan: ToolCallResult[] | null;
  used_planner: boolean;
}

export type ChatEvent =
  | { type: "status"; message: string }
  | { type: "thinking"; delta: string }
  | { type: "content"; delta: string }
  | { type: "tool_start"; name: string; arguments: Record<string, unknown> }
  | { type: "tool_end"; name: string; status: "ok" | "error" | "needs_confirmation" }
  | { type: "final"; response: ChatResponse }
  | { type: "error"; status: number; detail: string };

export interface ConversationSummary {
  conversation_id: string;
  started_with: string;
  last_at: string;
  /** From a search (7.3, SirisAI 4.6): what came of it, and the lines that matched. */
  summary?: string;
  matches?: string[];
}

export interface BrainHit {
  title: string;
  path?: string;
  type?: string;
  tags?: string[];
  excerpts?: string[];
}

/** The vault engine's `brain.py insights`, via SirisAI's /siris/brain/insights. */
export interface BrainInsights {
  date: string;
  highlights: string[];
  summary: {
    notes: number;
    links: number;
    learned_by_siris: number;
    links_per_note: number;
    this_week: number;
    previous_week: number;
    streak_days: number;
    open_tasks: number;
    inbox: number;
  };
  activity: { date: string; notes: number }[];
  topics: { tag: string; notes: number; previous: number }[];
  hubs: { title: string; links: number }[];
  orphans: string[];
  stale_projects: { title: string; last_activity: string; days_idle: number }[];
  deadlines: { title: string; due: string; days_left: number }[];
  overdue_tasks: { task: string; note: string; due: string; days_late: number }[];
  inbox: { count: number; oldest: string | null };
  gaps: Record<string, number>;
  /** What's left of this week's batch (11.5): unsure pairs with a second reason, each decided once. */
  suggested_links: { a: string; b: string; score: number; confidence?: number | null; why: string; reasons?: string[] }[];
  /** This week's batch: how many, how many are left, and when the next one comes (Siris 3.02). */
  link_batch?: { week: string; next: string; total: number; left: number };
  /** Links Siris made itself in the last two weeks, under 85% sure, that you haven't kept or undone. */
  auto_linked?: { a: string; b: string; confidence: number | null; date: string }[];
  /** Confident pairs waiting for the next tidy (or "Link now"). */
  pending_auto_links?: number;
  link_thresholds?: {
    method: "embeddings" | "words";
    auto_min: number | null;
    suggest_min: number;
    basis: string;
    decisions: { linked: number; not_related: number; scored: number };
  };
}

/** What deleting or restoring a note did. */
export interface BrainDeleteResult {
  action: string;
  title: string;
  path?: string;
  permanent?: boolean;
  linked_from?: string[];
  relinked?: string[];
}

/** A deleted note, newest first; `restorable` is false once it's deleted permanently. */
export interface BrainArchived {
  title: string;
  path: string;
  type: string;
  date: string;
  /** Inbox (filed captures), Merged (folded into another note), History (a live note's older updates), or "". */
  folder: string;
  excerpt: string;
}

export interface BrainDeleted {
  title: string;
  type: string;
  path: string;
  date: string;
  linked_from: string[];
  restorable: boolean;
}

/** One of SirisAI's own memories (what `remember` saved). */
export interface SirisMemory {
  id: number;
  position: number;
  content: string;
  created_at: string;
  recall_count: number;
  last_recalled_at: string | null;
}

export interface BrainNote {
  title: string;
  path: string;
  links: string[];
  backlinks: string[];
  /** The note's Markdown, without its frontmatter. */
  body?: string;
  tags?: string[];
  aliases?: string[];
  /** When it was last updated (YYYY-MM-DD). */
  as_of?: string | null;
  /** A fingerprint of the note as read (engine 1.98), sent back with an edit. */
  version?: string;
}

export function isWidget(w: WidgetResult | null | undefined): w is Widget {
  return !!w && !("error" in w);
}

/** SirisAI's /siris/hud/summary, as proxied at /api/v1/assistant/hud. Every block is optional. */
export interface Hud {
  time?: string;
  system?: {
    cpu_percent: number;
    cpu_count?: number;
    memory?: { total_gb: number; used_gb: number; percent_used: number };
    disk?: Record<string, { total_gb: number; used_gb: number; percent_used: number }>;
    temperatures_celsius?: Record<string, number>;
  } | null;
  weather?: {
    temperature_c: number;
    humidity_percent?: number | null;
    wind_speed_kmh?: number | null;
    precipitation_mm?: number | null;
    conditions: string;
  } | null;
  next_events?: { summary: string; start: string }[];
  parcels?: Record<string, unknown>[];
  autonomy?: { time: string; local_time: string; tool: string; what: string; why?: string; outcome: string }[];
  brain?: { title: string; action: string }[] | null;
}

// -- SirisAI hub contract v1, as SirisOS relays it (ADR 110) -------------------

export interface InboxAction {
  id: string;
  label: string;
  style: "primary" | "secondary" | "danger";
  confirm?: string | null;
}

/** One inbox item: SirisAI's (`ai:` ids, its own actions) or SirisOS's own (`os:` ids, dismiss only). */
export interface InboxItem {
  id: string;
  origin: "sirisai" | "sirisos";
  kind: "alert" | "confirm" | "suggestion" | "review" | "waiting" | "notice";
  severity: "urgent" | "attention" | "info";
  title: string;
  body: string;
  source: string;
  app: string;
  url: string | null;
  link: string | null;
  actions: InboxAction[];
  created_at: string;
  updated_at: string;
}

/** The card a reply was typed on (12.71). `id`: SirisAI's own number for one of its cards. */
export interface CardContext { id?: number; title: string; body: string; app: string }

export interface InboxCounts {
  open: number;
  urgent: number;
}

export interface Inbox {
  items: InboxItem[];
  counts: InboxCounts;
  unavailable?: string[];
}

export interface InboxEvent {
  type: "snapshot" | "upsert" | "remove";
  items: InboxItem[];
  counts: InboxCounts;
}

export interface SirisCar {
  name: string;
  summary: string;
  battery_percent: number | null;
  range: number | null;
  range_unit: string | null;
  charging: boolean | null;
  plugged_in: boolean | null;
  locked: boolean | null;
  location: string | null;
  low_battery: boolean;
}

export interface SirisParcel {
  id: number;
  label: string;
  status: string | null;
  status_text: string | null;
  eta: string | null;
  last_event: string | null;
}

export interface SirisEnergy {
  configured: boolean;
  cheap_now: boolean;
  reasons: string[];
  solar_watts: number | null;
  price: number | null;
  next_cheap_window: string | null;
  waiting_jobs: number;
}

export interface SirisProtocol {
  name: string;
  description: string;
  builtin: boolean;
  steps: string[];
  /** 7.9 (SirisAI 5.11): off, it never runs or gets offered; notify off, nothing about it reaches the phone. */
  active?: boolean;
  notify?: boolean;
}

/** One step of a protocol, as the editor reads and saves it (SirisAI 2.91). */
export interface ProtocolStepDef {
  tool: string;
  arguments: Record<string, unknown>;
  label?: string | null;
  /** nobody_home, someone_home, night, day, {entity, state|not_state}, or null for always. */
  when?: string | { entity: string; state?: string; not_state?: string } | null;
  undo?: Record<string, unknown> | null;
}

export interface ProtocolDef {
  name: string;
  description: string;
  /** A built-in as it comes. */
  builtin: boolean;
  /** Your version of a built-in: deleting it brings the original back. */
  customised: boolean;
  steps: ProtocolStepDef[];
  /** 7.9 (SirisAI 5.11): on, it can run; off, it never runs or gets offered. */
  active?: boolean;
  /** 7.9: off, nothing about it reaches the phone, and its own notify steps are skipped. */
  notify?: boolean;
}

export interface ProtocolCatalogue {
  protocols: ProtocolDef[];
  /** Home Assistant actions a step can take, per domain. */
  actions: Record<string, string[]>;
  entities: { entity_id: string; name: string; domain: string; device_class?: string | null }[];
  home_assistant: boolean;
}

export interface SirisWidgets {
  generated_at: string;
  guest_mode: boolean;
  hidden: string[];
  car: SirisCar | null;
  parcels: SirisParcel[] | null;
  energy: SirisEnergy | null;
  protocols: SirisProtocol[];
  last_protocol: { protocol: string | null; at: string | null; undone: boolean; can_undo: boolean } | null;
  cameras: string[];
  autonomy: { summary: string; items: { time: string; local_time: string | null; what: string; why: string | null; tool: string; outcome: string; verified: boolean | null }[] } | null;
  attention: InboxCounts;
  unavailable: string[];
}

export interface ProtocolPreview {
  name: string;
  description: string;
  steps: { label: string; tool: string; would_run: boolean; reason: string | null }[];
}

export interface ProtocolRunResult {
  name: string;
  ran: string[];
  skipped: string[];
  failed: string[];
  can_undo: boolean;
}

export interface CameraLook {
  camera: string;
  description: string;
  question: string | null;
}

/** Home controls (SirisOS 4.2, SirisAI 2.46). */
export interface HomeControl {
  entity_id: string;
  name: string;
  kind: "light" | "switch" | "garage" | "lock";
  state: string;
  brightness_pct: number | null;
  /** Set when the action needs a yes first (garage doors, unlocking). */
  confirm: string | null;
}

export interface HomeControls {
  configured: boolean;
  guest_mode: boolean;
  controls: HomeControl[];
  scenes: { id: string; name: string; source: "siris" | "home_assistant" }[];
}

