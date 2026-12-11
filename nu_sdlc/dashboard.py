"""`nu-sdlc dashboard`: the repository's delivery state as one self-contained HTML page.

A snapshot, read-only: it reads stories, epics, reviews, decisions and the ledger the way `status` does
and writes only the page. Every piece of text is escaped, and a Content-Security-Policy stops the page
from loading anything, so it makes no network request. It shows records, not proof (`status` says why).
"""
from __future__ import annotations

import html
import time
from datetime import datetime, timezone
from pathlib import Path

from . import artifacts, decisions, human, loop, memory, reviews, stale, status, usage

ENGAGEMENT_STAGES = ("01-clarify", "02-brd", "03-prd", "04-frd", "05-architecture", "06-tickets")
TICKET_STAGES = ("07-design", "08-dependencies", "09-planning", "10-implementation", "11-verification", "12-release")
BOARD = ("Draft", "Ready", "In Progress", "Verified", "Done", "Blocked")
RECENT = 30                                     # ledger events shown under "Recent activity"


def _last_outcomes(events: list[dict]) -> dict[tuple[str, str], dict]:
    """The latest event per (artifact id, stage); events come oldest first."""
    out: dict[tuple[str, str], dict] = {}
    for e in events:
        out[(e.get("artifact_id", ""), e.get("stage", ""))] = e
    return out


def collect(root: Path) -> dict:
    with memory.one_read():
        stories = artifacts.load_all(root, "story")
        epics = artifacts.load_all(root, "epic")
        events = memory.read_events(root)
        last = _last_outcomes(events)
        shared: dict = {}
        by_story = status.reviews_by_story(root)
        open_dec = [d for d in decisions.load(root) if d.get("status") == "open"]
        rows = []
        for s in stories:
            found = (len(reviews.open_findings(root, s, by_story.get(s.id, []), shared))
                     if s.status not in artifacts.CLOSED else 0)
            rows.append({"id": s.id, "title": s.title, "status": s.status, "tier": s.tier or "-",
                         "epic": s.fields.get("Epic", ""), "acs": f"{sum(1 for ac in s.acs if ac.passed)}/{len(s.acs)}",
                         "findings": found,
                         "stages": {st: last[(s.id, st)]["outcome"] for st in TICKET_STAGES if (s.id, st) in last}})
        attention = [{"kind": "decision", "id": d.get("id", ""), "text": d.get("question", ""),
                      "about": d.get("story", ""), "options": d.get("options") or []} for d in open_dec]
        attention += [{"kind": "blocked", "id": r["id"], "text": r["title"], "about": r["epic"], "options": []}
                      for r in rows if r["status"] == "Blocked"]
        attention += [{"kind": "stale run", "id": r["story"], "text": f"{r['stage']} by {r['agent']} started "
                       f"{r['age_minutes']} min ago, nothing after", "about": "", "options": []}
                      for r in loop.stale_runs(root)]
        attention += [{"kind": "stale document", "id": f["epic"], "text": f"the {f['of']} document changed after "
                       f"{f['after']} was ok", "about": f["document"], "options": []} for f in stale.findings(root)]
        model = {
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"),
            "repo": root.resolve().name,
            "state": status.completion(root, paths_cache=shared),
            "trust": status.trust_lines(root) if stories else [],
            "enrolled": human.enrolled(root),
            "attention": attention,
            "epics": [{"id": e.id, "title": e.title, "state": status.completion(root, e.id, paths_cache=shared),
                       "origin": e.fields.get("Origin", ""),
                       "stages": {st: last[(e.id, st)]["outcome"] for st in ENGAGEMENT_STAGES if (e.id, st) in last}}
                      for e in epics],
            "stories": rows,
            "reviews": [{"id": r.id, "kind": r.fields.get("Kind", "code"), "about": status._subject(r),
                         "verdict": r.fields.get("Verdict", "-")} for r in artifacts.load_all(root, "review")],
            "recent": events[-RECENT:][::-1],
            "usage": usage.summary(root, done={r["id"] for r in rows if r["status"] == "Done"}),
        }
        if usage.total_exhausted(artifacts.load_config(root), model["usage"]["spend"]):
            attention.append({"kind": "budget", "id": "", "text": f"recorded spend {model['usage']['spend']['usd']} USD "
                              "reached budget.usd_total: `next` stops", "about": "", "options": []})
    return model


_CSS = """
body{font:14px/1.45 -apple-system,Segoe UI,sans-serif;margin:0;background:#f6f4f0;color:#2f2b27}
header{padding:18px 28px;background:#ebe6de;border-bottom:1px solid #d8d1c6}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:0 0 10px}
main{padding:20px 28px;display:grid;gap:22px}section{background:#fffdf9;border:1px solid #e2dbcf;border-radius:8px;padding:16px}
.muted{color:#7a7168}.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;background:#e7e1d7}
.ok{background:#dfe8d8;color:#3f5a35}.fail{background:#f1dcd6;color:#7d3a2c}.deferred,.started{background:#f2e7cf;color:#6e5523}
.info,.skipped{background:#e7e1d7;color:#5d554c}.none{background:#f3f0ea;color:#aaa197}
.pipeline{display:flex;gap:6px;flex-wrap:wrap}.stage{min-width:92px;padding:6px 8px;border-radius:6px;font-size:12px}
.board{display:grid;grid-template-columns:repeat(6,1fr);gap:10px}.col{background:#f3efe8;border-radius:6px;padding:8px;min-height:60px}
.card{background:#fffdf9;border:1px solid #e2dbcf;border-radius:6px;padding:6px 8px;margin-bottom:6px;font-size:12px}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{text-align:left;padding:5px 8px;border-bottom:1px solid #eee7dc}
th{color:#7a7168;font-weight:600}.warn{color:#7d3a2c}
"""


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _pill(outcome: str | None, label: str | None = None) -> str:
    cls = outcome if outcome in memory.OUTCOMES else "none"
    return f'<span class="pill {cls}">{_e(label or outcome or "not run")}</span>'


def _pipeline(stages: tuple[str, ...], got: dict[str, str]) -> str:
    cells = "".join(f'<div class="stage {_e(got.get(s, "none"))}">{_e(s)}<br>{_e(got.get(s, "not run"))}</div>'
                    for s in stages)
    return f'<div class="pipeline">{cells}</div>'


def render(m: dict, refresh: int | None = None) -> str:
    p = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
         "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">",
         f'<meta http-equiv="refresh" content="{int(refresh)}">' if refresh else "",
         f"<title>nu-sdlc · {_e(m['repo'])}</title><style>{_CSS}</style></head><body>",
         f"<header><h1>nu-sdlc · {_e(m['repo'])}</h1><div>state {_pill('info', m['state'])} "
         f"<span class=\"muted\">generated {_e(m['generated'])}"
         f"{f' · refreshes every {int(refresh)} s' if refresh else ''}</span></div>"]
    if not m["enrolled"]:
        p.append('<div class="warn">No human is enrolled: human-only records are not checked (INSTALL.md).</div>')
    p += [f'<div class="muted">{_e(t)}</div>' for t in m["trust"]]
    p.append('<div class="muted">These are records, not proof: an agent running as the same OS user can write them.</div>'
             "</header><main>")

    p.append(f'<section><h2>Needs a human ({len(m["attention"])})</h2>')
    if m["attention"]:
        p.append("<table><tr><th>Kind</th><th>Id</th><th>What</th><th>About</th><th>Options</th></tr>")
        p += [f"<tr><td>{_e(a['kind'])}</td><td>{_e(a['id'])}</td><td>{_e(a['text'])}</td><td>{_e(a['about'])}</td>"
              f"<td>{_e(' / '.join(a['options']))}</td></tr>" for a in m["attention"]]
        p.append("</table>")
    else:
        p.append('<p class="muted">Nothing waits for a human.</p>')
    p.append("</section>")

    p.append("<section><h2>Epics</h2>")
    for e in m["epics"]:
        lane = f" · {e['origin']} lane" if e["origin"] else ""
        p.append(f"<p><b>{_e(e['id'])}</b> {_e(e['title'])} {_pill('info', e['state'])}"
                 f'<span class="muted">{_e(lane)}</span></p>')
        if not e["origin"]:
            p.append(_pipeline(ENGAGEMENT_STAGES, e["stages"]))
    p.append("" if m["epics"] else '<p class="muted">No epic yet.</p>')
    p.append("</section>")

    p.append('<section><h2>Board</h2><div class="board">')
    for col in BOARD:
        cards = [s for s in m["stories"] if s["status"] == col]
        p.append(f'<div class="col"><b>{_e(col)}</b> <span class="muted">{len(cards)}</span>')
        for s in cards:
            found = f" · {s['findings']} open findings" if s["findings"] else ""
            p.append(f'<div class="card"><b>{_e(s["id"])}</b> {_e(s["title"])}<br>'
                     f'<span class="muted">{_e(s["tier"])} · ACs {_e(s["acs"])}{found}</span></div>')
        p.append("</div>")
    p.append("</div></section>")

    p.append("<section><h2>Stories by stage</h2><table><tr><th>Story</th><th>Status</th><th>Stages 07 to 12</th></tr>")
    p += [f"<tr><td><b>{_e(s['id'])}</b> {_e(s['title'])}</td><td>{_e(s['status'])}</td>"
          f"<td>{_pipeline(TICKET_STAGES, s['stages'])}</td></tr>" for s in m["stories"]]
    p.append("</table></section>")

    p.append("<section><h2>Reviews</h2><table><tr><th>Id</th><th>Kind</th><th>About</th><th>Verdict</th></tr>")
    p += [f"<tr><td>{_e(r['id'])}</td><td>{_e(r['kind'])}</td><td>{_e(r['about'])}</td><td>{_e(r['verdict'])}</td></tr>"
          for r in m["reviews"]]
    p.append("</table>" + ("" if m["reviews"] else '<p class="muted">No review yet.</p>') + "</section>")

    u = m["usage"]
    lim = u["limits"]
    p.append(f"<section><h2>Model usage (as reported)</h2><p>spend {_e(u['spend']['usd'])} USD"
             f" · limit {_e(lim['usd_total'] if lim['usd_total'] is not None else 'none')}"
             f" · per story {_e(lim['usd_per_story'] if lim['usd_per_story'] is not None else 'none')}"
             f" · runs with no cost on record {_e(u['spend']['unknown_cost_runs'])}"
             f" · cost per Done story {_e(u['cost_per_done_story'] if u['cost_per_done_story'] is not None else 'unknown')}</p>"
             f'<p class="muted">{_e(u["trust"])}</p>'
             "<table><tr><th>Model</th><th>Runs</th><th>Tokens in</th><th>Tokens out</th><th>USD</th><th>No cost</th></tr>")
    p += [f"<tr><td>{_e(k)}</td><td>{_e(g['runs'])}</td><td>{_e(g['tokens_in'])}</td><td>{_e(g['tokens_out'])}</td>"
          f"<td>{_e(g['usd'])}</td><td>{_e(g['unknown_cost_runs'])}</td></tr>" for k, g in u["by_model"].items()]
    p.append("</table></section>")

    p.append(f"<section><h2>Recent activity (last {RECENT})</h2><table>"
             "<tr><th>Time</th><th>Stage</th><th>Agent</th><th>Item</th><th>Outcome</th><th>Note</th></tr>")
    p += [f"<tr><td>{_e(e.get('ts', ''))}</td><td>{_e(e.get('stage', ''))}</td><td>{_e(e.get('agent', ''))}</td>"
          f"<td>{_e(e.get('artifact_id', ''))}</td><td>{_pill(e.get('outcome'))}</td><td>{_e(e.get('note', ''))}</td></tr>"
          for e in m["recent"]]
    p.append("</table></section></main></body></html>")
    return "\n".join(x for x in p if x)


def write(root: Path, out: Path, refresh: int | None = None) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(render(collect(root), refresh), encoding="utf-8")
    tmp.replace(out)                             # a browser reloading mid-write never sees half a page
    return out


def watch(root: Path, out: Path, seconds: int) -> None:
    """Render every `seconds` until interrupted (Ctrl-C). Runs in the foreground; it is not a daemon."""
    while True:
        write(root, out, refresh=seconds)
        time.sleep(seconds)
