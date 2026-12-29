import { api, json, request } from "./client";
import { today } from "../lib/day";

/** 12.37: when SETSTRA last sent its workouts. */
export type SetstraStatus = { last_sync: string | null; app_version: string | null; removed: number };

/** 12.37: SETSTRA logs the workouts once it has synced: SirisOS's gym is then its overview (history, progress, stats). */
export const inSetstra = (g: { setstra?: SetstraStatus } | null | undefined): boolean => !!g?.setstra?.last_sync;

export type Kind = "weight" | "bodyweight" | "time" | "cardio";
export interface Exercise { id: string; name: string; primary: string; secondary: string[]; equipment: string; kind: Kind; custom: boolean;
  /** 9.6: the weight is help (less is harder), and one arm or leg at a time (volume counts both sides). */
  assisted?: boolean; per_side?: boolean;
  /** 9.7: whether it has a picture (the library's, or yours). */
  image?: boolean }
export interface GoodSessions {
  findings: { key: string; text: string; gap: number; with: number; without: number; sessions: number; counts: string }[];
  scored: number; health: boolean; note: string | null;
}
export interface SetLog { reps?: number | null; weight?: number | null; seconds?: number | null; km?: number | null; done: boolean; type: "normal" | "warmup" | "drop" | "failure" | "amrap" | "restpause"; rpe?: number | null;
  /** 12.15: reps left in the tank, from "How many more could you have done?" */
  rir?: number | null;
  /** When it was ticked done (6.96), to line it up with the Watch's heart rate. */
  at?: string | null;
  /** 11.9: last session's numbers (or the suggestion), shown faintly in the empty boxes; a tick without typing uses them.
   * Only on the phone while the workout's on: never saved. */
  hint?: { weight?: number | null; reps?: number | null } | null }
export interface EffortExercise { exercise: string; sets: number; avg_hr: number | null; peak_hr: number | null; peak_share: number | null; effort: number | null; rpe: number | null; recovery_bpm: number | null; e1rm: number | null }
export interface Effort {
  linked: boolean; why?: string; text?: string; advice?: string[]; watch?: { name: string; start: string; end: string }; max_hr?: number; resolution_s?: number;
  avg_hr?: number | null; peak_hr?: number | null; kj?: number | null; zones_min?: number[]; exercises?: EffortExercise[];
  sets?: { exercise: string; set: number; type: string; weight: number | null; reps: number | null; at: string; avg_hr: number | null; peak_hr: number | null; recovery_bpm: number | null }[];
  timeline?: [string, number, number][];
}
export interface EntryLog { exercise: string; sets: SetLog[]; note?: string; group?: string | null }
export interface Session { id: string; title: string; started_at: string; ended_at?: string | null; routine_id?: string | null; day?: number | null; entries: EntryLog[]; note?: string; bodyweight?: number | null; gym?: string | null; deload?: boolean; review?: "" | "real" | "wrong";
  /** On the phone only (7.8): a saved workout reopened to correct it. Finishing re-saves it (same id) with its own times. */
  editing?: boolean;
  /** How it felt, 1 (awful) to 5 (great), tapped after finishing (8.7). */
  feel?: number | null;
  /** 12.68: "How hard was it?" in My SETSTRA, 1 to 10. */
  rating?: number | null }
export type Progression = "double" | "linear" | "percent";
export interface PlanExercise { exercise: string; sets: number; reps: string; rest_s: number; note?: string; group?: string | null; progression?: Progression; percents?: number[] }
/** `weekdays`: 0 = Monday … 6 = Sunday (6.94); empty: in turn. */
export interface RoutineDay { name: string; exercises: PlanExercise[]; weekdays?: number[] }
export interface WeekSchedule { today: number | null; rest: boolean; next: { day: number; date: string; weekday: string } | null; week: { weekday: string; day: number | null; name: string | null }[] }
export interface Routine { id: string; name: string; days: RoutineDay[]; note?: string; active: boolean;
  /** 8.8: a lighter week every N weeks, and blocks of `block_weeks` after which the next block is proposed. */
  deload_every?: number | null; block_weeks?: number; block_started?: string | null }
export interface GymProfile { id: string; name: string; bar: number; plates: number[]; dumbbells: number[]; stack_step?: number | null; swaps?: Record<string, string> }
export interface WarmupStep { percent: number; reps: number }
export interface GymSettings {
  unit: "kg"; bar: number; plates: number[]; increment: number; rest_s: number;
  gyms: GymProfile[]; current_gym: string; warmups: boolean; warmup_steps: WarmupStep[]; muscle_targets?: Record<string, number[]>;
  shortcut_start?: string; shortcut_finish?: string; learn_rest?: boolean;
  /** 8.6: rest after an exercise's last set, and a Shortcut given each rest's seconds (e.g. a Clock timer, for a Live Activity). */
  rest_between_s?: number; shortcut_rest?: string;
  /** 8.8: keep the screen on in a workout; whether Siri has a key for logging sets (the key itself is never sent back). */
  /** 12.68: workouts a week aimed for, set in My SETSTRA. */
  weekly_goal?: number | null;
  keep_awake?: boolean; voice_key?: boolean; bodyweight_kg?: number | null;
  /** 11.14: RPE, set types and "how it felt" on the workout screen; off, they're behind More. */
  show_extras?: boolean;
}
export interface Suggest { weight: number | null; reps: number; why: string; seconds?: number; push?: boolean; per_set?: number[]; training_max?: number; last_note?: string | null; watch_effort?: number }
export type Area = "shoulder" | "elbow" | "wrist" | "lower back" | "knee";
export const AREAS: Area[] = ["shoulder", "elbow", "wrist", "lower back", "knee"];
export interface Niggle { id: string; area: Area; note: string; started: string; healed?: string | null }
export interface Video { id: string; date: string; exercise: string; session?: string | null; set?: number | null; weight?: number | null; reps?: number | null; note: string; type: string }
export interface Backup { name: string; tag: string; saved_at: string; bytes: number; sessions: number | null }
export interface Fitness { weight: number; first: string; latest: string; times: number; first_peak: number; latest_peak: number; delta_bpm: number; verdict: "fitter" | "harder" | "same"; text: string;
  series: { date: string; peak_hr: number; effort: number | null }[] }
export interface HeatDay { date: string; volume: number; sets: number; muscles: string[] }
export interface Summary { id: string; title: string; date: string; started_at: string; minutes: number | null; sets: number; exercises: number; volume: number; names: string[];
  /** Imported, and too big to be one workout (7.0): left out of records and stats until you say it's real. */
  held?: boolean; feel?: number | null;
  /** 12.68: "How hard was it?" in My SETSTRA, 1 to 10. */
  rating?: number | null }
/** 11.14: something a session note asked for: spare a sore area, swap at this gym, or a step up or down next time. */
export interface NoteAction { id: string; session: string; date: string; kind: "spare" | "swap" | "up" | "down"; area?: string; exercise?: string;
  name?: string; quote: string; text: string; status: string }
export interface Gym {
  settings: GymSettings; exercises: Exercise[]; routines: Routine[]; active: { routine: string; next_day: number; schedule?: WeekSchedule | null } | null;
  recent: Summary[]; week: { week_of: string; sessions: number; sets_by_muscle: Record<string, number>; volume: number; cardio_min?: number; cardio_km?: number; cardio_sessions?: number };
  streak_weeks: number; total_sessions: number; niggles?: Niggle[];
  /** 11.14: what session notes asked for, to approve. */
  note_actions?: NoteAction[];
  held?: Summary[]; muscles?: MuscleWeek[]; deload?: Deload; readiness?: { score: number | null; band: string | null; without_sleep?: boolean } | null;
  /** 12.12: SirisAI thinks you're likely getting sick (the signs); a rest day is suggested. */
  sick?: string[] | null;
  /** 8.7: each exercise's heaviest working set in the last year (the typo check), how recovered each muscle is,
   * how many routine exercises could link to your history, and sessions set aside with a start that wasn't a time. */
  recent_max?: Record<string, number>; recovery?: Recovery[]; links?: number; quarantined?: number; block?: BlockStatus | null; ai_waiting?: AiWaiting;
  /** 12.37: workouts are logged in SETSTRA (Brad's own build) and synced here; null until it first syncs. */
  setstra?: SetstraStatus;
}
export interface Recovery { muscle: string; last: string | null; hours: number | null; ready: number | null; /** 9.44 */ via?: "main" | "helper" | null;
  /** 12.51: worked out by My SETSTRA, and the run or ride it counted ("Running, 52 min, hard") */ from?: "setstra"; outside?: string }
export interface HistoryLink { exercise: string; name: string; sessions: number; options: { id: string; name: string; sessions: number; equipment: string | null }[] }
export interface ExerciseFix { id: string; name: string; sessions: number; now: { kind: Kind; equipment: string; primary: string }; change: Partial<{ kind: Kind; equipment: string; primary: string }> }
export interface Compare { date: string; title: string; sets: number; volume: number; minutes: number | null }
export interface MuscleWeek { muscle: string; sets: number; target: [number, number]; status: "under" | "in range" | "over" }
export interface Deload { active: boolean; until: string | null; suggest: boolean; why: string[]; snoozed_until?: string | null;
  planned?: { every: number; this_week: boolean; in_weeks: number; until: string | null } | null }
export type DayMode = "normal" | "tired" | "short";
export interface BlockStatus { routine: string; started: string; weeks: number; of: number; due: boolean }
export interface BlockChange { day: number; index: number; day_name: string; exercise: string; name: string; reps: string; sessions: number;
  verdict: "keep" | "swap" | "reps"; why: string; swap_to?: string; swap_name?: string; reps_to?: string }
export interface MuscleTrends { months: string[]; muscles: { muscle: string; series: number[]; total: number; change: number | null }[] }
export interface Watch { name: string; start: string; minutes: number | null; avg_hr: number | null; max_hr: number | null; kj: number | null }
export interface Strength { bodyweight: number | null; lifts: { exercise: string; name: string; best: number; date: string; this_year: number | null; last_year: number | null; ratio: number | null; level: string | null }[] }
export interface YearStats { sessions: number; hours: number; sets: number; volume: number }
export interface YearReview extends YearStats {
  year: number; previous: YearStats; months: { month: string; sessions: number; volume: number; records: number }[];
  muscles: { muscle: string; sets: number }[]; best: { exercise: string; name: string; e1rm: number; date: string }[];
}
/** 12.35: workouts saved while SirisAI was down or slow, which SirisOS sends again every few minutes. */
export interface AiWaiting { count: number; oldest: string | null; every_minutes: number }

export interface Plan { routine: string; day: number; title: string; gym?: string; deload?: boolean; readiness?: { score: number | null; band: string } | null; exercises: (PlanExercise & { name: string; kind: Kind; equipment?: string; last: SetLog[]; suggest: Suggest; warmups?: { weight: number; reps: number }[];
  niggle?: { area: string; swap: string | null; name?: string; why: string; from: string | null }; rest_learned?: { seconds: number; planned: number; why: string };
  /** 8.7: your best estimated 1RM (a new one gets a badge as you log) and heaviest set in the last year (the typo check). */
  best_e1rm?: number | null; recent_max?: number | null;
  /** 8.8: form cues, and a swap this gym always needs. */
  cues?: string; gym_swap?: { from: string; gym: string };
  /** 12.15: ask how many more reps were left after its last set; the best at each rep count; a plateau change being tried. */
  ask_rir?: boolean; rep_records?: Record<string, number>; breaker?: string })[];
  mode?: DayMode; mode_note?: string | null }
export interface GymRecord { exercise: string; name: string; kind: string; text: string }
export interface ExerciseImageInfo { source: "library" | "yours"; id?: string; name?: string; frames: number; chosen?: boolean }
export interface ExerciseDetail {
  exercise: Exercise;
  records: { heaviest?: { weight: number | null; reps: number | null; date: string; assisted?: boolean; load?: number | null }; e1rm?: { value: number; date: string }; rep_max?: Record<string, { weight: number; date: string }>;
    most_reps?: { reps: number; weight: number | null; date: string }; best_volume?: { volume: number; date: string } };
  series: { date: string; e1rm: number | null; best: number | null; volume: number; reps: number }[];
  history: { session: string; date: string; sets: SetLog[]; e1rm: number | null; volume: number }[];
  fitness?: Fitness | null; videos?: Video[]; cues?: string; cues_yours?: boolean;
  /** 12.68: your note kept with it in My SETSTRA. */
  note?: string;
  /** 9.65: 50-95% of your best estimated 1RM, loadable at the current gym (assisted: the help for that share). */
  /** 9.7: its picture: the library's (start and end of the movement) or yours; null for none. */
  image?: ExerciseImageInfo | null;
  percents?: { best: number; gym: string; assisted: boolean; rows: { percent: number; weight: number; reps: number | null }[] } | null;
}

export interface MergeDone { id: string; at: string; from_name: string; into: string; into_name: string; sets_moved: number; workouts: number }
export interface Duplicate { from: string; from_name: string; from_sets: number; into: string; into_name: string; into_sets: number; sure: boolean }
export interface CoachChange { area: string; title: string; why: string }
export interface Coach { date?: string; changes: CoachChange[]; looked_at?: string[]; enough: boolean; text: string }
export interface Morning {
  plan: { done: boolean; rest?: boolean; title: string; lifts?: { name: string; sets: number; reps: string; weight: number | null }[]; more?: number; note?: string | null; days_since?: number | null } | null;
  routine?: string; day?: number; gym?: string; shortcut?: string; readiness?: { score: number | null; band: string | null; without_sleep?: boolean } | null;
}

export interface ImportPreview {
  sets: number; workouts: number; from: string | null; to: string | null; replacing: number; already_logged?: string[]; jefit?: boolean; removing?: number;
  exercises: { name: string; sets: number; match: string | null; match_name: string | null; how: "exact" | "close" | "guess" | "none"; new_muscle: string }[];
}
/** What the weights in an import file are in; SETSTRA saves kilograms either way. */
export type ImportUnit = "auto" | "kg" | "lb";

export interface Measurement { id?: string; date: string; /** 12.71: typed in, kg and %. */ weight?: number | null; body_fat?: number | null; waist?: number | null; chest?: number | null; hips?: number | null; neck?: number | null;
  arm?: number | null; thigh?: number | null; calf?: number | null; note?: string;
  /** 12.77.0: each side on its own, as in My SETSTRA. */
  left_arm?: number | null; right_arm?: number | null; left_thigh?: number | null; right_thigh?: number | null; left_calf?: number | null; right_calf?: number | null;
  /** 12.93.0: from My SETSTRA. `forearm` is one figure for both, from an imported file, shown in both. */
  shoulders?: number | null; forearm?: number | null; left_forearm?: number | null; right_forearm?: number | null }
export interface Photo { id: string; date: string; pose: "front" | "side" | "back" | "other"; note: string }
export interface Body { measurements: Measurement[]; photos: Photo[]; weight: { date: string; kg: number; trend: number | null; typed?: boolean }[];
  /** 12.77.0: set in My SETSTRA, by the measurement's name. */
  goals?: Record<string, { target: number; set: string }> }
/** 12.71: how My SETSTRA looks and works on the iPhone, the same in both. */
export interface PhoneSettings {
  unit?: "kg" | "lb"; distance?: "km" | "mi" | null; length?: "cm" | "in" | null; today?: string[]; pictures?: Record<string, string>;
  rest_mode?: "time" | "heartTarget" | "heartAuto"; rest_heart_target?: number; warmup_sets?: number | null;
  suggest_deloads?: boolean; readiness_shapes?: boolean; ask_reps_left?: boolean; outside_recovery?: boolean; free_step?: number; free_switch?: number;
}
export type BuildGoal = "strength" | "muscle" | "general";
export type BuildEquipment = "gym" | "dumbbells" | "bodyweight";
export interface BuildRequest { text?: string; days?: number | null; goal?: BuildGoal | null; minutes?: number | null; equipment?: BuildEquipment | null; avoid?: string[] }
export interface Built { routine: Routine; chosen: { days: number; goal: BuildGoal; minutes: number; equipment: BuildEquipment; avoid: string[] }; read: Partial<BuildRequest>; note: string }

const G = "/api/v1/gym";
async function importFile<T>(file: File, unit: ImportUnit, choices?: Record<string, string>): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  body.append("unit", unit);
  body.append("dry_run", choices ? "false" : "true");
  if (choices) body.append("choices", JSON.stringify(choices));
  const r = await request(`${G}/import`, { method: "POST", body });
  return (await r.json()) as T;
}
/** 12.15: SETSTRA gets smarter. */
export interface GymSmart {
  plateaus: { offers: { exercise: string; name: string; best: number; recent: number; change: { kind: string; text: string }; text: string }[];
    trying: { exercise: string; name?: string; until: string; change: { text: string } }[]; finished: { exercise: string; text: string }[] };
  weak_spots: { id: string; text: string; fix: string | null; why: string }[];
  /** `reps` (12.68): none is an estimated 1RM, else the reps the target has to be lifted for. */
  goals: { exercise: string; name: string; target: number; by: string; reps?: number | null; now: number | null; projected: number | null; per_week_needed: number | null; state: string; text: string }[];
  running: { clashes: { date: string; day: string; run: string; text: string; move_to: string | null; day_index: number }[]; run_km: number; gym_days: number; heavy: boolean; text: string } | null;
  missed: { date: string; day_index: number; name: string; text: string; impact: string } | null;
  soreness: { date: string; session: string; muscles: string[] } | null;
  sore_prone: Record<string, number>;
}

export const gym = {
  smart: () => api<GymSmart>(`${G}/smart`),
  breaker: (exercise: string, decline = false) => api<unknown>(`${G}/plateaus/${encodeURIComponent(exercise)}`, json({ decline })),
  setLiftGoals: (goals: { exercise: string; target: number; by: string; reps: number | null }[]) => api<{ goals: GymSmart["goals"] }>(`${G}/lift-goals`, { ...json(goals), method: "PUT" }),
  missed: (action: "today" | "shift" | "skip") => api<{ text: string }>(`${G}/missed`, json({ action })),
  soreness: (levels: Record<string, "none" | "bit" | "very">) => api<unknown>(`${G}/soreness`, json({ levels })),
  moveForRun: (date: string, to: string, day_index: number) => api<unknown>(`${G}/running/move`, json({ date, to, day_index })),
  get: () => api<Gym>(G),
  settings: (s: GymSettings) => api<GymSettings>(`${G}/settings`, { method: "PUT", body: JSON.stringify(s) }),
  addExercise: (e: Pick<Exercise, "name" | "primary" | "secondary" | "equipment" | "kind">) => api<Exercise>(`${G}/exercises`, json(e)),
  /** 9.44: the main muscle and helpers a name says. */
  anatomy: (name: string) => api<{ primary: string | null; secondary: string[] }>(`${G}/anatomy?name=${encodeURIComponent(name)}`),
  exercise: (id: string) => api<ExerciseDetail>(`${G}/exercises/${encodeURIComponent(id)}`),
  /** 9.0: each exercise's sets last time, for exercises with no plan behind them. */
  last: (ids: string[], exclude?: string) =>
    api<{ last: Record<string, { date: string; sets: SetLog[] }> }>(`${G}/last?exercises=${encodeURIComponent(ids.join(","))}${exclude ? `&exclude=${encodeURIComponent(exclude)}` : ""}`),
  templates: () => api<{ templates: Routine[] }>(`${G}/templates`),
  addRoutine: (body: { template?: string; routine?: Omit<Routine, "id"> & { id?: string } }) => api<Routine>(`${G}/routines`, json(body)),
  saveRoutine: (r: Routine) => api<Routine>(`${G}/routines/${r.id}`, { method: "PUT", body: JSON.stringify(r) }),
  deleteRoutine: (id: string) => api<{ deleted: string }>(`${G}/routines/${id}`, { method: "DELETE" }),
  plan: (routine: string, day?: number, gymId?: string, mode: DayMode = "normal") =>
    api<Plan>(`${G}/plan?routine=${encodeURIComponent(routine)}${day != null ? `&day=${day}` : ""}${gymId ? `&gym=${encodeURIComponent(gymId)}` : ""}${mode !== "normal" ? `&mode=${mode}` : ""}`),
  /** 9.6: what goes with your best and worst sessions. */
  goodSessions: () => api<GoodSessions>(`${G}/good-sessions`),
  muscleTrends: (months = 24) => api<MuscleTrends>(`${G}/muscle-trends?months=${months}`),
  nextBlock: () => api<{ block: (BlockStatus & { changes: BlockChange[] }) | null }>(`${G}/next-block`),
  startBlock: (accept: number[]) => api<{ changed: number; block_started: string }>(`${G}/next-block`, json({ accept })),
  setCues: (id: string, text: string) => api<{ cues: string; yours: boolean }>(`${G}/exercises/${encodeURIComponent(id)}/cues`, { method: "PUT", body: JSON.stringify({ text }) }),
  gymSwap: (gymId: string, source: string, into: string | null) => api<{ swaps: Record<string, string> }>(`${G}/gyms/${encodeURIComponent(gymId)}/swaps`, json(into ? { source, into } : { source })),
  /** 12.35: workouts SirisAI hasn't got yet, sent now rather than at the next five-minute try. */
  sendWaiting: () => api<AiWaiting & { sent: number }>(`${G}/sirisai/send`, { method: "POST" }),
  voiceKey: () => api<{ key: string; url: string }>(`${G}/voice-key`, { method: "POST" }),
  dropVoiceKey: () => api<{ key: null }>(`${G}/voice-key`, { method: "DELETE" }),
  voiceLog: () => api<{ items: { id: string; text: string; parsed: { weight?: number | null; reps: number; rpe?: number; name?: string }; at: string }[] }>(`${G}/voice-log`),
  voiceAck: (ids: string[]) => api<{ taken: number }>(`${G}/voice-log/ack`, json({ ids })),
  warmups: (exercise: string, weight: number, gymId?: string) =>
    api<{ warmups: { weight: number; reps: number }[] }>(`${G}/warmups?exercise=${encodeURIComponent(exercise)}&weight=${weight}${gymId ? `&gym=${encodeURIComponent(gymId)}` : ""}`),
  heatmap: (days = 371) => api<{ days: HeatDay[] }>(`${G}/heatmap?days=${days}`),
  finish: (s: Session) => api<{ summary: Summary; records: GymRecord[]; ai_pending?: boolean; compare?: Compare | null; note_actions?: NoteAction[] }>(`${G}/sessions`, json(s)),
  /** 11.14: a note on a finished workout, read for what it asks; and answering what a note asked. */
  setNote: (id: string, note: string) => api<{ note: string; note_actions: NoteAction[] }>(`${G}/sessions/${encodeURIComponent(id)}/note`, { method: "PUT", body: JSON.stringify({ note }) }),
  noteAction: (id: string, act: "apply" | "dismiss") => api<{ done: string; actions: NoteAction[] }>(`${G}/note-actions/${encodeURIComponent(id)}`, json({ act })),
  feel: (id: string, feel: number) => api<{ id: string; feel: number }>(`${G}/sessions/${encodeURIComponent(id)}/feel`, json({ feel })),
  fixSets: (id: string, exercise: string, sets: { weight: number | null; reps: number | null; seconds?: number | null; km?: number | null }[]) =>
    api<{ summary: Summary; records: GymRecord[] }>(`${G}/sessions/${encodeURIComponent(id)}/sets`, { method: "PUT", body: JSON.stringify({ exercise, sets }) }),
  changeExercise: (id: string, changes: Partial<Pick<Exercise, "name" | "primary" | "secondary" | "equipment" | "kind">>) =>
    api<Exercise>(`${G}/exercises/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(changes) }),
  exerciseFixes: () => api<{ fixes: ExerciseFix[] }>(`${G}/exercise-fixes`),
  applyFixes: (ids: string[], keep = false) => api<{ changed?: number; kept?: number; fixes: ExerciseFix[] }>(`${G}/exercise-fixes`, json({ ids, keep })),
  links: () => api<{ links: HistoryLink[] }>(`${G}/links`),
  link: (source: string, into: string | null) => api<{ changed: number; links: HistoryLink[] }>(`${G}/links`, json(into ? { source, into } : { source, keep: true })),
  deloadLater: () => api<Deload>(`${G}/deload`, json({ on: false, later: true })),
  sessions: (month?: string) => api<{ sessions: Summary[] }>(`${G}/sessions${month ? `?month=${month}` : ""}`),
  session: (id: string) => api<Omit<Session, "entries"> & { summary: Summary; records: GymRecord[]; entries: (EntryLog & { name: string; assisted?: boolean; per_side?: boolean })[]; watch?: Watch | null }>(`${G}/sessions/${id}`),
  build: (b: BuildRequest) => api<Built>(`${G}/builder`, json(b)),
  body: () => api<Body>(`${G}/body`),
  phoneSettings: () => api<{ settings: PhoneSettings }>(`${G}/setstra/app`),
  setPhoneSettings: (changes: PhoneSettings) => api<{ settings: PhoneSettings }>(`${G}/setstra/app`, { method: "PUT", body: JSON.stringify(changes) }),
  addMeasurement: (m: Measurement) => api<Measurement>(`${G}/measurements`, json(m)),
  deleteMeasurement: (id: string) => api<{ deleted: string }>(`${G}/measurements/${id}`, { method: "DELETE" }),
  addPhoto: async (file: File, date: string, pose: Photo["pose"]) => {
    const body = new FormData();
    body.append("file", file);
    body.append("date", date);
    body.append("pose", pose);
    const r = await request(`${G}/photos`, { method: "POST", body });
    return (await r.json()) as Photo;
  },
  /** The photo as a blob URL (it needs the sign-in, so an <img src> can't fetch it itself). */
  /** 9.7: an exercise's picture (frame 0 the start of the movement, 1 the end), as an object URL. */
  imageUrl: async (id: string, frame = 0) => URL.createObjectURL(await (await request(`${G}/exercises/${encodeURIComponent(id)}/image?frame=${frame}`)).blob()),
  chooseImage: (id: string, body: { library_id?: string | null; none?: boolean }) =>
    api<{ image: ExerciseImageInfo | null }>(`${G}/exercises/${encodeURIComponent(id)}/image`, { method: "PUT", body: JSON.stringify(body) }),
  exercisePhoto: async (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return api<{ image: ExerciseImageInfo | null }>(`${G}/exercises/${encodeURIComponent(id)}/photo`, { method: "POST", body });
  },
  imageSearch: (q: string) => api<{ results: { id: string; name: string; equipment: string }[]; source: string }>(`${G}/image-search?q=${encodeURIComponent(q)}`),
  photoUrl: async (id: string) => URL.createObjectURL(await (await request(`${G}/photos/${id}`)).blob()),
  deletePhoto: (id: string) => api<{ deleted: string }>(`${G}/photos/${id}`, { method: "DELETE" }),
  niggles: () => api<{ niggles: Niggle[]; areas: Area[] }>(`${G}/niggles`),
  addNiggle: (area: Area, note = "") => api<Niggle>(`${G}/niggles`, json({ area, note })),
  healNiggle: (id: string) => api<Niggle>(`${G}/niggles/${id}/healed`, { method: "POST" }),
  addVideo: async (file: File, v: { exercise: string; session?: string; set?: number; weight?: number | null; reps?: number | null; note?: string }) => {
    const body = new FormData();
    body.append("file", file);
    for (const [k, val] of Object.entries(v)) if (val != null && val !== "") body.append(k, String(val));
    const r = await request(`${G}/videos`, { method: "POST", body });
    return (await r.json()) as Video;
  },
  /** The video as a blob URL (it needs the sign-in, like photos). */
  videoUrl: async (id: string) => URL.createObjectURL(await (await request(`${G}/videos/${id}`)).blob()),
  deleteVideo: (id: string) => api<{ deleted: string }>(`${G}/videos/${id}`, { method: "DELETE" }),
  refreshEffort: () => api<{ waiting: number }>(`${G}/effort/refresh`, { method: "POST" }),
  backups: () => api<{ backups: Backup[] }>(`${G}/backups`),
  restore: (name: string) => api<{ restored: string; sessions: number; saved_current_as: string | null }>(`${G}/backups/restore`, json({ name })),
  /** Download every set as CSV, or everything as JSON. */
  download: async (kind: "csv" | "json") => {
    const blob = await (await request(`${G}/export.${kind}`)).blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `setstra-${today()}.${kind}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  },
  rest: (seconds: number, next: string) => api<{ ringing_in: number }>(`${G}/rest`, json({ seconds, next })),
  stopRest: () => api<{ stopped: boolean }>(`${G}/rest`, { method: "DELETE" }),
  swap: (exercise: string, gymId?: string | null) =>
    api<{ options: { id: string; name: string; equipment: string; same_pattern: boolean; last: SetLog[]; weight: number | null }[] }>(
      `${G}/swap?exercise=${encodeURIComponent(exercise)}${gymId ? `&gym=${encodeURIComponent(gymId)}` : ""}`),
  protein: () => api<{ target_g: number | null; eaten_g: number | null; per_kg: number; bodyweight: number | null; training_day: boolean; left_g: number | null }>(`${G}/protein`),
  schedule: (dryRun: boolean, minutes = 60) =>
    api<{ slot: { start: string; end: string } | null; title?: string; detail?: string; added?: boolean }>(`${G}/schedule`, json({ minutes, dry_run: dryRun })),
  cleanup: (dryRun = false) => api<{ entries_removed: number; exercises_removed: number; names: string[]; sessions_kept: number }>(`${G}/cleanup?dry_run=${dryRun}`, { method: "POST" }),
  effort: (id: string) => api<Effort>(`${G}/sessions/${id}/effort`),
  review: (id: string, verdict: "" | "real" | "wrong") => api<{ id: string; review: string; left: number }>(`${G}/sessions/${id}/review`, json({ verdict })),
  duplicates: () => api<{ duplicates: Duplicate[] }>(`${G}/duplicates`),
  merge: (source: string, into: string) => api<{ sets_moved: number; workouts: number; merge?: string }>(`${G}/merge`, json({ source, into })),
  /** 8.6: they aren't the same; merges you can undo, and undoing one. */
  notSame: (source: string, into: string) => api<{ duplicates: Duplicate[] }>(`${G}/duplicates/dismiss`, json({ source, into })),
  merges: () => api<{ merges: MergeDone[] }>(`${G}/merges`),
  unmerge: (id: string) => api<{ exercise: string; name: string; sets_back: number; workouts: number }>(`${G}/merges/${encodeURIComponent(id)}/undo`, { method: "POST" }),
  coach: () => api<Coach>(`${G}/coach`),
  morning: () => api<Morning>(`${G}/morning`),
  deload: (on: boolean, days = 7) => api<Deload>(`${G}/deload`, json({ on, days })),
  strength: () => api<Strength>(`${G}/strength`),
  year: (y?: number) => api<YearReview>(`${G}/year${y ? `?year=${y}` : ""}`),
  importPreview: (file: File, unit: ImportUnit) => importFile<{ preview: ImportPreview }>(file, unit),
  importCommit: (file: File, unit: ImportUnit, choices: Record<string, string>) =>
    importFile<{ imported: { workouts: number; sets: number; new_exercises: number; skipped_days?: string[]; removed?: number; tidied?: number } }>(file, unit, choices),
  /** 9.6: say an exercise is assisted or done one side at a time (built-in ones too). */
  setLoading: (id: string, body: { assisted?: boolean; per_side?: boolean }) => api<Exercise>(`${G}/exercises/${id}/loading`, { method: "PUT", body: JSON.stringify(body) }),
  deleteSession: (id: string) => api<{ deleted: string }>(`${G}/sessions/${id}`, { method: "DELETE" }),
};

/** Estimated one-rep max (Epley), as the server works it out. */
export function e1rm(weight?: number | null, reps?: number | null): number | null {
  if (!weight || !reps || reps > 12) return null;
  return Math.round((reps === 1 ? weight : weight * (1 + reps / 30)) * 10) / 10;
}

/** 9.6: the estimated 1RM of a set as the server counts it: on an assisted exercise, from bodyweight less the help. */
export function setE1rm(ex: Exercise | undefined, weight: number | null | undefined, reps: number | null | undefined, bodyweight?: number | null): number | null {
  if (!ex?.assisted) return e1rm(weight, reps);
  return bodyweight ? e1rm(Math.max(0, bodyweight - (weight ?? 0)), reps) : null;
}

/** 9.63: SETSTRA shows energy in kcal (as the Watch and most gym apps do); the data keeps kJ. */
export function kcal(kj: number | null | undefined): string | null {
  return kj ? `${Math.round(kj / 4.184).toLocaleString()} kcal` : null;
}

/** The plates for each side, largest first. */
export function plates(target: number, bar: number, available: number[]): { perSide: number[]; left: number } {
  let rest = (target - bar) / 2;
  if (rest < 0) return { perSide: [], left: target - bar };
  const perSide: number[] = [];
  for (const p of [...available].sort((a, b) => b - a)) {
    while (rest >= p - 1e-9) { perSide.push(p); rest -= p; }
  }
  return { perSide, left: Math.round(rest * 200) / 100 };
}

const RETURN_KEY = "sirisos.gym.return";

/** Run an iPhone Shortcut by name, then come back to `back` (6.92). Only on iPhone/iPad; elsewhere nothing happens. */
export const shortcuts = {
  /** `text` goes to the Shortcut as its input (7.61: "finished" or "discarded"), so one stop Shortcut can tell them apart.
   * From the Home Screen app (8.6) there's no way back by link: an https link opens Safari, not the app, so you'd end up
   * in a second copy of SETSTRA with no workout in it, start another, and start another Watch workout. So the
   * Home Screen app asks for no callback, and iOS's "◀ SirisOS" in the corner (or the app switcher) brings you back. */
  url: (name: string, back: string | null, text?: string) => {
    const input = text ? `&input=text&text=${encodeURIComponent(text)}` : "";
    if (!back) return `shortcuts://run-shortcut?name=${encodeURIComponent(name)}${input}`;
    return `shortcuts://x-callback-url/run-shortcut?name=${encodeURIComponent(name)}${input}`
      + `&x-success=${encodeURIComponent(back)}&x-cancel=${encodeURIComponent(back)}&x-error=${encodeURIComponent(back)}`;
  },
  open: (url: string) => { window.location.href = url; },
  standalone: () => window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true,
  /** 11.9: a link that brings Shortcuts back to the Home Screen app, set on this iPhone (Settings in SETSTRA). Apple gives
   * Home Screen web apps no official link, so it's empty unless you've found one that works on yours: `{url}` is the
   * page's address and `{path}` its path. Kept on this phone only: it's about this phone's web app. */
  returnLink(): string {
    try { return localStorage.getItem(RETURN_KEY) ?? ""; } catch { return ""; }
  },
  setReturnLink(link: string) {
    try { if (link.trim()) localStorage.setItem(RETURN_KEY, link.trim()); else localStorage.removeItem(RETURN_KEY); } catch { /* private mode */ }
  },
  back(backPath: string): string | null {
    const url = `${window.location.origin}${backPath}`;
    if (!this.standalone()) return url;
    const link = this.returnLink();
    return link ? link.replaceAll("{url}", url).replaceAll("{path}", backPath) : null;
  },
  run(name: string | undefined, backPath: string, text?: string): boolean {
    if (!name?.trim() || !/iPhone|iPad|iPod/.test(navigator.userAgent)) return false;
    this.open(this.url(name.trim(), this.back(backPath), text));
    return true;
  },
  /** Try the way back without running anything: a Shortcut that doesn't exist fails at once, and Shortcuts follows the
   * error link straight back. */
  tryReturn(backPath: string): boolean {
    const back = this.back(backPath);
    if (!back) return false;
    this.open(this.url("SirisOS return test (not a real Shortcut)", back));
    return true;
  },
};

/** A set changed: only that set (11.18; 7.8 to 11.17 carried a new weight down to the unticked sets below). */
export function changeSet(sets: SetLog[], si: number, patch: Partial<SetLog>): SetLog[] {
  // The sets below keep last session's numbers faintly, to choose from, rather than taking this one's.
  return sets.map((x, j) => (j === si ? { ...x, ...patch } : x));
}

/** The workout in progress lives on this phone until it's finished (gyms are often out of signal). */
/** 12.26: whoever keeps the workout in step with SirisOS (api/gymSync) hears each change made on this device. */
const activeListeners = new Set<() => void>();
export function onActiveChange(fn: () => void): () => void { activeListeners.add(fn); return () => { activeListeners.delete(fn); }; }
const activeChanged = () => activeListeners.forEach((fn) => fn());
const ACTIVE = "sirisos.gym.active";
export function loadActive(): Session | null {
  try { const raw = window.localStorage.getItem(ACTIVE); return raw ? (JSON.parse(raw) as Session) : null; } catch { return null; }
}
export function saveActive(s: Session | null): void {
  try { if (s) window.localStorage.setItem(ACTIVE, JSON.stringify(s)); else window.localStorage.removeItem(ACTIVE); } catch { /* storage off */ }
  if (s) activeChanged();
}
/** What a workout was planned from (its suggestions, last time, rest), kept on the phone beside it (8.6). It was in
 * sessionStorage, which iOS empties when it closes a Home Screen app in the background, so a reopened workout lost them. */
const planKey = (id: string) => `sirisos.gym.plan.${id}`;
export function loadPlan(id: string): Plan | null {
  try { const raw = window.localStorage.getItem(planKey(id)) ?? window.sessionStorage.getItem(planKey(id)); return raw ? (JSON.parse(raw) as Plan) : null; } catch { return null; }
}
export function savePlan(id: string, p: Plan | null): void {
  try {
    // Only the current workout's: older ones go.
    for (let i = window.localStorage.length - 1; i >= 0; i--) { const k = window.localStorage.key(i); if (k?.startsWith("sirisos.gym.plan.") && k !== planKey(id)) window.localStorage.removeItem(k); }
    if (p) window.localStorage.setItem(planKey(id), JSON.stringify(p)); else window.localStorage.removeItem(planKey(id));
  } catch { /* storage off */ }
}

/** The rest timer, kept on the phone too (8.6): it lived in the screen, so it vanished whenever iOS reloaded the app
 * (back from the Shortcuts app, or after the phone had been locked a while). */
export interface Rest { until: number; total: number; next: string; session: string }
const REST = "sirisos.gym.rest";
export function loadRest(session: string): Rest | null {
  try { const r = JSON.parse(window.localStorage.getItem(REST) ?? "null") as Rest | null; return r && r.session === session ? r : null; } catch { return null; }
}
export function saveRest(r: Rest | null): void {
  try { if (r) window.localStorage.setItem(REST, JSON.stringify(r)); else window.localStorage.removeItem(REST); } catch { /* storage off */ }
  activeChanged();
}

/** Move an exercise up or down (8.6). A superset stays together: one moved out of its group's run leaves the group,
 * and a group left with one exercise isn't a superset any more. */
export function moveEntry<T extends { group?: string | null }>(items: T[], from: number, to: number): T[] {
  if (to < 0 || to >= items.length || from === to) return items;
  const out = [...items];
  const [it] = out.splice(from, 1);
  out.splice(to, 0, it);
  const together = (i: number) => { const g = out[i].group; return !g || out[i - 1]?.group === g || out[i + 1]?.group === g; };
  const fixed = out.map((x, i) => (together(i) ? x : { ...x, group: null }));
  const count = new Map<string, number>();
  fixed.forEach((x) => { if (x.group) count.set(x.group, (count.get(x.group) ?? 0) + 1); });
  return fixed.map((x) => (x.group && count.get(x.group)! < 2 ? { ...x, group: null } : x));
}

/** A short chime for the end of a rest while SETSTRA is open (8.6): a push isn't shown on an iPhone while you're in the
 * app. Started from a tap first (`prime`), as iOS only lets a page make sound after one. */
let audio: AudioContext | null = null;
export const chime = {
  prime(): void {
    try {
      const nav = navigator as Navigator & { audioSession?: { type: string } };
      if (nav.audioSession) nav.audioSession.type = "transient";
      const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!audio && Ctx) audio = new Ctx();
      void audio?.resume();
    } catch { /* no sound here */ }
  },
  play(): void {
    try { navigator.vibrate?.([200, 100, 200]); } catch { /* not on this device */ }
    if (!audio) return;
    try {
      const t = audio.currentTime;
      [0, 0.25, 0.5].forEach((d, i) => {
        const o = audio!.createOscillator(), g = audio!.createGain();
        o.frequency.value = i === 2 ? 1320 : 880;
        g.gain.setValueAtTime(0.0001, t + d);
        g.gain.exponentialRampToValueAtTime(0.4, t + d + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.2);
        o.connect(g).connect(audio!.destination);
        o.start(t + d); o.stop(t + d + 0.22);
      });
    } catch { /* no sound here */ }
  },
};

export function newId(): string {
  return Math.random().toString(16).slice(2, 14).padEnd(12, "0");
}

const WORDS: Record<string, number> = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19, twenty: 20, thirty: 30, forty: 40, fifty: 50,
  sixty: 60, seventy: 70, eighty: 80, ninety: 90, hundred: 100 };

/** A spoken set (6.9): "100 by 5", "100 kilos for 5", "5 reps at 82.5", "bodyweight 10", "60 x 8 RPE 8", optionally after the exercise's name. */
export function parseSpoken(text: string): { weight?: number | null; reps?: number; rpe?: number; name?: string } | null {
  let t = ` ${text.toLowerCase().replace(/[,!?]/g, " ")} `;
  t = t.replace(/\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b/g, (w) => String(WORDS[w]));
  t = t.replace(/\b(\d) 100\b/g, (_, d) => String(Number(d) * 100)).replace(/\b(\d00) (?:and )?(\d{1,2})\b/g, (_, h, n) => String(Number(h) + Number(n)))
    .replace(/\b([2-9]0) ([1-9])\b/g, (_, a, b) => String(Number(a) + Number(b)))
    .replace(/(\d)\s*point\s*(\d)/g, "$1.$2").replace(/(\d) and a half/g, "$1.5");
  const rpeM = t.match(/\brpe\s*(\d+(?:\.\d)?)/);
  const rpe = rpeM ? Number(rpeM[1]) : undefined;
  if (rpeM) t = t.replace(rpeM[0], " ");
  const unit = "(?:\\s*(?:kg|kilos?|kilograms?))?";
  let m = t.match(new RegExp(`(\\d+(?:\\.\\d+)?)${unit}\\s*(?:by|x|times|for|×)\\s*(\\d+)(?:\\s*reps?)?`));
  let out: { weight?: number | null; reps?: number } | null = m ? { weight: Number(m[1]), reps: Number(m[2]) } : null;
  if (!out && (m = t.match(new RegExp(`(\\d+)\\s*reps?\\s*(?:at|with|of)\\s*(\\d+(?:\\.\\d+)?)${unit}`)))) out = { weight: Number(m[2]), reps: Number(m[1]) };
  if (!out && (m = t.match(/(?:body ?weight|no weight)\s*(?:for\s*)?(\d+)/))) out = { weight: null, reps: Number(m[1]) };
  if (!out && (m = t.match(/(\d+)\s*reps?\b/))) out = { reps: Number(m[1]) };
  if (!out || !out.reps || out.reps > 100) return null;
  const name = t.slice(0, m!.index).replace(/\b(log|logged|did|set|just)\b/g, " ").trim();
  return { ...out, ...(rpe && rpe >= 5 && rpe <= 10 ? { rpe } : {}), ...(name.length > 2 ? { name } : {}) };
}
