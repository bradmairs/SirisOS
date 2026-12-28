/** NEXT_VERSION: every habit starts the day unticked, until you tick it. What's on screen, or saved on this device, can be
 * from yesterday (SirisOS left open overnight, or opened before it's caught up), and yesterday's ticks aren't today's. */
import { useEffect, useState } from "react";
import { mind, type HabitList } from "./mind";
import { localDay } from "./day";
import { useResource } from "./resource";

/** The list as it is now: from an earlier day, nothing's ticked yet. `on`: the day of a tick made offline. */
export function forToday(list: HabitList, updatedAt: number, now = new Date()): HabitList {
  if ((list.on ?? localDay(new Date(updatedAt))) === localDay(now)) return list;
  const weekday = (now.getDay() + 6) % 7;
  return { ...list, habits: list.habits.map((h) => ({ ...h, today: false, due_today: !h.days?.length || h.days.includes(weekday) })) };
}

export function useHabits(staleMs: number) {
  const res = useResource<HabitList>("mind:habits", () => mind.habits(), { staleMs, persist: true });
  const [day, setDay] = useState(() => localDay());
  const { reload } = res;
  useEffect(() => {
    const look = () => {
      if (document.visibilityState !== "visible" || localDay() === day) return;
      setDay(localDay());
      reload().catch(() => undefined);
    };
    const timer = window.setInterval(look, 30_000);
    document.addEventListener("visibilitychange", look);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", look); };
  }, [day, reload]);
  return { ...res, data: res.data && forToday(res.data, res.updatedAt) };
}
