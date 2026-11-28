import type { WeekendWindow } from "../api/routines";

/** 12.8: "1h 35m away", "10 min away", "from home". */
export const driveText = (min: number) => (min === 0 ? "from home" : min >= 60 ? `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}m away` : `${min} min away`);

export function walkLine(x: NonNullable<WeekendWindow["walk"]>): string {
  const there = x.weather_there;
  return [x.source === "wishlist" ? `★ ${x.name}` : `${x.name}${x.times ? ` (walked ${x.times}×)` : ""}`,
    x.km ? `${x.km} km` : null, `about ${x.walk_hours} h`, driveText(x.drive_min),
    there && there.high_c != null ? `there: ${there.icon} ${there.low_c}–${there.high_c}°${there.rain_chance != null ? `, ${there.rain_chance}% rain` : ""}${there.ok ? "" : " ⚠"}` : null]
    .filter(Boolean).join(" · ");
}

