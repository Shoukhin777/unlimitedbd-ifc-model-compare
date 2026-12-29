"""What changed between two versions of a building model?

  python tool.py old.ifc new.ifc                 summary
  python tool.py old.ifc new.ifc --html report.html
  python tool.py old.ifc new.ifc --json report.json

Exit status: 0 no difference, 1 differences, 2 error. Created and owned by Shoukhin."""
import argparse, collections, html, sys
from pathlib import Path
import core, step


def load(path):
    path = Path(path)
    if path.suffix.lower() in (".ifczip", ".zip", ".ifcxml"):
        raise ValueError(f"{path.name}: only plain .ifc files can be read; unzip or export it first")
    return core.Reader(step.Model(path.read_text(encoding="utf-8", errors="replace")))


def words(change):
    out = []
    for part, d in change.items():
        if part == "position":
            out.append(" and ".join([f"moved {d['moved_m']:g} m"] * bool(d["moved_m"]) + [f"turned {d['turned_degrees']:g} degrees"] * bool(d["turned_degrees"])))
        elif part == "shape":
            out.append("shape changed")
        elif part == "properties":
            out += [f"{k}: {a if a is not None else 'none'} -> {b if b is not None else 'none'}" for k, (a, b) in d.items()]
        elif part == "materials":
            out.append(f"materials: {', '.join(d[0]) or 'none'} -> {', '.join(d[1]) or 'none'}")
        else:
            out.append(f"{part}: {d[0]} -> {d[1]}")
    return out


def label(e):
    return f"{e['class'][3:].capitalize()} \"{e['name'] or 'no name'}\" ({e['guid']})"


def report(r, limit=20):
    lines = [f"Elements: {r['elements'][0]} -> {r['elements'][1]}, matched {r['matched']}",
             f"Added {len(r['added'])}, removed {len(r['removed'])}, changed {len(r['changed'])}"]
    if r["schemas"][0] != r["schemas"][1]:
        lines.append(f"IFC version: {r['schemas'][0]} -> {r['schemas'][1]}")
        lines.append("The two IFC versions write some shapes differently, so \"shape changed\" may be only a change of notation.")
    if r["warning"]:
        lines.append("WARNING: " + r["warning"])
    for n, ids in enumerate(r["repeated_ids"], 1):
        if ids:
            lines.append(f"File {n} uses {len(ids)} GlobalIds more than once; only the first element of each was compared.")
    for title in ("added", "removed"):
        if r[title]:
            kinds = collections.Counter(e["class"][3:].capitalize() for e in r[title])
            lines += ["", title.capitalize() + ": " + ", ".join(f"{n} {k}" for k, n in kinds.most_common())]
            lines += ["  " + label(e) for e in r[title][:limit]]
            if len(r[title]) > limit:
                lines.append(f"  and {len(r[title]) - limit} more")
    if r["changed"]:
        lines += ["", "Changed:"]
        for e in r["changed"][:limit]:
            lines.append("  " + label(e))
            w = words(e["changes"])
            lines += ["    " + x for x in w[:6]] + ([f"    and {len(w) - 6} more"] if len(w) > 6 else [])
        if len(r["changed"]) > limit:
            lines.append(f"  and {len(r['changed']) - limit} more")
    return "\n".join(lines + (["", "No differences found in the compared parts."] if r["identical"] else []))


def page(r, names):
    def esc(x):
        return html.escape(str(x))

    def rows(items, more):
        return "".join(f"<tr><td>{esc(e['class'][3:].capitalize())}</td><td>{esc(e['name'] or '')}</td><td>{more(e)}</td><td><code>{esc(e['guid'])}</code></td></tr>" for e in items)
    parts = [("Changed", r["changed"], "What changed", lambda e: "<br>".join(map(esc, words(e["changes"])))),
             ("Added", r["added"], "Where", lambda e: esc(e["container"] or "")), ("Removed", r["removed"], "Where", lambda e: esc(e["container"] or ""))]
    body = "".join(f"<h2>{t} ({len(i)})</h2>" + (f"<div class=t><table><tr><th>Class</th><th>Name</th><th>{h}</th><th>GlobalId</th></tr>{rows(i, f)}</table></div>" if i else "<p>None.</p>")
                   for t, i, h, f in parts)
    warning = f"<p class=w>{esc(r['warning'])}</p>" if r["warning"] else ""
    return ("<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>IFC comparison</title><style>"
            "body{font:16px/1.5 system-ui,sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem;color:#1d2733;background:#fff}table{border-collapse:collapse;width:100%}"
            "td,th{border-bottom:1px solid #d5dbe1;padding:.4rem .6rem;text-align:left;vertical-align:top}.t{overflow-x:auto}.w{background:#fff3d6;padding:.8rem}code{font-size:.8rem}</style>"
            f"<h1>IFC comparison</h1><p>{esc(names[0])} ({r['elements'][0]} elements) and {esc(names[1])} ({r['elements'][1]} elements)</p>{warning}{body}"
            "<p>Matched by GlobalId. This is a list of differences, not a check of design, clashes or building rules.</p></html>")


def main(argv=None):
    p = argparse.ArgumentParser(description="Compare two IFC building models by GlobalId")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--json", type=Path)
    p.add_argument("--html", type=Path)
    p.add_argument("--tolerance", type=float, default=0.001, help="ignore moves up to this many metres (default 0.001)")
    a = p.parse_args(argv)
    try:
        r = core.compare(load(a.old), load(a.new), a.tolerance)
        if a.json:
            a.json.write_text(core.as_json(r) + "\n", encoding="utf-8")
        if a.html:
            a.html.write_text(page(r, [Path(a.old).name, Path(a.new).name]), encoding="utf-8")
    except (OSError, ValueError, IndexError, TypeError, RecursionError) as e:
        print("error:", e, file=sys.stderr)
        return 2
    print(report(r))
    return 0 if r["identical"] else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
