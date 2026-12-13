import { useApp, useAsync, navigate } from "../state";
import { Bars, CamelotWheel } from "../components/Charts";
import { ErrorBanner, Loading } from "../components/common";

export function Dashboard() {
  const { api, libraryVersion } = useApp();
  const { data: s, error } = useAsync(() => api.stats(), [libraryVersion]);
  if (error) return <div className="view"><ErrorBanner error={error} /></div>;
  if (!s) return <Loading />;

  const hours = (s.total_duration_s / 3600).toFixed(1);
  return (
    <div className="view">
      <div className="view-head">
        <div>
          <div className="eyebrow">Overview</div>
          <h1>Dashboard</h1>
        </div>
      </div>

      {s.roots === 0 ? (
        <div className="panel empty" style={{ padding: 56 }}>
          <strong>Point STRATA at your music</strong>
          <p style={{ maxWidth: 520, margin: 0 }}>
            Add one or more folders. Files are read, never modified, and nothing leaves this computer. Analysis runs in the
            background and can be paused at any time.
          </p>
          <button className="btn primary" onClick={() => navigate({ name: "settings" })}>Add a music folder</button>
        </div>
      ) : (
        <>
          <div className="grid cols-4" style={{ marginBottom: 14 }}>
            <Kpi v={s.tracks} l="Tracks" />
            <Kpi v={s.analysed} l="Analysed" sub={s.tracks ? `${Math.round((s.analysed / s.tracks) * 100)}%` : ""} />
            <Kpi v={hours} l="Hours of music" />
            <Kpi v={s.sets} l="Saved sets" />
          </div>
          {(s.pending > 0 || s.errors > 0 || s.missing > 0) && (
            <div className="banner info" style={{ marginBottom: 14 }}>
              <span>
                {s.pending > 0 && <>{s.pending} track{s.pending === 1 ? "" : "s"} waiting for analysis. </>}
                {s.errors > 0 && <>{s.errors} could not be analysed (see Library → filter “error”). </>}
                {s.missing > 0 && <>{s.missing} file{s.missing === 1 ? "" : "s"} no longer found on disk. </>}
              </span>
            </div>
          )}
          <div className="grid cols-3">
            <section className="panel">
              <h2>Tempo distribution <span className="num">BPM</span></h2>
              {s.bpm_histogram.length ? <Bars data={s.bpm_histogram} label="Tracks per 2-BPM bucket" format={(k) => String(k)} /> : <p className="hint">No analysed tracks yet.</p>}
            </section>
            <section className="panel" style={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
              <h2 style={{ alignSelf: "stretch" }}>Keys <span className="num">Camelot</span></h2>
              <CamelotWheel counts={s.key_distribution} />
            </section>
            <section className="panel">
              <h2>Energy <span className="tag estimated">est</span></h2>
              <Bars data={s.energy_histogram.map((v, i) => [i, v])} label="Tracks per energy decile" format={(k) => `${k}`} />
              <p className="hint" style={{ marginBottom: 0 }}>Heuristic estimate. Correct it per track in Track Analysis.</p>
            </section>
            <section className="panel">
              <h2>Top genres <span className="muted">from tags</span></h2>
              {s.top_genres.length === 0 && <p className="hint">No genre tags found.</p>}
              {s.top_genres.map(([g, n]) => (
                <div key={g} className="comp-row" style={{ gridTemplateColumns: "1fr 90px 36px" }}>
                  <span>{g}</span>
                  <div className="bar"><i style={{ width: `${(n / s.top_genres[0][1]) * 100}%` }} /></div>
                  <span className="num muted" style={{ textAlign: "right" }}>{n}</span>
                </div>
              ))}
            </section>
            <section className="panel">
              <h2>Recent jobs</h2>
              <div className="list">
                {s.recent_jobs.length === 0 && <p className="hint">No jobs yet.</p>}
                {s.recent_jobs.map((j) => (
                  <div key={j.id} className="li" style={{ gridTemplateColumns: "1fr auto auto" }}>
                    <span style={{ textTransform: "capitalize" }}>{j.kind} <span className="muted num" style={{ fontSize: 11 }}>#{j.id}</span></span>
                    <span className="num muted" style={{ fontSize: 12 }}>{j.done}/{j.total}{j.failed ? ` · ${j.failed} failed` : ""}</span>
                    <span className="tag measured">{j.status}</span>
                  </div>
                ))}
              </div>
            </section>
            <section className="panel">
              <h2>Your corrections</h2>
              <div className="kpi"><span className="v">{s.overrides}</span><span className="l">tracks with manual edits</span></div>
              <p className="hint">Corrections override estimates everywhere (similarity, composer, exports) and are kept when tracks are re-analysed.</p>
            </section>
          </div>
        </>
      )}
    </div>
  );
}

function Kpi({ v, l, sub }: { v: number | string; l: string; sub?: string }) {
  return (
    <div className="panel kpi">
      <span className="v">{v}{sub && <span className="muted" style={{ fontSize: 14, marginLeft: 8 }}>{sub}</span>}</span>
      <span className="l">{l}</span>
    </div>
  );
}
