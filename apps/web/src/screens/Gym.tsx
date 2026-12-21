import { useEffect } from "react";
import { usePageContext } from "../api/pageContext";
import { useSearchParams } from "react-router-dom";
import { gym, inSetstra } from "../api/gym";
import { PageHead } from "../components/PageHead";
import { ExercisesView } from "./GymExercises";
import { HistoryView } from "./GymHistory";
import { ProgressView } from "./GymProgress";
import { RoutinesView } from "./GymRoutines";
import { SettingsView } from "./GymSettings";
import { gymSummary, useGym } from "./GymShared";
import { TodayView } from "./GymToday";



// Moved out in 8.9; still importable from here.
export { fmtDay, gymSummary, kg, startWorkout, useGym } from "./GymShared";
export { ExercisePicker, ExerciseSheet } from "./GymExercises";

/** The gym (6.5 as SirisGym; SETSTRA from 12.37): start today's workout, routines, history and the exercises with your records.
 * 12.37: once Brad's own SETSTRA has synced, it logs the workouts (iPhone and Watch) and this is its overview: Overview,
 * History, Progress and Exercises. Routines and Settings live in the app, so they're hidden here (kept, not deleted). */
const VIEWS = [{ id: "today", label: "Today" }, { id: "routines", label: "Routines" }, { id: "history", label: "History" }, { id: "progress", label: "Progress" }, { id: "exercises", label: "Exercises" },
  { id: "settings", label: "Settings" }] as const;

type View = (typeof VIEWS)[number]["id"];

export function GymScreen() {
  const res = useGym();
  const [params, setParams] = useSearchParams();
  const setstra = inSetstra(res.data);
  const views = VIEWS.filter((v) => !setstra || (v.id !== "routines" && v.id !== "settings")).map((v) => (setstra && v.id === "today" ? { ...v, label: "Overview" } : v));
  const view = (views.find((v) => v.id === params.get("view"))?.id ?? "today") as View;
  useEffect(() => { document.title = "SETSTRA · SirisOS"; }, []);
  // Recent workouts get the Watch's verdict (7.1), so what to lift and the rest timer can use it.
  useEffect(() => { gym.refreshEffort().catch(() => {}); }, []);
  const g = res.data;
  usePageContext("SETSTRA", g ? gymSummary(g) : null);
  return (
    <>
      <PageHead eyebrow={g ? `${g.total_sessions} workouts · ${g.streak_weeks}-week streak` : "Gym"} title="SETSTRA" />
      <div className="row career-views" role="tablist" aria-label="Gym views">
        {views.map((v) => (
          <button key={v.id} type="button" role="tab" data-tab={v.label} aria-selected={view === v.id} className={`chip chip--button ${view === v.id ? "chip--active" : ""}`}
            onClick={() => setParams(v.id === "today" ? {} : { view: v.id }, { replace: true })}>{v.label}</button>
        ))}
      </div>
      {!g && res.error && <div className="error-banner" role="alert">{res.error}</div>}
      {!g && !res.error && <div className="skeleton" style={{ height: 220, marginTop: 16 }} aria-busy="true" />}
      {g && (
        <div className="stack" style={{ marginTop: 16 }}>
          {view === "today" && <TodayView g={g} onChange={() => res.reload?.(true)} />}
          {view === "routines" && <RoutinesView g={g} onChange={() => res.reload?.(true)} />}
          {view === "history" && <HistoryView g={g} onChange={() => res.reload?.(true)} />}
          {view === "progress" && <ProgressView />}
          {view === "exercises" && <ExercisesView g={g} onChange={() => res.reload?.(true)} />}
          {view === "settings" && <SettingsView g={g} onChange={() => res.reload?.(true)} />}
        </div>
      )}
    </>
  );
}
