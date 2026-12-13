import { useEffect, useState } from "react";
import type { TrackSummary } from "../api/types";
import { useApp } from "../state";
import { MiniTrack } from "./TrackTable";

/** Search-as-you-type track chooser (keyboard: type, ↓ into results, Enter picks). */
export function TrackPicker({ onPick, label = "Find a track", autoFocus }: { onPick: (t: TrackSummary) => void; label?: string; autoFocus?: boolean }) {
  const { api } = useApp();
  const [q, setQ] = useState("");
  const [items, setItems] = useState<TrackSummary[]>([]);
  useEffect(() => {
    const h = setTimeout(() => {
      api.tracks({ q, limit: 30, status: "done" }).then((r) => setItems(r.items)).catch(() => setItems([]));
    }, 150);
    return () => clearTimeout(h);
  }, [q, api]);
  return (
    <div>
      <label className="field">
        <span>{label}</span>
        <input className="input" autoFocus={autoFocus} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title or artist"
               onKeyDown={(e) => { if (e.key === "Enter" && items[0]) onPick(items[0]); if (e.key === "ArrowDown") (document.querySelector(".picker-results button") as HTMLElement | null)?.focus(); }} />
      </label>
      <div className="list picker-results" style={{ maxHeight: 360, overflow: "auto", marginTop: 8 }}>
        {items.map((t) => (
          <button key={t.id} className="li" style={{ all: "unset", display: "block", padding: "8px 10px", borderBottom: "1px solid var(--rule)", cursor: "pointer" }}
                  onClick={() => onPick(t)}
                  onKeyDown={(e) => {
                    const el = e.currentTarget;
                    if (e.key === "ArrowDown") { e.preventDefault(); (el.nextElementSibling as HTMLElement | null)?.focus(); }
                    if (e.key === "ArrowUp") { e.preventDefault(); (el.previousElementSibling as HTMLElement | null)?.focus(); }
                  }}>
            <MiniTrack t={t} />
          </button>
        ))}
      </div>
    </div>
  );
}
