import { SirisStar } from "./SirisStar";
import {
  AppWindow,
  Archive,
  Brain,
  Calculator,
  ClipboardCheck,
  Clock,
  Drone,
  Dumbbell,
  Film,
  FolderKanban,
  GraduationCap,
  Server,
  Users,
  type LucideIcon,
} from "lucide-react";

const ICONS: Record<string, LucideIcon> = {
  sparkles: SirisStar,
  brain: Brain,
  kanban: FolderKanban,
  "clipboard-check": ClipboardCheck,
  archive: Archive,
  clock: Clock,
  drone: Drone,
  users: Users,
  dumbbell: Dumbbell,
  film: Film,
  server: Server,
  calculator: Calculator,
  "graduation-cap": GraduationCap,
};

/** Each app's glyph colour on its glass icon. */
const HUES: Record<string, string> = {
  sirisai: "#5fd3ff",
  "second-brain": "#a78bfa",
  archive: "#2dd4bf",
  sirisdrone: "#38bdf8",
  sirislearn: "#fbbf24",
};

export function iconFor(name: string): LucideIcon {
  return ICONS[name] ?? AppWindow;
}

export function hueFor(appId: string): string {
  return HUES[appId] ?? "var(--accent)";
}
