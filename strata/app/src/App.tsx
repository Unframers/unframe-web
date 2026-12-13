import { useEffect, useRef, useState } from "react";
import { Api, discoverEngine } from "./api/client";
import { AppProvider, href, isTyping, navigate, useApp, useRoute, type Route } from "./state";
import { Dashboard } from "./views/Dashboard";
import { Library } from "./views/Library";
import { TrackAnalysis } from "./views/TrackAnalysis";
import { Comparison } from "./views/Comparison";
import { Composer } from "./views/Composer";
import { SavedSets } from "./views/SavedSets";
import { Settings } from "./views/Settings";

const NAV: { route: Route; label: string; key: string }[] = [
  { route: { name: "dashboard" }, label: "Dashboard", key: "d" },
  { route: { name: "library" }, label: "Music Library", key: "l" },
  { route: { name: "track", id: null }, label: "Track Analysis", key: "a" },
  { route: { name: "compare", a: null, b: null }, label: "Track Comparison", key: "c" },
  { route: { name: "composer" }, label: "Set Composer", key: "s" },
  { route: { name: "sets", id: null }, label: "Saved Sets", key: "v" },
  { route: { name: "settings" }, label: "Settings", key: "," },
];

export function App() {
  const [api, setApi] = useState<Api | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    (async () => {
      for (let i = 0; i < 40 && alive; i++) {
        try {
          const info = await discoverEngine();
          const a = new Api(info);
          await a.health();
          if (alive) setApi(a);
          return;
        } catch (e) {
          setErr((e as Error).message);
          await new Promise((r) => setTimeout(r, 500));
        }
      }
    })();
    return () => { alive = false; };
  }, []);

  if (!api) {
    return (
      <div className="empty" style={{ height: "100%", justifyContent: "center" }} role="status">
        <div className="brand-mark">STRATA</div>
        <span className="mono">Starting analysis engine…</span>
        {err && <span className="hint" style={{ maxWidth: 480 }}>{err}</span>}
      </div>
    );
  }
  return <AppProvider api={api}><Shell /></AppProvider>;
}

function Shell() {
  const route = useRoute();
  const pendingG = useRef(0);

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (isTyping(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "g") { pendingG.current = Date.now(); return; }
      if (Date.now() - pendingG.current < 1200) {
        const hit = NAV.find((n) => n.key === e.key);
        if (hit) { e.preventDefault(); navigate(hit.route); }
        pendingG.current = 0;
      }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  useEffect(() => {
    const t = NAV.find((n) => n.route.name === route.name)?.label;
    document.title = t ? `${t} — STRATA` : "STRATA";
    (document.querySelector(".main") as HTMLElement | null)?.focus();
  }, [route.name]);

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">STRATA</span></div>
        <nav className="nav" aria-label="Sections">
          {NAV.map((n) => (
            <a key={n.label} href={href(n.route)} aria-current={route.name === n.route.name ? "page" : undefined}>
              {n.label}<kbd aria-label={`shortcut g then ${n.key}`}>g {n.key}</kbd>
            </a>
          ))}
          <div className="nav-sep" />
          <span className="future" style={{ padding: "7px 10px", color: "var(--ash)", opacity: 0.45 }} title="Planned">Sound Atlas <span className="tag unknown">soon</span></span>
        </nav>
        <div className="sidebar-foot muted">Local-first · nothing leaves this machine</div>
      </aside>
      <main className="main" tabIndex={-1}>
        {route.name === "dashboard" && <Dashboard />}
        {route.name === "library" && <Library />}
        {route.name === "track" && <TrackAnalysis id={route.id} />}
        {route.name === "compare" && <Comparison a={route.a} b={route.b} />}
        {route.name === "composer" && <Composer />}
        {route.name === "sets" && <SavedSets id={route.id} />}
        {route.name === "settings" && <Settings />}
      </main>
      <StatusBar />
    </div>
  );
}

function StatusBar() {
  const { job, api, toast } = useApp();
  const j = job.job;
  const act = (a: "pause" | "resume" | "cancel") => api.jobAction(a).catch((e) => toast(e.message, "error"));
  const active = job.busy && j;
  const frac = j && j.total ? j.done / j.total : 0;
  const eta = (() => {
    if (!active || !j || j.phase !== "analyze" || j.done < 3 || j.status !== "running") return "";
    const elapsed = Date.now() / 1000 - j.started;
    const left = (elapsed / j.done) * (j.total - j.done);
    return left > 90 ? ` · ~${Math.round(left / 60)} min left` : ` · ~${Math.round(left)} s left`;
  })();
  return (
    <footer className="statusbar" aria-live="polite">
      {active ? (
        <>
          <span className="num" style={{ textTransform: "capitalize" }}>{j.status === "paused" ? "Paused" : j.phase === "scan" ? "Scanning" : "Analysing"}</span>
          <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={j.total} aria-valuenow={j.done} aria-label="Job progress"><i style={{ width: `${frac * 100}%` }} /></div>
          <span className="num muted">{j.done}/{j.total}{j.failed ? ` · ${j.failed} failed` : ""}{eta}</span>
          <span className="current mono">{job.current}</span>
          {j.status === "paused"
            ? <button className="btn sm" onClick={() => act("resume")}>Resume</button>
            : <button className="btn sm" onClick={() => act("pause")}>Pause</button>}
          <button className="btn sm danger" onClick={() => act("cancel")}>Cancel</button>
        </>
      ) : (
        <span className="current">
          {j ? `Last job: ${j.phase} ${j.status} · ${j.done}/${j.total}${j.failed ? ` · ${j.failed} failed` : ""}` : "Idle"}
        </span>
      )}
    </footer>
  );
}
