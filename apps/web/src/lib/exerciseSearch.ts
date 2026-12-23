import type { Exercise } from "../api/gym";

/** Finding an exercise by any of its words, in any order: the same rules as My SETSTRA (SETSTRA 0.89.1, NEXT_VERSION). */

type Searchable = Pick<Exercise, "id" | "name" | "primary" | "equipment">;

/** Other names people search for the built-in exercises by. Search only: the exercise keeps its
 * own name. SETSTRA's whole list, as its exercises can sync here with the same ids. */
export const ALIASES: Record<string, string[]> = {
  "barbell-row": ["Bent-over Barbell Row", "Bent-over Row", "Barbell Bent-over Row"],
  "back-extension": ["Hyperextension", "Back Hyperextension", "45° Back Extension", "Roman Chair Back Extension", "Lower Back Extension"],
  "db-row": ["Single-arm Dumbbell Row", "Dumbbell Row"],
  "db-bent-over-row": ["Two-arm Dumbbell Row", "Bent-over Row with Dumbbells"],
  "reverse-grip-row": ["Yates Row", "Underhand Barbell Row"],
  "seated-cable-row": ["Cable Row", "Low Row"],
  "t-bar-row": ["Landmine T-bar Row"],
  "lat-pulldown": ["Wide-grip Lat Pulldown", "Pulldown", "Cable Pulldown"],
  "pull-up": ["Wide-grip Pull-up", "Overhand Pull-up"],
  "chin-up": ["Underhand Pull-up"],
  "straight-arm-pulldown": ["Straight-arm Lat Pulldown"],
  "shrug": ["Shrug", "Trap Shrug"],
  "trap-bar-deadlift": ["Hex Bar Deadlift"],
  "deadlift": ["Conventional Deadlift", "Barbell Deadlift"],
  "romanian-deadlift": ["RDL", "Barbell RDL"],
  "db-romanian-deadlift": ["Dumbbell RDL"],
  "stiff-leg-deadlift": ["SLDL", "Stiff-legged Deadlift"],
  "single-leg-rdl": ["Single-leg RDL"],
  "smith-rdl": ["Smith Machine RDL", "Smith Machine Stiff-leg Deadlift"],
  "bench-press": ["Barbell Bench Press", "Flat Bench Press", "Flat Bench"],
  "db-bench-press": ["Flat Dumbbell Press", "Dumbbell Chest Press"],
  "incline-db-press": ["Incline Dumbbell Bench Press"],
  "decline-db-press": ["Decline Dumbbell Press"],
  "chest-press-machine": ["Chest Press", "Seated Chest Press"],
  "pec-deck": ["Pec Deck", "Machine Flys", "Chest Fly Machine", "Butterfly"],
  "db-fly": ["Chest Fly", "Dumbbell Flye"],
  "cable-crossover": ["Cable Fly", "Cable Chest Fly"],
  "close-grip-bench": ["CGBP"],
  "push-up": ["Press-up"],
  "dip": ["Chest Dip", "Parallel Bar Dip", "Triceps Dip"],
  "overhead-press": ["Military Press", "OHP", "Barbell Shoulder Press", "Standing Press"],
  "db-shoulder-press": ["Seated Dumbbell Press", "Dumbbell Overhead Press"],
  "standing-db-press": ["Standing Dumbbell Press"],
  "lateral-raise": ["Side Raise", "Side Lateral Raise", "Dumbbell Lateral Raise"],
  "front-raise": ["Dumbbell Front Raise"],
  "rear-delt-fly": ["Reverse Fly", "Rear Delt Raise", "Bent-over Rear Delt Raise", "Bent-over Reverse Fly"],
  "reverse-pec-deck": ["Reverse Pec Deck", "Rear Delt Machine", "Reverse Fly Machine"],
  "face-pull": ["Rope Face Pull"],
  "barbell-curl": ["Standing Barbell Curl", "Straight Bar Curl"],
  "db-curl": ["Bicep Curl", "Biceps Curl"],
  "cable-hammer-curl": ["Rope Hammer Curl"],
  "preacher-curl": ["EZ-bar Preacher Curl"],
  "tricep-pushdown": ["Tricep Pushdown", "Cable Pushdown"],
  "rope-pushdown": ["Rope Tricep Pushdown"],
  "overhead-tricep-extension": ["Tricep Extension", "Dumbbell Overhead Extension"],
  "skull-crusher": ["Skull Crusher", "EZ-bar Skull Crusher", "French Press"],
  "wrist-extension": ["Reverse Wrist Curl"],
  "back-squat": ["Barbell Squat", "Squat"],
  "goblet-squat": ["Kettlebell Goblet Squat"],
  "hack-squat": ["Machine Squat"],
  "bulgarian-split-squat": ["BSS", "Rear-foot Elevated Split Squat", "RFESS"],
  "walking-lunge": ["Walking Lunges"],
  "dumbbell-lunge": ["Lunge", "Forward Lunge"],
  "lateral-lunge": ["Side Lunge"],
  "sumo-squat": ["Plie Squat"],
  "step-up": ["Box Step-up", "Dumbbell Step-up"],
  "leg-extension": ["Quad Extension"],
  "lying-leg-curl": ["Hamstring Curl", "Leg Curl", "Prone Leg Curl"],
  "seated-leg-curl": ["Seated Hamstring Curl"],
  "nordic-curl": ["Nordic Curl"],
  "hip-thrust": ["Barbell Hip Thrust", "Glute Thrust"],
  "glute-bridge": ["Hip Bridge"],
  "hip-abduction": ["Abductor Machine", "Outer Thigh Machine"],
  "hip-adduction": ["Adductor Machine", "Inner Thigh Machine"],
  "standing-calf-raise": ["Calf Raise", "Machine Calf Raise"],
  "plank": ["Front Plank", "Forearm Plank"],
  "ab-wheel": ["Ab Rollout"],
  "cable-woodchopper": ["Woodchop", "Wood Chopper"],
  "side-bend": ["Oblique Side Bend"],
  "kb-swing": ["KB Swing", "Russian Swing"],
  "farmers-carry": ["Farmer's Carry", "Farmers Walk", "Farmers Carry"],
  "elliptical": ["Elliptical", "Elliptical Trainer"],
  "jump-rope": ["Jump Rope", "Skipping"],
  "jumping-jack": ["Jumping Jack"],
  "rowing-machine": ["Rower", "Erg", "Concept2"],
  "exercise-bike": ["Stationary Bike", "Spin Bike"],
  "stair-climber": ["StairMaster", "Step Mill"],
  "air-bike": ["Assault Bike", "Echo Bike"],
  "ski-erg": ["SkiErg"],
  "treadmill": ["Treadmill Walk", "Incline Walk"],
  "run": ["Running", "Jog"],
};

/** A search's words: letters and numbers, lowercased. */
export const words = (q: string): string[] => q.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];

const squash = (s: string) => words(s).join("");

/** A word as typed, and without its plural s. */
const forms = (w: string) => (w.length > 3 && w.endsWith("s") && !w.endsWith("ss") ? [w, w.slice(0, -1)] : [w]);

/** Whether every word is somewhere in one name: "bentover" finds "Bent-over", "pullups" finds "Pull-up". */
const inName = (ws: string[], name: string) => {
  const text = name.toLowerCase(), squashed = squash(name);
  return ws.every((w) => forms(w).some((f) => text.includes(f) || squashed.includes(f)));
};

/** Whether a word starts one of these: "row" starts "Rows" but not "Narrow". */
const begins = (w: string, starts: string[]) => forms(w).some((f) => starts.some((s) => s.startsWith(f)));

/** Whether a search is the whole of a name, however it's written: "Bent-Over Rows" is "Bent-over Row". */
const same = (q: string, name: string) => {
  const a = squash(q), b = squash(name);
  return a === b || (a.endsWith("s") && a.slice(0, -1) === b);
};

/** How well an exercise answers a search, 0 best: a whole name; the starts of words in its name; anywhere in its name;
 * another name; then words shared between its names, main muscle and equipment. Null when a word is missing. */
function rank(e: Searchable, q: string, ws: string[]): number | null {
  const others = ALIASES[e.id] ?? [], names = [e.name, ...others];
  if (names.some((n) => same(q, n))) return 0;
  if (inName(ws, e.name)) return ws.every((w) => begins(w, words(e.name))) ? 1 : 2;
  if (others.some((n) => inName(ws, n))) return 3;
  const kit = words(`${e.primary} ${e.equipment === "other" ? "" : e.equipment}`);
  return ws.every((w) => begins(w, kit) || names.some((n) => inName([w], n))) ? 4 : null;
}

/** Exercises with every word of the search, in any order, best first; all of them for an empty search. When none has
 * every word, the ones with the most of them. */
export function searchExercises<E extends Searchable>(q: string, exercises: E[]): E[] {
  const ws = words(q);
  if (!ws.length) return exercises;
  const ranked = exercises.flatMap((e) => { const r = rank(e, q, ws); return r === null ? [] : [{ e, r }]; });
  if (ranked.length) return ranked.sort((a, b) => a.r - b.r).map((x) => x.e);
  const near = exercises.map((e) => {
    const starts = [e.name, ...(ALIASES[e.id] ?? [])].flatMap(words);
    return { e, hits: ws.filter((w) => w.length > 1 && begins(w, starts)).length };
  });
  const most = Math.max(0, ...near.map((x) => x.hits));
  return most ? near.filter((x) => x.hits === most).map((x) => x.e) : [];
}
