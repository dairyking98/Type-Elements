# SolidCraft design bench

The element **bodies** (no type, no logo) as parametric SolidCraft designs. Body changes are designed here, then ported to v4.
**v4 is the source of truth:** these files are generated from its configs and always follow the code, unless a change is in progress.

    ./build.sh                 # all machines: numbers from v4/config/*.yaml -> build/<machine>.sc, checked against v4
    ./build.sh mignon helios   # only these

Open `build/<machine>.sc` in SolidCraft and change the named parameters. An edited design is kept by the next build (`FORCE=1` replaces it).

- `gen.py`: one builder per machine; `bench.py`: shared parts (shaft bore, grooves, webs, hull outlines); `<machine>.json`: the build script made.
- `check.py <machine> <stl> [config]`: slices the SolidCraft body and v4's every 0.1 mm and compares. To test a size change, export the
  design with `solidcraft-cli run --in build/x.sc --param name=value --out x.stl` and pass a config with the same change.
- Machines: Blickensderfer, Postal, Selectric I/II, III, Composer, Mignon, Helios Klimax, Bennett, Hammond, Hammond Split (left and right half).
  Slugs, gauges and resin supports are not modelled (Leonard 2026-12-20: just elements).

- Vaulted roof (`roof_vault_deg` in a Blick or Postal config): `gen.py blickensderfer <config.yaml>` models it too. The default config has it
  off, so `build.sh` does not make it; `build/blickensderfer_vaulted.sc` is the Steile Zierschrift one. Parameters: `vault_a` (domes), `web_a`
  (web arches, 2 deg less), `roof_fillet`, `web_tip`.

Known limits
- Counts (columns, holes, webs, teeth), and Hammond Split's web angles, are fixed numbers in the design: change them in the config and rebuild.
- Not modelled, the builder stops: banded wheel style, Blick's early slot drive pin, Hammond's grooved shuttle, a stepped Selectric boss,
  Bennett's resin roof taper, a Helios clip angle other than 180.
- Hammond Split's web tail is flat panels where v4 has a curved hull: 0.02 mm off typically, up to 0.2 mm where it meets the hub.
