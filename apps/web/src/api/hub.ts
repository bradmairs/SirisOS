import { answer, askingFor, type Secrets } from "./approval";
import { api, json, request } from "./client";
import { noteWithCopy, searchWithCopy } from "./offlineNotes";
import { readEvents } from "./sse";
import { readNdjson, type VoiceEvent } from "./voice";
import type {
  HomeControls,
  BrainArchived, BrainDeleted, BrainDeleteResult, BrainHit, BrainInsights, BrainNote, CameraLook, ChatEvent, CardContext, ConversationSummary, HubApp, Hud, Inbox, InboxEvent, InboxItem,
  PendingToolCall, ProtocolCatalogue, ProtocolDef, ProtocolPreview, ProtocolRunResult, ProtocolStepDef, SirisMemory, SirisWidgets,
} from "./types";

export const hub = {
  apps: (opts: { widgets?: boolean; fresh?: boolean } = {}) =>
    hub.appsWithGuest(opts).then((r) => r.apps),
  /** The apps, and whether SirisAI's guest mode is hiding the personal widgets. */
  appsWithGuest: (opts: { widgets?: boolean; fresh?: boolean } = {}) =>
    api<{ apps: HubApp[]; guest_mode?: boolean; test_mode?: boolean }>(
      `/api/v1/hub/apps?widgets=${opts.widgets ? "true" : "false"}&fresh=${opts.fresh ? "true" : "false"}`,
    ),
  app: (id: string, fresh = false) => api<HubApp>(`/api/v1/hub/apps/${encodeURIComponent(id)}?fresh=${fresh}`),
};

export interface BrainReviewItem {
  title: string;
  path: string;
  links: number;
  as_of: string;
  excerpt: string;
  card?: string;
}

export interface BrainDebrief {
  asked: string | null;
  answered: string | null;
  /** SirisAI 7.29: the day "nothing this week" was pressed; absent from older SirisAI. */
  dismissed?: string | null;
  open: boolean;
  projects: string[];
  cpeng_question: string | null;
}

export interface BrainDebriefAnswers {
  project: string;
  decided: string;
  went_wrong: string;
  differently: string;
  cpeng: string;
}

export const brain = {
  search: (q: string, limit = 12) => searchWithCopy(() => api<BrainHit[]>(`/api/v1/brain/search?q=${encodeURIComponent(q)}&limit=${limit}`), q, limit),
  /** 11.4: the most recently updated notes (for Get ready for offline). */
  recent: (limit = 30) => api<{ title: string }[]>(`/api/v1/brain/recent?limit=${limit}`),
  map: () => request("/api/v1/brain/map.html").then((r) => r.text()),
  /** A picture in a note, by the name or path the note gives it (SirisAI 4.140.0). */
  picture: async (name: string) => URL.createObjectURL(await (await request(`/api/v1/brain/picture?name=${encodeURIComponent(name)}`)).blob()),
  today: () => api<{ date: string; items: { title: string; action: string }[] }>("/api/v1/brain/today"),
  inboxCount: () => api<{ count: number }>("/api/v1/brain/inbox/count"),
  insights: (days = 30) => api<BrainInsights>(`/api/v1/brain/insights?days=${days}`),
  link: (a: string, b: string) => api<{ action: string; a: string; b: string }>("/api/v1/brain/link", json({ a, b })),
  notRelated: (a: string, b: string) => api<{ action: string; a: string; b: string }>("/api/v1/brain/not-related", json({ a, b })),
  skipLink: (a: string, b: string) => api<{ action: string; a: string; b: string }>("/api/v1/brain/skip-link", json({ a, b })),
  looksRight: (a: string, b: string) => api<{ action: string; a: string; b: string }>("/api/v1/brain/looks-right", json({ a, b })),
  unlink: (a: string, b: string) => api<{ action: string; a: string; b: string }>("/api/v1/brain/unlink", json({ a, b })),
  /** Tick a task in a note, or with no task mark the project finished. */
  done: (note: string, task?: string) =>
    api<{ action: "done" | "project-done" | "already-done"; note: string; task: string | null }>("/api/v1/brain/done", json(task ? { note, task } : { note })),
  /** Notes Siris wrote that Brad hasn't checked, most connected first, each with its card (vault engine 3.02). */
  review: (count = 5) => api<BrainReviewItem[]>(`/api/v1/brain/review?count=${count}`),
  /** Brad checked this note and it's right. */
  reviewLater: (title: string) => api<{ ok: boolean }>("/api/v1/brain/review/later", json({ title })),
  reviewed: (title: string) => api<{ reviewed: boolean; title: string; date?: string }>("/api/v1/brain/reviewed", json({ title })),
  /** This week's Friday debrief (SirisAI 7.07; 7.29: open on Friday only, until answered or dismissed). */
  debrief: () => api<BrainDebrief>("/api/v1/brain/debrief"),
  dismissDebrief: () => api<BrainDebrief>("/api/v1/brain/debrief/dismiss", { method: "POST" }),
  answerDebrief: (answers: BrainDebriefAnswers) =>
    api<{ filed: string; decision: boolean; lesson: boolean }>("/api/v1/brain/debrief", json(answers)),
  autolink: () => api<{ linked: { a: string; b: string; confidence: number | null }[]; deferred: number }>("/api/v1/brain/autolink", { method: "POST" }),
  note: (title: string) => noteWithCopy(() => api<BrainNote>(`/api/v1/brain/note?title=${encodeURIComponent(title)}`), title),
  /** Leaves search, links and the map. Restorable unless `permanent`. */
  remove: (title: string, permanent = false) => api<BrainDeleteResult>("/api/v1/brain/delete", json({ title, permanent })),
  restore: (title: string) => api<BrainDeleteResult>("/api/v1/brain/restore", json({ title })),
  /** Replace a note's text (7.2). `version` is from the note as opened; a newer note refuses the edit. */
  edit: (title: string, body: string, version?: string | null) =>
    api<{ action: "edited" | "unchanged"; title: string; path: string; links_added: string[]; version: string }>("/api/v1/brain/edit", json({ title, body, version: version ?? null })),
  purge: (title: string) => api<BrainDeleteResult>("/api/v1/brain/purge", json({ title })),
  deleted: () => api<BrainDeleted[]>("/api/v1/brain/deleted"),
  /** Notes in Siris' archive, newest first (SirisAI 4.57). */
  archived: () => api<BrainArchived[]>("/api/v1/brain/archived"),
  capture: (body: { text?: string; url?: string; title?: string; tags?: string[]; image?: string }) =>
    api<{ saved: boolean; title: string; action?: string }>("/api/v1/brain/capture", json(body)),
  /** A voice memo to text, through SirisAI's speech-to-text. */
  transcribe: async (audio: Blob) => {
    const form = new FormData();
    form.append("file", audio, "memo.wav");
    return api<{ text: string }>("/api/v1/assistant/voice/transcribe", { method: "POST", body: form });
  },
};

/** The inbox (ADR 110): SirisAI's attention feed plus SirisOS's own items. */
export const inbox = {
  list: () => api<Inbox>("/api/v1/attention"),
  /** `pin`: SirisAI's approval PIN, when it asks for one (a 403 "pin_required", asked on the card). A server's sudo password is
   * asked for by the prompt (approval.ts). `body`: what was typed, such as a new device's name. */
  act: async (id: string, action: string, pin?: string, body?: string) => {
    const secrets: Secrets = pin ? { pin } : {};
    for (;;) {
      try {
        return await api<{ item: Partial<InboxItem> & { id: string }; result: unknown }>(`/api/v1/attention/${encodeURIComponent(id)}/act`, json({ action, ...(body ? { body } : {}), ...secrets }));
      } catch (e) {
        const message = e instanceof Error ? e.message : String(e);
        if (!/^(SirisAI: )?sudo_/.test(message)) throw e;
        await answer(message, secrets, e);
      }
    }
  },
  dismiss: (id: string) => api<{ item: { id: string } }>(`/api/v1/attention/${encodeURIComponent(id)}/dismiss`, { method: "POST" }),
  /** Live: a snapshot first, then each change. Ends when the connection does. */
  async *stream(signal?: AbortSignal): AsyncGenerator<InboxEvent> {
    const response = await request("/api/v1/attention/stream", { signal });
    if (!response.body) return;
    yield* readEvents<InboxEvent>(response.body);
  },
};

/** 12.94.0 (SirisAI): something it's been asked to do. `every` is a Home Assistant automation it made. */
export interface Planned { id: string; kind: "once" | "when" | "every"; what: string; when?: string | null; at?: string | null; until?: string | null; on: boolean; broken: boolean; last_ran?: string | null }
export interface PlannedList { guest_mode: boolean; planned: Planned[] | null }

export const assistant = {
  planned: () => api<PlannedList>("/api/v1/assistant/planned"),
  pausePlanned: (id: string, on: boolean) => api<PlannedList>(`/api/v1/assistant/planned/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ on }) }),
  removePlanned: (id: string) => api<PlannedList>(`/api/v1/assistant/planned/${encodeURIComponent(id)}`, { method: "DELETE" }),
  hud: () => api<Hud>("/api/v1/assistant/hud"),
  widgets: () => api<SirisWidgets>("/api/v1/assistant/widgets"),
  protocol: (name: string) => api<ProtocolPreview>(`/api/v1/assistant/protocols/${encodeURIComponent(name)}`),
  runProtocol: (name: string) => api<ProtocolRunResult>(`/api/v1/assistant/protocols/${encodeURIComponent(name)}/run`, json({ confirmed: true })),
  undoProtocol: () => api<ProtocolRunResult>("/api/v1/assistant/protocols/undo", json({ confirmed: true })),
  /** The editor (4.91): every protocol with its steps, and what a step can do. */
  protocols: () => api<ProtocolCatalogue>("/api/v1/assistant/protocols"),
  /** 7.9: turn a protocol on or off, and its notifications (SirisAI 5.11). */
  switchProtocol: (name: string, body: { active?: boolean; notify?: boolean }) =>
    api<{ name: string; active: boolean; notify: boolean }>(`/api/v1/assistant/protocols/${encodeURIComponent(name)}/switches`, { method: "PUT", body: JSON.stringify(body) }),
  saveProtocol: (name: string, body: { description: string; steps: ProtocolStepDef[] }) =>
    api<ProtocolDef>(`/api/v1/assistant/protocols/${encodeURIComponent(name)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteProtocol: (name: string) =>
    api<{ name: string; deleted: boolean; restored_builtin: boolean }>(`/api/v1/assistant/protocols/${encodeURIComponent(name)}`, { method: "DELETE" }),
  look: (camera: string, question?: string) =>
    api<CameraLook>(`/api/v1/assistant/cameras/${encodeURIComponent(camera)}/look`, json(question ? { question } : {})),
  /** The camera's latest frame as an object URL (the request carries the session token). Revoke it when done. */
  frame: (camera: string) =>
    request(`/api/v1/assistant/cameras/${encodeURIComponent(camera)}/latest.jpg?t=${Date.now()}`).then((r) => r.blob()).then((b) => URL.createObjectURL(b)),
  controls: () => api<HomeControls>("/api/v1/assistant/controls"),
  control: (entityId: string, action: string, confirmed = false) =>
    api<{ entity_id: string; action: string; state: string | null }>(`/api/v1/assistant/controls/${encodeURIComponent(entityId)}`, json({ action, confirmed })),
  scene: (id: string) => api<{ entity_id: string; action: string }>(`/api/v1/assistant/scenes/${encodeURIComponent(id)}/run`, { method: "POST" }),
  voice: () => api<{ stt: boolean; tts: boolean }>("/api/v1/assistant/voice"),
  /** 10.01: "Not right" on the last answer; SirisAI (7.17) turns it into a test it keeps checking. */
  feedback: (conversationId: string, note = "") =>
    api<{ request: string; case: { expect?: string[]; avoid?: string[] } | null }>("/api/v1/assistant/feedback", json({ conversation_id: conversationId, note })),
  /** One voice turn: a recording (or typed text) in, transcript + spoken sentences out. */
  async *converse(input: { audio?: Blob; text?: string }, conversationId?: string | null, signal?: AbortSignal): AsyncGenerator<VoiceEvent> {
    const form = new FormData();
    if (input.audio) form.append("file", input.audio, "sirisos.wav");
    if (input.text) form.append("text", input.text);
    if (conversationId) form.append("conversation_id", conversationId);
    const response = await request("/api/v1/assistant/voice/converse", { method: "POST", body: form, signal });
    if (!response.body) return;
    yield* readNdjson<VoiceEvent>(response.body);
  },
  conversations: (limit = 20) => api<ConversationSummary[]>(`/api/v1/assistant/conversations?limit=${limit}`),
  /** By words and dates (7.3, SirisAI 4.6), each with the title and summary SirisAI wrote. */
  searchConversations: async (q: string, since = ""): Promise<ConversationSummary[]> => {
    const params = new URLSearchParams({ q });
    if (since) params.set("since", since);
    const found = await api<{ conversation_id: string; title: string; summary: string; last_at: string; matches: string[] }[]>(
      `/api/v1/assistant/conversations/search?${params}`,
    );
    return found.map((c) => ({ conversation_id: c.conversation_id, started_with: c.title, last_at: c.last_at, summary: c.summary, matches: c.matches }));
  },
  conversation: (id: string) =>
    api<{ role: string; content: string | null; tool_name: string | null; created_at: string }[]>(
      `/api/v1/assistant/conversations/${encodeURIComponent(id)}`,
    ),
  /** `card` (12.72): the card in "Needs you" this was typed on, so a few words are enough. */
  async *chat(prompt: string, conversationId?: string | null, signal?: AbortSignal, card?: CardContext): AsyncGenerator<ChatEvent> {
    const response = await request("/api/v1/assistant/chat/stream", {
      ...json({ prompt, conversation_id: conversationId ?? undefined, card }),
      signal,
    });
    if (!response.body) return;
    yield* readEvents<ChatEvent>(response.body);
  },
  async *confirm(conversationId: string, call: PendingToolCall, usePlanner: boolean, signal?: AbortSignal): AsyncGenerator<ChatEvent> {
    // SirisAI can stop for its PIN (before anything starts) or a server's sudo password (once the tool asks): both are
    // asked for here, and the approval is sent again with them.
    const secrets: Secrets = {};
    let shown = false;   // the step is on screen already: don't add it twice
    for (;;) {
      let wants: string | null = null;
      try {
        const response = await request("/api/v1/assistant/chat/confirm/stream", {
          ...json({ conversation_id: conversationId, tool_name: call.name, arguments: call.arguments, use_planner: usePlanner, ...secrets }),
          signal,
        });
        if (!response.body) return;
        let held: ChatEvent | null = null;   // "it failed" isn't said until it's known not to be a question
        for await (const event of readEvents<ChatEvent>(response.body)) {
          if (event.type === "error" && /^sudo_/.test(event.detail ?? "")) { wants = event.detail; break; }
          if (held) { yield held; held = null; }
          if (event.type === "tool_end" && event.status === "error") held = event;
          else if (event.type === "tool_start" && event.name === call.name && shown) continue;
          else { shown ||= event.type === "tool_start" && event.name === call.name; yield event; }
        }
        if (wants === null) { if (held) yield held; return; }
      } catch (e) {
        const message = e instanceof Error ? e.message : String(e);
        if (!askingFor(message)) throw e;
        wants = message;
      }
      await answer(wants, secrets);
    }
  },
};

/** SirisAI's own memories, which feed the brain. Deleting one can't be undone. */
export const memories = {
  list: (query = "", limit = 50) =>
    api<SirisMemory[]>(`/api/v1/memories?limit=${limit}${query.trim() ? `&query=${encodeURIComponent(query.trim())}` : ""}`),
  remove: (id: number) => api<void>(`/api/v1/memories/${id}`, { method: "DELETE" }),
  edit: (id: number, content: string) => api<SirisMemory>(`/api/v1/memories/${id}`, { method: "PUT", body: JSON.stringify({ content }) }),
};

/** Who counts as home (7.2): away suggestions only once every one of these phones has left. */
export interface PresencePhone { name: string; source: "settings" | "added"; home: boolean | null }
export const presence = {
  get: () => api<{ home: boolean | null; checked_at: string | null; since: string | null; phones?: PresencePhone[] }>("/api/v1/presence"),
  setAdded: (added: string[]) => api<{ home: boolean | null; phones?: PresencePhone[] }>("/api/v1/presence/phones", { method: "PUT", body: JSON.stringify({ added }) }),
};
