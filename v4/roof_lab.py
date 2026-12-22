#!/usr/bin/env python3
"""Roof lab: try a change to an element's vaulted inside roof, measure it, picture it, compare runs side by side.

    .venv/bin/python3 roof_lab.py run NAME [--machine blickensderfer] [--style watershed] [--angle 36] [--fillet 0.8]
                                           [--p WS_RIM=0.6 --p WS_RING=0.5,1.0 ...] [--note "why"] [--with-type]
    .venv/bin/python3 roof_lab.py note NAME "PreForm: 0 supports"     # record what the slicer said
    .venv/bin/python3 roof_lab.py list | page

Each run builds the element body (no type unless --with-type, so ~10 s), then:
  - layer_check at 30 and 34 deg inside the hollow (the spots PreForm hangs supports on, and anything that starts in
    mid-air), resin volume;
  - a picture: the roof from inside with faces flatter than 34 deg in red, and a cut through a web;
  - results/<NAME>/: roof.stl (drag into PreForm), config.yaml, result.json, build.log, pic.png.
index.html in the lab folder shows every run, lowest resin volume first. --p takes roof_surface.py constants (WS_RIM, WS_SOFT,
WS_BLEND, WS_RING, WALL_FILLET, ...); a comma list makes one run per value (NAME-<value>), built in parallel.
Lab folder: ~/projects/prints/roof-lab (P:\\prints\\roof-lab on Windows), or $ROOF_LAB_DIR.
"""
import argparse, datetime, html, itertools, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(HERE, ".venv", "bin", "python3")
LAB = os.environ.get("ROOF_LAB_DIR", os.path.expanduser("~/projects/prints/roof-lab"))
RUNS = os.path.join(LAB, "results")


def hollow(cfg):
    """(r_in, r_out, above) of the hollow under the roof, for layer_check (Blick/Postal style wheels)."""
    e = cfg["element"]
    if cfg.get("machine") == "bennett":
        shell = float(e["shell_size"])
        return (float(e["shaft_diameter"]) / 2 + shell + float(e["core_groove_d"]) / 2 + 0.1,
                float(e["element_diameter"]) / 2 - shell - 0.1, float(e["element_height"]) * 0.34)     # above the alignment holes
    wall = float(e.get("wall_min_thickness", 1.5))
    ri = float(e.get("core_id_in", 0.125)) * 25.4 / 2 + float(e.get("core_id_offset", 0)) / 2 + wall + 0.1
    ro = float(e["element_diameter"]) / 2 - wall - 0.1
    return ri, ro, float(e["element_height"]) * 0.27


def run_one(name, a, params):
    import yaml
    out = os.path.join(RUNS, name)
    os.makedirs(out, exist_ok=True)
    src = a.config or os.path.join(HERE, "config", f"{a.machine}.yaml")
    cfg = yaml.safe_load(open(src))
    e = cfg.setdefault("element", {})
    e["roof_vault_deg"] = a.angle
    if a.fillet is not None:
        e["roof_fillet_mm"] = a.fillet
    if a.style:
        e["roof_style"] = a.style
    if a.slot:
        e["core_web_reach_mm"] = a.slot
    e["core_web_peak"] = bool(a.peak)
    e["floor_fillet_mm"], e["pin_support_fillet_mm"] = a.floor, a.pin
    if not a.with_type:                     # the roof needs no characters: blank them (same slots, nothing to cut)
        lay = cfg.get("layout") or {}
        lay["rows"] = [" " * len(r) for r in lay.get("rows", [])]
    cfg.setdefault("output", {})
    cfg_path = os.path.join(out, "config.yaml")
    yaml.safe_dump(cfg, open(cfg_path, "w"), sort_keys=False, allow_unicode=True)
    stl = os.path.join(out, "roof.stl")
    env = dict(os.environ, ROOF_LAB=json.dumps(params))
    t0 = datetime.datetime.now()
    with open(os.path.join(out, "build.log"), "w") as log:
        rc = subprocess.run([PY, os.path.join(HERE, "generate.py"), cfg_path, "--no-minkowski", "--no-resin-support",
                             "--no-core-groove", "--out", stl], cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
    res = {"name": name, "time": t0.strftime("%Y-%m-%d %H:%M"), "machine": a.machine, "style": e.get("roof_style", "arched"),
           "angle": a.angle, "fillet": e.get("roof_fillet_mm"), "params": params, "slot": a.slot or 5.0, "peak": bool(a.peak), "floor": a.floor, "pin": a.pin, "note": a.note or "",
           "preform": "", "build_ok": rc == 0, "build_s": round((datetime.datetime.now() - t0).total_seconds(), 1)}
    if rc == 0:
        import trimesh
        m = trimesh.load(stl)
        res["resin_ml"] = round(m.volume / 1000, 3)
        res["watertight"] = bool(m.is_watertight)
        ri, ro, above = hollow(cfg)
        for ang in (30, 34):
            txt = subprocess.run([PY, os.path.join(HERE, "layer_check.py"), stl, "--angle", str(ang), "--inside",
                                  f"{ri:.2f}", f"{ro:.2f}", "--above", f"{above:.2f}"], capture_output=True, text=True).stdout
            head = re.search(r"(\d+) spots?, ([\d.]+) mm2", txt)
            res[f"spots_{ang}"] = int(head.group(1)) if head else 0
            res[f"mm2_{ang}"] = float(head.group(2)) if head else 0.0
            res[f"midair_{ang}"] = txt.count("MID-AIR")
            res[f"spot_list_{ang}"] = [l.strip() for l in txt.splitlines()[1:] if "mm2 at height" in l][:40]
        subprocess.run([PY, os.path.abspath(__file__), "_pic", stl, os.path.join(out, "pic.png"), "8" if a.machine != "bennett" else "inf", f"{above:.2f}"], cwd=HERE)
    json.dump(res, open(os.path.join(out, "result.json"), "w"), indent=1)
    print(f"{name}: " + (f"{res['resin_ml']} mL, {res['mm2_30']} mm2 @30 ({res['spots_30']} spots), {res['mm2_34']} mm2 @34, "
                         f"mid-air {res['midair_30']}, {res['build_s']} s" if rc == 0 else f"BUILD FAILED, see {out}/build.log"))
    return res


def picture(stl, png, holes, above):
    """Left: the roof from inside, faces flatter than 34 deg (facing down) in red. Right: a cut through a web."""
    sys.path[:0] = [os.path.join(HERE, "lib")]
    import numpy as np, trimesh, scad_primitives as sp
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    rot = lambda a, ax: trimesh.transformations.rotation_matrix(np.radians(a), ax)
    m = trimesh.load(stl); m.merge_vertices(); b = sp.to_manifold(m)
    half = 180.0 / holes
    fig, ax = plt.subplots(1, 3, figsize=(24, 7.5))
    zcut = above + 3.0
    views = ((b.trim_by_plane([0, 0, 1], zcut), rot(180 - 40, [1, 0, 0]), False),
             (b.rotate([0, 0, half]).trim_by_plane([0, 1, 0], 0), rot(-95, [1, 0, 0]), True),
             (b.trim_by_plane([0, 0, -1], -(above + 2.0)), rot(-40, [1, 0, 0]), False))
    for a, (man, R, cut) in zip(ax, views):
        q = sp.from_manifold(man)
        V, F = trimesh.remesh.subdivide_to_size(q.vertices, q.faces, 1.0)
        q = trimesh.Trimesh(V, F, process=False)
        n0 = q.face_normals.copy()
        flat_cut = (np.abs(q.triangles_center[:, 1]) < 1e-3) & cut
        steep = np.degrees(np.arcsin(np.clip(-n0[:, 2], -1, 1)))          # >0: facing down; 90 = a level ceiling
        on_cut = np.abs(q.triangles_center[:, 2] - zcut) < 1e-3                # the cut face itself
        bad = (n0[:, 2] < 0) & (steep > 90 - 34) & (q.triangles_center[:, 2] > above) & ~flat_cut & ~on_cut
        q.apply_transform(R)
        g = q.face_normals[:, 2] > 0
        t = q.triangles[g]; k = np.argsort(t[:, :, 2].mean(1)); nn = q.face_normals[g]
        s = .1 + .62 * np.clip(nn @ np.array([.6, .5, .62]), 0, 1) + .25 * np.clip(nn @ np.array([-.8, .2, .55]), 0, 1)
        col = plt.cm.bone(np.clip(s, 0, 1))
        col[flat_cut[g]] = (.8, .45, .25, 1)
        col[bad[g]] = (.85, .1, .1, 1)
        a.add_collection(PolyCollection(t[k][:, :, :2], facecolors=col[k], edgecolors=col[k], lw=.2))
        a.autoscale(); a.set_aspect("equal"); a.axis("off")
    ax[0].set_title("roof from inside (red = flatter than 34 deg)"); ax[1].set_title("cut through a web"); ax[2].set_title("floor from above, with the drive pin support")
    plt.savefig(png, dpi=55, bbox_inches="tight")


def page():
    runs = []
    for d in sorted(os.listdir(RUNS)) if os.path.isdir(RUNS) else []:
        p = os.path.join(RUNS, d, "result.json")
        if os.path.isfile(p):
            runs.append(json.load(open(p)))
    runs.sort(key=lambda r: r.get("resin_ml", 1e9))         # Leonard 2026-12-21: score by lowest volume
    esc = html.escape
    cards = []
    for r in runs:
        nums = (f"<b>{r.get('resin_ml', '?')} mL</b> · {r.get('mm2_30', '?')} mm² @30° ({r.get('spots_30', '?')} spots) · {r.get('mm2_34', '?')} mm² @34° · "
                f"slots to {r.get('slot', 5):g} mm{' peaked' if r.get('peak') else ''} · floor fillet {r.get('floor', 0):g} · pin fillet {r.get('pin', 0):g}" + (f" · <span class=bad>{r['midair_30']} start in mid-air</span>" if r.get("midair_30") else "")
                if r.get("build_ok") else "<span class=bad>build failed</span>")
        params = ", ".join(f"{k}={v}" for k, v in r["params"].items()) or "defaults"
        pf = f"<div class=pf>PreForm: {esc(r['preform'])}</div>" if r.get("preform") else ""
        spots = "".join(f"<li>{esc(s)}</li>" for s in r.get("spot_list_30", []))
        cards.append(f"""<div class=card><h3>{esc(r['name'])}</h3><div class=meta>{esc(r['time'])} · {esc(r['machine'])} · {esc(r['style'])} {r['angle']}° ·
 fillet {r.get('fillet')} · {esc(params)}</div><div class=nums>{nums}</div>{pf}<div class=note>{esc(r.get('note', ''))}</div>
<a href="results/{esc(r['name'])}/pic.png"><img src="results/{esc(r['name'])}/pic.png" loading=lazy></a>
<div class=files><a href="results/{esc(r['name'])}/roof.stl">roof.stl</a> · <a href="results/{esc(r['name'])}/config.yaml">config</a>
 · <details><summary>spots @30°</summary><ul>{spots}</ul></details></div></div>""")
    doc = f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>Roof lab</title><style>
body{{font:14px system-ui,sans-serif;margin:16px;background:#f4f4f2;color:#222}} h1{{margin:0 0 4px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(560px,1fr));gap:14px}}
.card{{background:#fff;border-radius:8px;padding:10px 12px;box-shadow:0 1px 3px #0002}} .card h3{{margin:0}}
.meta{{color:#666;font-size:12px}} .nums{{margin:6px 0}} .bad{{color:#b00}} .pf{{color:#060;font-weight:600}}
.note{{font-style:italic;color:#444}} img{{width:100%}} .files{{font-size:12px}} details{{display:inline}}</style></head><body>
<h1>Roof lab</h1><p>{len(runs)} runs, lowest resin volume first. mm² = area our own check calls unsupported; only PreForm's verdict (green) settles it. Made by
<code>Type-Elements/v4/roof_lab.py</code>; refreshed {datetime.datetime.now():%Y-%m-%d %H:%M}.</p>
<div class=grid>{''.join(cards)}</div></body></html>"""
    open(os.path.join(LAB, "index.html"), "w").write(doc)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("name")
    r.add_argument("--machine", default="blickensderfer")
    r.add_argument("--config", help="start from this yaml instead of config/<machine>.yaml")
    r.add_argument("--style", default="watershed", help="arched | smooth | watershed | steepen")
    r.add_argument("--angle", type=float, default=36.0)
    r.add_argument("--fillet", type=float)
    r.add_argument("--p", action="append", default=[], help="roof_surface constant, e.g. WS_RIM=0.6 or WS_RING=0.3,0.6")
    r.add_argument("--slot", type=float, help="mm from the axis the 3 centre slots are cut out to (default 5)")
    r.add_argument("--floor", type=float, default=0.0, help="mm, round the hollow's floor corners (steepen style)")
    r.add_argument("--pin", type=float, default=0.0, help="mm, fillet the drive pin support into the floor (needs --floor)")
    r.add_argument("--peak", action="store_true", help="pointed top on those slots instead of a level round one")
    r.add_argument("--note", default="")
    r.add_argument("--with-type", action="store_true")
    r.add_argument("--jobs", type=int, default=3)
    n = sub.add_parser("note"); n.add_argument("name"); n.add_argument("text")
    sub.add_parser("list"); sub.add_parser("page")
    p = sub.add_parser("_pic"); p.add_argument("stl"); p.add_argument("png"); p.add_argument("holes", type=float); p.add_argument("above", type=float)
    a = ap.parse_args()
    os.makedirs(RUNS, exist_ok=True)
    if a.cmd == "_pic":
        return picture(a.stl, a.png, a.holes, a.above)
    if a.cmd == "run":
        keys = [kv.split("=", 1) for kv in a.p]
        combos = list(itertools.product(*[[float(x) for x in v.split(",")] for _k, v in keys])) or [()]
        jobs = []
        for c in combos:
            params = {k: v for (k, _), v in zip(keys, c)}
            multi = [f"{v:g}" for (k, vals), v in zip(keys, c) if "," in vals]
            jobs.append(("-".join([a.name] + multi), params))
        with ThreadPoolExecutor(max(1, a.jobs)) as ex:
            list(ex.map(lambda j: run_one(j[0], a, j[1]), jobs))
    elif a.cmd == "note":
        p = os.path.join(RUNS, a.name, "result.json")
        res = json.load(open(p)); res["preform"] = a.text; json.dump(res, open(p, "w"), indent=1)
    elif a.cmd == "list":
        for d in sorted(os.listdir(RUNS)):
            p = os.path.join(RUNS, d, "result.json")
            if os.path.isfile(p):
                x = json.load(open(p))
                print(f"{x['name']:28} {x['time']} {x['style']:9} {x.get('mm2_30', '-'):>6} mm2@30 {x.get('resin_ml', '-'):>6} mL  {x['preform']}")
    page()
    print(f"page: {os.path.join(LAB, 'index.html')}")


if __name__ == "__main__":
    main()
