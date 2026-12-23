# v5 Engine API

The contract between a **UI** and the **engine**. A UI is any static web
page (HTML/CSS/JS) that talks only to these endpoints. The engine is v4's
geometry pipeline, which a UI never touches.

Two implementations share this contract:

- **Today:** `v5/server.py`, a local Python server. Run your own UI with:
  ```
  v4/.venv/bin/python3 v5/server.py --ui path/to/your-ui --open
  ```
  The folder must contain an `index.html`. It is served at
  `http://127.0.0.1:8090/app/`, so use relative URLs for your own assets and
  absolute `/api/...` URLs for the engine.
- **In the browser:** `v5/ui/engine_browser.js`, the same methods with v4
  running in a Web Worker (Pyodide + manifold WebAssembly). This is how the
  hosted site works with no server. A UI can import it directly.

The reference UI (`v5/ui/`) keeps every engine call behind `engine.js`, which
picks `engine_http.js` (local server) or `engine_browser.js` (in-browser). Copy
those three into your UI and you have the whole API as JavaScript functions,
on either engine.

The browser engine adds a few things a UI should use:
- `fontData(path)` returns font bytes (it has no font URLs).
- `addFont(name, arrayBuffer)` adds a font the user picked.
- `onStatus(fn)` reports boot progress.
- `config()` results carry `font_substitutions` for fonts that aren't
  available in the browser.

All bodies are JSON. Errors come back as HTTP 4xx with `{"detail": "message"}`.

---

## Concepts

- **machine**: a key like `selectric12`, `blickensderfer`, `hammond`
  (see `GET /api/machines`).
- **master config**: `v4/config/<machine>.yaml`. It is never written.
- **running config**: `<machine>.running.yaml` next to the master. All edits
  land here, and every build reads it. It is shared with v4's `tune.py`.
- **field**: one setting. A UI renders fields from records; it never
  hardcodes them. The engine knows which fields each machine has.
- **job**: a build or tool run. Its output streams back line by line. Only one
  job runs at a time.

### Field record

```json
{
  "key": "size_mm",                 // id used when saving
  "path": ["font", "size_mm"],      // where it lives in the config
  "type": "float",                  // bool | int | float | str | floatlist | textblock
  "label": "Font size (mm)",
  "help": "Em-square size, matches OpenSCAD text(size=).",
  "value": 3.7,
  "options": [],                    // non-empty => pick one of {label, value} (values are strings)
  "list": false,                    // true => edited by a dedicated editor (layout rows), skip it
  "extra": true                     // present on controls tune.py built by hand; render like any other
}
```

How the reference UI treats these (your UI may differ):

- **Font files:** keys `path`, `font_path`, `label_font_path`
  and `legend_font_path` are font file paths. The reference UI shows them as
  specimens drawn in the font itself.
- **Number steps:** floats step by 0.1, or finer when the current value
  already has more decimals.
- **Alignment:** options that are all of `left` / `center` / `right` /
  `justify` are drawn as paragraph-alignment buttons.

### Section record

```json
{ "section": "Font & Alignment",
  "intro": { "text": "...", "level": "info" | "advanced" } | null,
  "fields": [ /* field records */ ] }
```

`level: "advanced"` marks high-risk settings, such as real machine dimensions
and row baselines. Make those look dangerous.

---

## Endpoints

### Machines and config

| Method & path | Body | Returns |
|---|---|---|
| `GET /api/machines` | — | `{groups: [{group, machines: [{key, label, available}]}]}`. Groups are Cylinders, Shuttles, Spheres and Slugs. |
| `GET /api/config/{m}` | — | The **machine document** (below). Creates or migrates the running copy if needed. |
| `PUT /api/config/{m}` | `{values: {key: value}, rows?: [str], preset?: str, char_overrides?: {char: {..}}}` | Machine document plus `{changed, errors: [str]}`. Only changed values are written. Comments in the YAML are preserved. |
| `POST /api/config/{m}/reset` | — | Machine document, after the running copy is replaced with the master. |
| `GET /api/configs/{m}` | — | `{current, default, configs: [{path, label, kind}]}`: other masters for this machine (variants, saved copies). |
| `POST /api/config/{m}/open` | `{path}` | Machine document, after switching which master `{m}` uses. |

**Machine document:**

```json
{
  "machine": "selectric12", "label": "Selectric I/II",
  "cfg": { /* the whole running config as JSON */ },
  "schema": [ /* section records, in display order */ ],
  "presets": { "US": ["row1", "row2", ...], ... },   // layout presets, may be {}
  "current_preset": "US" | null,                     // preset whose rows equal cfg.layout.rows
  "preset_baselines": { "Universal, Math": [3.74, -1.21, -5.71, -9.89], ... },   // baselines a preset sets on save, may be {}
  "layout_help": "str" | null,
  "fixed_row_lengths": true,     // rows must keep their exact length (Selectrics)
  "row_cap": 28 | null,          // max chars per row (cylinder/shuttle machines)
  "targets": [{value, label}],   // build targets this machine offers
  "target": "element",           // the current one
  "export_name": "selectric12_FreeSans_2.4mm",   // file name stem for downloads: machine_font_size[_target]; add date/time + extension
  "warning": {short, long} | null,
  "migrated": ["section.key", ...],   // settings just added from the master
  "running_path": "...", "master_path": "..."
}
```

**Layout rows:** these are `cfg.layout.rows`, an array of strings with one per
keyboard row. To change them, send `rows` in the PUT.
- If the rows are a preset, also send `preset: "<name>"`. The engine then sets
  the matching hemisphere map (Selectric) or baselines (Hammond), exactly as
  tune.py does.
- Rows that break `fixed_row_lengths` are refused. The refusal is reported in
  `errors`, and every other change in the PUT still saves.

**Per-character settings:** `cfg.char_overrides`, keyed by character:
`{"¢": {font_path, size_mm, dx_mm, dy_mm, snap}}`. Every field is optional:
no `font_path`/`size_mm` means the main font/size, `dx_mm`/`dy_mm` nudge it
right/up, and `snap: "baseline" | "descender"` puts the bottom of its ink on
that line, measured in its own font. They are not schema fields. To change
them, send the whole map as `char_overrides` in the PUT; it replaces the
saved one. They replaced the second font (`font2:`) and the per-character
`alignment:` keys, which are converted when a config or profile is loaded.
A font profile carries them under the path `char_overrides`.

### Fonts

| Method & path | Body | Returns |
|---|---|---|
| `GET /api/fonts` | — | `[{path, family, style}]`: every installed font (thousands; filter client-side). |
| `GET /api/font?path=` | — | The font file itself. Use it with `new FontFace(name, "url(...)")`. |
| `POST /api/weight-preview` | `{machine, text, weight_offset_mm, weight_join, weight_mitre_limit}` (+ optional `font`, `size_mm`, `char_overrides` overrides; `lines: true` adds `descender_line`) | `{glyphs: [{char, x, adv, before, after, gone, missing, area_before, area_after}], width, ascender, descender, descender_line, size_mm, offset_mm, join, mitre_limit}`. Font adjustment's preview, and the Characters page's character preview: each character's outline before and after the stroke-weight change, in its own font, size and nudge (`char_overrides`), SVG path data in mm, y up, un-mirrored (as printed); draw with `fill-rule: evenodd`. |
| `POST /api/outlines` | `{font, chars}` | `{upem, ascender, descender, glyphs: {char: {d, adv} \| null}}`. `d` is SVG path data in font units with y pointing up, so flip it when drawing. Use this when the browser refuses a font file (`FontFace.load()` rejects); FreeType, and therefore the build, often reads such fonts fine. |
| `POST /api/fonts-covering` | `{chars, paths: [path]}` | `{chars: n, lacking: {path: count}}`: how many of `chars` (spaces ignored) each font lacks or draws blank, -1 if FreeType can't open it. The font picker's "Only fonts that have every character" filter. Cached per font and character in `v4/output/coverage_cache.json` (keyed by file time and size): the first call over ~2,300 fonts takes about 30 s, after that well under a second. |
| `POST /api/glyphs` | `{font, chars, char_fonts?: {char: path}, unused_for?: path}` | `{status: {char: "ok"\|"missing"\|"blank"}, unused: {letters\|digits/numbers\|punctuation\|symbols: [char]}}`. `missing` and `blank` would build as an empty slot or a box. `unused` lists glyphs the font (`unused_for`, default `font`) has that the character set doesn't use, as swap candidates. |
| `GET /api/default-font-dir` | — | `{path}`: a font folder that exists on this machine. |

### Jobs (streamed)

Two endpoints start a job:
- `POST /api/build/{m}` with body `{fast: bool, target: str, cross_section?: bool, cross_section_angle?: number, cut_bodies?: bool}`.
  - `fast: true` means Preview (no draft angle, seconds). `false` means Render (real draft angle, slower).
  - `target` is one of the machine document's `targets`. It is also saved to the config.
- `POST /api/tool/{m}` with body `{tool: "type_test" | "legend" | "coverage" | "coverage_current", text?, chars?, font_dir?, deep?}`.
  - `text` (type test only) is printed instead of the configured type test text.

**Response:** `application/x-ndjson`, one JSON object per line, until the job
finishes:

```
{"line": "a complete log line"}
{"partial": "AssembleMinkowski: [12/88] 'r'..."}   // unterminated progress line, replaced by the next event
{"done": 0}                                          // exit code: 0 ok, >0 failed, <0 stopped
```

- **Progress:** take it from any `[n/total]` in `line` or `partial`. Those
  only count inside loops, so for a smooth bar that tracks time, use
  `v5/ui/progress.js`: it learns each job's timeline from its previous run.
- **Warnings:** lines containing `WARNING` are things the user should see.
  Examples: characters missing from the font, overhang islands, unprintable
  rows.
- **Read it** with `fetch()` and `response.body.getReader()`, splitting on
  `\n`. See `stream()` in `v5/ui/engine.js`.

| Method & path | Returns |
|---|---|
| `POST /api/build-cancel` | `{cancelled: bool}`: stops the running job. |
| `GET /api/stl/{m}` | The last built STL, binary. Add `?t=<now>` to bypass caching. Z is the build direction. |
| `GET /api/legend/{m}` | The last generated legend SVG. |
| `GET /api/coverage-report` | Markdown report of the last coverage job. |
| `POST /api/save-copy/{m}` with body `{last_build?}` | `{path}`: a timestamped STL plus a `.yaml` copy of the config, written to `v4/output/saved/`. |

### Font profiles

Saved sets of Font & Alignment values, shared across machines.

| Method & path | Body | Returns |
|---|---|---|
| `GET /api/profiles/{m}` | — | `[{name, values: {"section.key": value}, skipped, unset, active, builtin}]`. `active` means the current settings match the profile. `builtin` profiles ship with the app (`v4/config/profiles/`) and can't be renamed or deleted; a profile may name the one machine it's for (`machine:` in its file), and only that machine lists it. |
| `POST /api/profiles/{m}` | `{name}` | The updated list. Saves the current settings as a profile, so save the config first. |
| `POST /api/profiles/{m}/rename` | `{old, new}` | The updated list. |
| `POST /api/profiles/{m}/delete` | `{name}` | The updated list. |

To apply a profile, the UI maps each `values` path to the field with that
`path` and saves the result like any other edit. The engine has no "apply"
call.

### Settings files

Every download carries the settings it was built from. A settings file is
the running config YAML exactly as saved, under a comment header whose
`# te-settings: {...}` line is JSON: machine, time, what was built, the
caret's total drop, and each font's file name and a short SHA-256.

| Method & path | Body | Returns |
|---|---|---|
| `POST /api/settings-file/{m}` | `{last_build?, engine?, app?}` | `{name, text}` - the current running config as a settings file. |
| `POST /api/import-settings` | `{text}` | `{machine}` - the file (or any config YAML with a `machine:` key) became that machine's running copy; load that machine. |
| `GET /api/mapping/{m}` | — | A calibration build's position -> tested-value mapping (404 otherwise). |

The in-browser engine adds `addSyncedFont(name, bytes)` (a font from a
synced folder, session only) and `resolveFont(path)` -> `{path, kind}` (this
browser's copy of a font path from elsewhere: `same`, `yours`, `bundled` or
`missing`), and its config's `font_substitutions` entries carry `kind`.

---

## Rules for a UI

1. **Never hardcode fields.** Render whatever `schema` returns. Machines
   differ, and fields get added.
2. **Save before you build.** Builds read the running config from disk.
3. **Treat `advanced` sections as dangerous.** They hold real machine
   measurements.
4. **Only one job at a time.** A second start returns 409.
5. **Nothing here needs a framework.** The reference UI uses Vue and
   three.js from a CDN, but plain JS, React or Svelte all work. Anything
   that builds to static files is fine.
