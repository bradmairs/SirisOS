import { useResource } from "../api/resource";
import { ago, jobsApi } from "../api/jobs";

/** 12.7: how old a card's data is ("as of 2 days ago"), amber once the feed is late. Nothing when the feed isn't set up. */
export function AsOf({ feed, prefix = "as of" }: { feed: string; prefix?: string }) {
  const res = useResource("jobs:feeds", () => jobsApi.feeds(), { staleMs: 5 * 60_000, persist: true });
  const f = Array.isArray(res.data) ? res.data.find((x) => x.id === feed) : undefined;
  if (!f || !f.at) return null;
  return (
    <span className={`as-of ${f.stale ? "as-of--late" : ""}`} title={`${f.what}: ${new Date(f.at).toLocaleString()}`}>
      {f.stale ? "⚠ " : ""}{prefix} {ago(f.at)}
    </span>
  );
}
