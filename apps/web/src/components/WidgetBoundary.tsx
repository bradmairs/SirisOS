import { Children, Component, isValidElement, type ReactNode } from "react";
import { dropSavedData } from "../api/resource";
import { noteError } from "../api/speedReport";
import { isStaleCode } from "../api/staleCode";

/** One card failing to draw must not take the screen down with it (9.1): Home's is left out, and the rest stays.
 * 12.67.5: `say` leaves a line in its place, for a page you opened to see that card. */
export class WidgetBoundary extends Component<{ children: ReactNode; name?: string; say?: boolean }, { error: unknown }> {
  state: { error: unknown } = { error: null };
  /** Tried once with fresh data: what's saved on the device may be shaped for an older SirisOS. */
  private retried = false;
  static getDerivedStateFromError(error: unknown) { return { error: error ?? new Error("failed") }; }
  componentDidCatch(error: unknown) {
    if (isStaleCode(error)) return;  // the screen's boundary, below, reloads for the new version
    noteError(error);
    console.warn(`A card (${this.props.name ?? "unnamed"}) failed and was left out:`, error);
    if (this.props.say && !this.retried) {
      this.retried = true;
      if (dropSavedData() > 0) this.setState({ error: null });
    }
  }
  render() {
    if (!this.state.error) return this.props.children;
    if (isStaleCode(this.state.error)) throw this.state.error;
    if (!this.props.say) return null;
    return (
      <div className="not-loaded" role="alert">
        <span>This card couldn't be shown. The rest of the page still works.</span>
        <button type="button" className="chip chip--button" onClick={() => this.setState({ error: null })}>Try again</button>
      </div>
    );
  }
}

/** 12.67.5: a page's cards, each in a boundary of its own, so one that fails doesn't blank the page. */
export function Cards({ children }: { children: ReactNode }) {
  return <>{Children.map(children, (c) => (isValidElement(c) && typeof c.type !== "string" ? <WidgetBoundary say>{c}</WidgetBoundary> : c))}</>;
}
