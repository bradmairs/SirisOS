import { Component, type ReactNode } from "react";
import { isStaleCode, reloadForNewRelease } from "../api/staleCode";

interface State { error: unknown }

/**
 * 12.34.1: around the screens. A screen whose code is from an older SirisOS reloads the page (once), rather than
 * leaving it blank; anything else that breaks a screen says so, with a way back, rather than blanking the whole app.
 */
export class StaleCodeBoundary extends Component<{ children: ReactNode; resetKey?: string }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: unknown): State {
    return { error };
  }

  componentDidCatch(error: unknown) {
    if (isStaleCode(error)) reloadForNewRelease();
  }

  componentDidUpdate(prev: { resetKey?: string }) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });  // moved to another screen
  }

  render() {
    if (!this.state.error) return this.props.children;
    const stale = isStaleCode(this.state.error);
    return (
      <div className="stack" role="alert" style={{ padding: 24 }}>
        <p>{stale ? "SirisOS has been updated. Loading the new version…" : "This screen didn't load."}</p>
        <button type="button" className="chip chip--button" onClick={() => window.location.reload()}>Reload</button>
      </div>
    );
  }
}
