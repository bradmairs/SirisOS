import { Component, type ReactNode } from "react";
import { dropSavedData } from "../api/resource";
import { noteError } from "../api/speedReport";
import { isStaleCode, reloadForNewRelease } from "../api/staleCode";

interface State { error: unknown }

/**
 * 12.34.1: around the screens. A screen whose code is from an older SirisOS reloads the page (once), rather than
 * leaving it blank; anything else that breaks a screen says so, with a way back, rather than blanking the whole app.
 */
export class StaleCodeBoundary extends Component<{ children: ReactNode; resetKey?: string }, State> {
  state: State = { error: null };
  /** 12.34.2: tried once with fresh data on this screen. */
  private retried = false;

  static getDerivedStateFromError(error: unknown): State {
    return { error };
  }

  componentDidCatch(error: unknown) {
    if (isStaleCode(error)) {
      reloadForNewRelease();
      return;
    }
    noteError(error);
    // 12.34.2: data saved on the device by an older SirisOS: drop it and try once more with fresh data.
    if (!this.retried) {
      this.retried = true;
      if (dropSavedData() > 0) this.setState({ error: null });
    }
  }

  componentDidUpdate(prev: { resetKey?: string }) {
    if (prev.resetKey !== this.props.resetKey) {  // moved to another screen
      this.retried = false;
      if (this.state.error) this.setState({ error: null });
    }
  }

  render() {
    if (!this.state.error) return this.props.children;
    const stale = isStaleCode(this.state.error);
    return (
      <div className="stack" role="alert" style={{ padding: 24 }}>
        <p>{stale ? "SirisOS has been updated. Loading the new version…" : "This screen didn't load."}</p>
        {!stale && <p className="muted" style={{ fontSize: 12, margin: 0 }}>{String((this.state.error as Error)?.message ?? this.state.error)}</p>}
        <button type="button" className="chip chip--button" onClick={() => window.location.reload()}>Reload</button>
      </div>
    );
  }
}
