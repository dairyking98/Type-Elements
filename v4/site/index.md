---
layout: page
title: Type Elements
description: >-
  Make 3D-printable typewriter type elements from any font - Selectric
  balls, Blickensderfer wheels, Hammond shuttles and more. Preview in 3D,
  export a print-ready STL.
---

<img class="r" src="/assets/og/selectric-render.png" alt="A generated IBM Selectric typeball with resin supports, rendered in 3D" width="480" height="487">

**Typewriter type elements, from any font.** Pick a machine, choose a typeface, arrange the keyboard, and get a
watertight STL of a working type element - a Selectric typeball, a
Blickensderfer wheel, a Hammond shuttle - ready for a resin printer.

**[Open the app](/app/)** · [How it works](/how-it-works/)

On a phone? Read on here - building elements needs a computer for now.

- **10 machines.** Selectric I/II, III and Composer, Blickensderfer, Postal, Mignon, Bennett, Helios Klimax and two Hammonds - plus five standalone type slugs.
- **Any font.** Every character is cut from the real glyph outline, with a true draft taper and the platen's curvature.
- **Print-ready.** Watertight solids with resin supports, plus an overhang check that flags islands before you slice.
- **Runs in the browser.** The engine now runs in a browser tab - and renders faster than native Python. [See the numbers](/v5-performance/).

## What's new - v5

**[The app](/app/)** is the new interface: settings grouped by task, every
font shown in its own typeface, the keyboard layout drawn in the real font
with missing characters flagged, live build logs and a 3D preview. Today it
drives the engine on your own computer (the page walks you through starting
it). A no-install version that runs entirely in your browser is close:
v4's own code already builds a full Selectric element in a tab, matching
the native output exactly, and with parallel workers it finishes faster
than native. [Read about v5](/v5/) · [Performance](/v5-performance/) ·
[Engine API](/v5-engine-api/) for anyone who wants to build their own
interface.

## Read more

- **[How it works](how-it-works)** - the Minkowski draft sum, real
  booleans, adaptive glyph outline sampling, and the geometry invariants
  that keep the pipeline correct.
- **[Machines](machines)** - every supported typewriter, and how much code
  each one actually shares with the others.
- **[Accessories](accessories)** - companion parts, like legend-card
  holders, that print alongside a machine's type elements.
- **[Behind the scenes](behind-the-scenes)** - concrete bugs and dead ends
  that shaped the design.
- **[Roadmap](roadmap)** · **[Changelog](changelog)** ·
  **[README](readme)** · **[License](license)** - print these for yourself
  freely; the software is GPL, the designs are non-commercial.

> The story behind it - collaborators, real prints, photos of the restored
> machines: [leonardchau.com/projects/type-elements](https://leonardchau.com/projects/type-elements/).

Source: [github.com/dairyking98/Type-Elements](https://github.com/dairyking98/Type-Elements)
(`v4/` is the engine, `v5/` the app).
