"""Per-character settings: one config section, keyed by character, that
says how a single character is struck - its own font and size, an x/y
nudge, and an optional snap of its ink onto the baseline or the
descender line.

    char_overrides:
      "¢": {font_path: "FreeSerif.ttf", size_mm: 2.4, dy_mm: 0.1}
      "^": {snap: descender}
      "⅌": {font_path: "CambriaMath.ttf", size_mm: 1.9, snap: baseline}

Every field is optional: no font_path / size_mm = the main font / size,
no dx_mm / dy_mm = 0. dx_mm is right, dy_mm is up, both in the glyph's own
reading frame (before the element mirrors it), the same frame as
alignment.center_offset_mm. snap measures the character's ink bottom in
the font and size it is struck in, when the config loads, and moves it
onto the baseline (0) or the font's descender line (glyph_poc.
font_descender_mm); dy_mm is added on top.

Why the two snaps: a struck typewriter caret sits low, but digital fonts
draw U+005E up near cap height, where it doubles as the spacing
circumflex - "^": {snap: descender} drops it (measured on the descending
lowercase, since fonts' own descender metrics are often padded or wrong:
Comic Mono declares -386 units, its p reaches -609). Many TTFs sink "_"
well below the baseline to clear descenders in running text, which puts
it off the bottom of a struck character cell - a dy_mm lifts it. The per
sign (U+214C), struck on Hammond shuttles, usually comes from another font
whose glyph sits wherever that font puts it - snap: baseline. The caret
and underscore idea and the characterization of the problem come from
RobertG's OpenSCAD Blickensderfer wheel generator (badonoer.blogspot.com,
CC BY-SA 4.0) `caretDrop`/`uScoreLift`; the implementation is our own.

Keyed by character rather than by slot, so a setting follows the
character wherever the layout puts it (and a font profile can carry the
fixes its font needs - e.g. a ¢ from another font for one that lacks it).

This replaced (2026-10-26) the second font (font2: font2_path/
font2_chars/font2_size_mm/font2_composer_cap_height) and the
per-character parts of alignment: (modified_left/right_chars + offsets,
caret_auto_drop/caret_drop_mm, underscore_lift_mm, per_auto_baseline/
per_raise_mm, the Selectric custom_h/v_chars + offsets). from_legacy()
converts those, so an old config or profile renders the same; tune_tables.
migrate_running_config / font_profiles.upgrade_values call it.

Only PyYAML-free stdlib at import time, so tune_tables/font_profiles can
use the converters without loading FreeType; resolve() imports glyph_poc
lazily.
"""
import json
import re
from collections import namedtuple

SECTION = "char_overrides"
FIELDS = ("font_path", "size_mm", "dx_mm", "dy_mm", "snap")
SNAPS = ("baseline", "descender")

# The Composer sizes by cap height; v2's conversion to the size every other
# machine uses (ibm.scad:186,190 - same constant as selectric_composer.py).
COMPOSER_CAP_TO_SIZE = 2.834

Spec = namedtuple("Spec", "font_path size_mm dx_mm dy_mm")


def entries(cfg):
    """The config's per-character entries, cleaned: {char: {field: value}}
    with only known fields, numbers as floats, blank values dropped."""
    out = {}
    for char, raw in ((cfg or {}).get(SECTION) or {}).items():
        char = str(char)
        if len(char) != 1 or not isinstance(raw, dict):
            continue
        e = {}
        if raw.get("font_path"):
            e["font_path"] = str(raw["font_path"])
        for k in ("size_mm", "dx_mm", "dy_mm"):
            if raw.get(k) not in (None, ""):
                e[k] = float(raw[k])
        if raw.get("snap") in SNAPS:
            e["snap"] = raw["snap"]
        out[char] = e
    return out


def resolve(cfg, font_path, size_mm):
    """{char: Spec(font_path, size_mm, dx_mm, dy_mm)} for every character
    with an entry, font and size filled in from the main ones, dy_mm
    including the snap (measured here, once per config load)."""
    table = {}
    for char, e in entries(cfg).items():
        path = e.get("font_path") or font_path
        size = e.get("size_mm") or size_mm
        dy = e.get("dy_mm", 0.0)
        if e.get("snap"):
            dy += _snap_shift(char, e["snap"], path, size)
        table[char] = Spec(path, size, e.get("dx_mm", 0.0), dy)
    return table


def font_for(table, char, font_path, size_mm):
    """(font path, size) a character is struck in."""
    spec = table.get(char) if char else None
    return (spec.font_path, spec.size_mm) if spec else (font_path, size_mm)


def offsets(table):
    """{char: (dx_mm, dy_mm)} - glyph_poc.alignment_offset's char_offsets."""
    return {c: (s.dx_mm, s.dy_mm) for c, s in table.items() if s.dx_mm or s.dy_mm}


def to_json(table):
    """A resolved table as JSON (type_test.py --char-overrides-json)."""
    return json.dumps({c: list(s) for c, s in table.items()}, ensure_ascii=False)


def from_json(text):
    return {c: Spec(*v) for c, v in (json.loads(text) if text else {}).items()}


def _snap_shift(char, snap, path, size):
    """Upward shift (mm) that puts the character's ink bottom on the
    baseline / descender line, measured in its own font; 0.0 (and a build
    log warning) when there's nothing to measure."""
    import os
    import glyph_poc
    try:
        face = glyph_poc.load_font_face(path)
        bottom = glyph_poc._ink_bottom_mm(face, char, glyph_poc.em_to_mm_scale(float(size), face.units_per_EM), path)
        line = 0.0 if snap == "baseline" else glyph_poc.font_descender_mm(path, size)
    except Exception as e:
        _warn(f"{char!r}: couldn't snap to the {snap} - couldn't read {os.path.basename(str(path))} ({e})")
        return 0.0
    if bottom is None:
        # say so: otherwise the element strikes the font's placeholder glyph
        # and the setting looks like it does nothing
        _warn(f"{os.path.basename(path)} has no {char!r} (U+{ord(char):04X}) - nothing to snap to the {snap}, "
              f"and the element strikes the font's placeholder. Pick a font that has it for this character.")
        return 0.0
    if line is None:
        _warn(f"{os.path.basename(path)} has none of p q g j y to find its descender line - {char!r} isn't snapped")
        return 0.0
    return line - bottom


def _warn(text):
    try:
        import build_log
        build_log.warn("Character settings", text)
    except Exception:
        pass


# ------------------------------------------------------------ old settings

LEGACY_ALIGN_KEYS = ("modified_left_chars", "modified_left_offset_mm", "modified_right_chars",
                     "modified_right_offset_mm", "caret_auto_drop", "caret_drop_mm", "underscore_lift_mm",
                     "per_auto_baseline", "per_raise_mm", "custom_h_chars", "custom_h_offset",
                     "custom_v_chars", "custom_v_offset")


def has_legacy(cfg):
    align = (cfg or {}).get("alignment") or {}
    return "font2" in (cfg or {}) or any(k in align for k in LEGACY_ALIGN_KEYS)


def from_legacy(cfg):
    """char_overrides equivalent to a config's old font2: section and
    per-character alignment: keys - same fonts, same offsets, same
    automatic caret / per-sign placement."""
    out = {}

    def add(chars, key, value):
        if not value:
            return
        for c in chars or "":
            e = out.setdefault(c, {})
            e[key] = e.get(key, 0.0) + float(value)

    f2 = cfg.get("font2") or {}
    size2 = f2.get("font2_size_mm") or (
        float(f2["font2_composer_cap_height"]) / COMPOSER_CAP_TO_SIZE if f2.get("font2_composer_cap_height") else None)
    for c in f2.get("font2_chars") or "":
        e = out.setdefault(c, {})
        if f2.get("font2_path"):
            e["font_path"] = f2["font2_path"]
        if size2:
            e["size_mm"] = float(size2)

    a = cfg.get("alignment") or {}
    left = a.get("modified_left_chars") or ""
    add(left, "dx_mm", a.get("modified_left_offset_mm"))
    # a character in both groups takes the left one (glyph_poc.alignment_offset did)
    add("".join(c for c in (a.get("modified_right_chars") or "") if c not in left), "dx_mm",
        a.get("modified_right_offset_mm"))
    # Selectric: custom_h is subtracted after the mirror, i.e. +x before it
    add(a.get("custom_h_chars"), "dx_mm", a.get("custom_h_offset"))
    add(a.get("custom_v_chars"), "dy_mm", a.get("custom_v_offset"))
    add("⅌", "dy_mm", a.get("per_raise_mm"))
    add("^", "dy_mm", -float(a.get("caret_drop_mm") or 0.0))
    add("_", "dy_mm", a.get("underscore_lift_mm"))
    if a.get("per_auto_baseline"):
        out.setdefault("⅌", {})["snap"] = "baseline"
    if a.get("caret_auto_drop"):
        out.setdefault("^", {})["snap"] = "descender"
    return {c: {k: e[k] for k in FIELDS if k in e and (k in ("font_path", "snap") or e[k])}
            for c, e in out.items() if any(k in ("font_path", "snap") or e[k] for k in e)}


def strip_legacy(text):
    """Config text with the font2: section and the old per-character
    alignment: keys (and the comment lines right above each) removed."""
    text = _drop_section(text, "font2")
    sec = _section_span(text, "alignment")
    if sec:
        body = text[sec[0]:sec[1]]
        for key in LEGACY_ALIGN_KEYS:
            body = re.sub(rf'(?:^([ \t]+)#[^\n]*\n(?=(?:\1#[^\n]*\n)*\1{key}:))*^[ \t]+{key}:[^\n]*\n?', "",
                          body, flags=re.MULTILINE)
        text = text[:sec[0]] + body + text[sec[1]:]
    return text


def _section_span(text, key):
    """(start of the body, end) of a top-level section - its indented and
    blank lines after the header."""
    m = re.search(rf'^{re.escape(key)}:[^\n]*\n?', text, re.MULTILINE)
    if not m:
        return None
    end = m.end()
    for line in re.finditer(r'[^\n]*\n|[^\n]+$', text[m.end():]):
        s = line.group(0)
        if s.strip() and not s[0].isspace():
            break
        end = m.end() + line.end()
    while end > m.end() and text[:end].endswith("\n\n"):
        end -= 1
    return m.end(), end


def _drop_section(text, key):
    m = re.search(rf'(?:^#[^\n]*\n)*^{re.escape(key)}:[^\n]*\n?', text, re.MULTILINE)
    if not m:
        return text
    _start, end = _section_span(text, key)
    rest = text[end:]
    return text[:m.start()] + (rest.lstrip("\n") if text[:m.start()].endswith("\n\n") else rest)


# ------------------------------------------------------------ writing

HEADER = ("# Per-character settings, keyed by character - edited on the web app's\n"
          "# Characters page (click a character). font_path / size_mm: strike it in\n"
          "# another font or size (blank = the main one). dx_mm / dy_mm: nudge\n"
          "# right / up. snap: baseline | descender puts the bottom of its ink on\n"
          "# that line, measured in its own font. See lib/char_overrides.py.\n")


def _num(v):
    r = repr(float(v))
    if "e" in r or "n" in r:                     # PyYAML reads 1e-05 as a string
        r = f"{float(v):.10f}".rstrip("0")
        r = r + "0" if r.endswith(".") else r
    return r


def dump_block(overrides):
    """The section as YAML text, one flow mapping per character. Flow style
    on purpose: tune_tables.patch_yaml_value finds a key by its bare name at
    the start of a line anywhere in the file, so a block-style `font_path:`
    or `size_mm:` here could be patched in place of font.size_mm or the
    label's font_path - inside {...} they are never at a line start."""
    if not overrides:
        return f"{SECTION}: {{}}\n"
    lines = [f"{SECTION}:\n"]
    for char, e in overrides.items():
        parts = []
        for k in FIELDS:
            v = e.get(k)
            if v in (None, ""):
                continue
            parts.append(f"{k}: {v if k == 'snap' else json.dumps(v, ensure_ascii=False) if k == 'font_path' else _num(v)}")
        lines.append(f"  {json.dumps(char, ensure_ascii=False)}: {{{', '.join(parts)}}}\n")
    return "".join(lines)


def patch_block(text, overrides):
    """Config text with the section replaced - or, new, added with HEADER
    right after the alignment: section (else at the end)."""
    block = dump_block(clean(overrides))
    m = re.search(rf'^{SECTION}:[^\n]*\n?', text, re.MULTILINE)
    if not m:
        align = _section_span(text, "alignment")
        if align:
            at = align[1]
            return text[:at].rstrip("\n") + "\n\n" + HEADER + block + "\n" + text[at:].lstrip("\n")
        return text.rstrip("\n") + "\n\n" + HEADER + block
    _s, end = _section_span(text, SECTION)
    rest = text[end:]
    return text[:m.start()] + block + ("\n" + rest.lstrip("\n") if rest.strip() else "")


def clean(overrides):
    """Entries as the UI / a profile sends them, normalised like entries();
    characters with nothing set are dropped."""
    return {c: e for c, e in entries({SECTION: overrides or {}}).items() if e}
