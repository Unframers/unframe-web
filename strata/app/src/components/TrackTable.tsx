import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import type { TrackSummary } from "../api/types";
import { bpm, duration, keyLabel } from "../lib/format";
import { OriginTag, StatusDot } from "./common";

const ROW_H = 32;
const OVERSCAN = 12;

export interface Column {
  id: string;
  label: string;
  width: string;
  sortKey?: string;
  align?: "r";
  render: (t: TrackSummary) => ReactNode;
}

export const DEFAULT_COLUMNS: Column[] = [
  { id: "status", label: "", width: "14px", render: (t) => <StatusDot status={t.analysis_status} /> },
  { id: "title", label: "Title", width: "minmax(160px, 2fr)", sortKey: "title", render: (t) => t.title ?? "—" },
  { id: "artist", label: "Artist", width: "minmax(120px, 1.3fr)", sortKey: "artist", render: (t) => t.artist ?? <span className="muted">Unknown</span> },
  {
    id: "bpm", label: "BPM", width: "74px", sortKey: "bpm", align: "r",
    render: (t) => <span className="num" title={t.bpm ? `${t.bpm.origin}` : "not analysed"}>{bpm(t.bpm)}{t.bpm?.origin === "user" && <span className="signal">*</span>}</span>,
  },
  {
    id: "key", label: "Key", width: "56px", sortKey: "key",
    render: (t) => <span className="num" title={t.key ? `${t.key.tonic} ${t.key.mode} (${t.key.origin})` : ""}>{keyLabel(t.key)}{t.key?.origin === "user" && <span className="signal">*</span>}</span>,
  },
  {
    id: "energy", label: "Energy", width: "74px", sortKey: "energy",
    render: (t) => {
      const e = t.profile.energy;
      if (!e || e.value == null) return <span className="muted">—</span>;
      return (
        <span style={{ display: "flex", alignItems: "center", gap: 6 }} title={`${e.origin}, ${(e.value * 10).toFixed(1)}/10`}>
          <span className="bar" style={{ width: 36 }}><i style={{ width: `${e.value * 100}%`, background: e.origin === "user" ? "var(--signal)" : undefined }} /></span>
          <span className="num muted" style={{ fontSize: 11 }}>{(e.value * 10).toFixed(0)}</span>
        </span>
      );
    },
  },
  { id: "duration", label: "Time", width: "56px", sortKey: "duration", align: "r", render: (t) => <span className="num muted">{duration(t.duration_s)}</span> },
  { id: "genre", label: "Genre", width: "minmax(80px, 0.8fr)", render: (t) => <span className="muted">{t.genre ?? ""}</span> },
  { id: "format", label: "Fmt", width: "46px", render: (t) => <span className="num muted" style={{ fontSize: 11, textTransform: "uppercase" }}>{t.format}</span> },
];

interface Props {
  tracks: TrackSummary[];
  columns?: Column[];
  selectedId: number | null;
  onSelect: (t: TrackSummary) => void;
  onOpen?: (t: TrackSummary) => void;
  onKey?: (e: KeyboardEvent, t: TrackSummary) => void;
  sort?: { key: string; dir: "asc" | "desc" };
  onSort?: (key: string) => void;
  empty?: ReactNode;
  label: string;
}

/** Windowed table: renders only visible rows, so 50k-track libraries stay fluid. */
export function TrackTable({ tracks, columns = DEFAULT_COLUMNS, selectedId, onSelect, onOpen, onKey, sort, onSort, empty, label }: Props) {
  const body = useRef<HTMLDivElement>(null);
  const [scroll, setScroll] = useState(0);
  const [height, setHeight] = useState(600);
  const template = columns.map((c) => c.width).join(" ");

  useEffect(() => {
    const el = body.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setHeight(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const selIndex = tracks.findIndex((t) => t.id === selectedId);

  // keep selection in view
  useEffect(() => {
    const el = body.current;
    if (!el || selIndex < 0) return;
    const top = selIndex * ROW_H;
    if (top < el.scrollTop) el.scrollTop = top;
    else if (top + ROW_H > el.scrollTop + el.clientHeight) el.scrollTop = top + ROW_H - el.clientHeight;
  }, [selIndex]);

  const first = Math.max(0, Math.floor(scroll / ROW_H) - OVERSCAN);
  const last = Math.min(tracks.length, Math.ceil((scroll + height) / ROW_H) + OVERSCAN);

  const onKeyDown = (e: KeyboardEvent) => {
    if (!tracks.length) return;
    const move = (d: number) => {
      e.preventDefault();
      const i = Math.max(0, Math.min(tracks.length - 1, (selIndex < 0 ? -1 : selIndex) + d));
      onSelect(tracks[i]);
    };
    switch (e.key) {
      case "ArrowDown": case "j": return move(1);
      case "ArrowUp": case "k": return move(-1);
      case "PageDown": return move(Math.floor(height / ROW_H));
      case "PageUp": return move(-Math.floor(height / ROW_H));
      case "Home": return move(-tracks.length);
      case "End": return move(tracks.length);
      case "Enter":
        if (selIndex >= 0 && onOpen) { e.preventDefault(); onOpen(tracks[selIndex]); }
        return;
      default:
        if (selIndex >= 0 && onKey) onKey(e, tracks[selIndex]);
    }
  };

  return (
    <div className="table" role="grid" aria-label={label} aria-rowcount={tracks.length}>
      <div className="thead" style={{ gridTemplateColumns: template }} role="row">
        {columns.map((c) => (
          <div key={c.id} role="columnheader" className={c.align === "r" ? "cell r" : "cell"}
               aria-sort={sort && c.sortKey === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>
            {c.sortKey && onSort ? <button onClick={() => onSort(c.sortKey!)} aria-sort={sort && c.sortKey === sort.key ? (sort.dir === "asc" ? "ascending" : "descending") : undefined}>{c.label}</button> : c.label}
          </div>
        ))}
      </div>
      <div className="tbody" ref={body} tabIndex={0} onScroll={(e) => setScroll(e.currentTarget.scrollTop)} onKeyDown={onKeyDown}
           aria-activedescendant={selIndex >= 0 ? `row-${tracks[selIndex].id}` : undefined}>
        {tracks.length === 0 ? empty : (
          <div style={{ height: tracks.length * ROW_H, position: "relative" }}>
            {tracks.slice(first, last).map((t, k) => {
              const i = first + k;
              return (
                <div key={t.id} id={`row-${t.id}`} role="row" aria-rowindex={i + 1} aria-selected={t.id === selectedId}
                     className={`trow ${t.missing ? "missing" : ""}`} style={{ top: i * ROW_H, gridTemplateColumns: template }}
                     onClick={() => onSelect(t)} onDoubleClick={() => onOpen?.(t)}>
                  {columns.map((c) => <div key={c.id} role="gridcell" className={c.align === "r" ? "cell r" : "cell"}>{c.render(t)}</div>)}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

export function MiniTrack({ t, right }: { t: TrackSummary; right?: ReactNode }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
      <div style={{ minWidth: 0, flex: 1 }}>
        <div className="t">{t.title}</div>
        <div className="sub">{t.artist ?? "Unknown artist"}</div>
      </div>
      <span className="num" style={{ fontSize: 12 }}>{bpm(t.bpm)}</span>
      <span className="num" style={{ fontSize: 12, width: 28 }}>{keyLabel(t.key)}</span>
      {t.bpm && <OriginTag origin={t.bpm.origin} />}
      {right}
    </div>
  );
}
