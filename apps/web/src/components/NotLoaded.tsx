/** 12.67.5: says what couldn't be loaded, and tries again. Nothing shows while there's data (even an older copy) or
 * it's still loading, so an empty list always means there's nothing in it. */
export function NotLoaded({ res, what }: {
  res: { data?: unknown; error?: string | null; reload?: (fresh?: boolean) => Promise<unknown> };
  what: string;
}) {
  if (res.data != null || !res.error) return null;
  return (
    <div className="not-loaded" role="alert">
      <span>Couldn't load {what}: {res.error.replace(/^SirisAI: /, "")}</span>
      {res.reload && <button type="button" className="chip chip--button" onClick={() => void res.reload!(true).catch(() => undefined)}>Try again</button>}
    </div>
  );
}
