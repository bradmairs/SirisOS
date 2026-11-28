import { useResource } from "../../api/resource";
import { standards } from "../../api/engineering";

/** 12.11.1: the PDFs' link token, fetched once (and again before it runs out). */
export function useFileLink(): string | null {
  const res = useResource("standards:file-link", () => standards.fileLink(), { staleMs: 60 * 60_000 });
  const t = res.data;
  return t && typeof t.token === "string" && Date.parse(t.expires) > Date.now() + 5 * 60_000 ? t.token : null;
}
