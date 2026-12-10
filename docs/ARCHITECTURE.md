# Code structure and module notes

When I started writing these conversational screens, the first thing I wanted to avoid was burying the G-code math inside Qt widget callbacks. If you've ever tried to debug a helical lead-in radius or a stepover loop when it's tangled up with `QLineEdit` signals and LinuxCNC status polling, you know how painful that gets.

So the project is split into pure-Python toolpath generators on one side, and the Qt/Probe Basic UI on the other.

```text
pb_conversational.py (UserTab)
 ├── ThreadPage  -> conv_common.py, thread_mill_gen.py, thread_sketch.py
 ├── PocketPage  -> conv_common.py, pocket_gen.py, pocket_sketch.py, effort.py
 ├── ContourPage -> pocket_page.py, contour_gen.py, pocket_sketch.py, effort.py
 └── Holgura     -> backlash_ini.py
```

## Pure-Python G-code generators

`thread_mill_gen.py`, `pocket_gen.py`, `contour_gen.py`, and `effort.py` only import `math` (plus a couple of number-formatting helpers they share with each other). None of them import Qt, `qtpyvcp`, or `linuxcnc`. You can import them from a normal Python shell on any PC, pass a params object, and inspect the resulting G-code lines.

Each generator follows the same flow: populate a parameters object (`ThreadMillParams`, `PocketParams`, or `ContourParams`), run `validate(p)` to get a list of blocking errors, call `plan(p)` to compute the geometry (radii, Z levels, entry moves, compensated center feedrates), and call `generate(p)` to get the commented `.ngc` program as a list of lines.

- `thread_mill_gen.py` handles 60° internal and external thread milling (metric ISO and Unified UNC/UNF), tangential helical lead-in/lead-out (`lead_arc()`, with Z rise matched to the polar angle swept around the thread axis and edge-referred `LEAD FEED %`), optional 120° mouth chamfering with the lower flank of the tooth, and full-retract peck drilling (`drill_pecks()`, `drill_tip_z()`). It also includes the lookup table for BB single-form thread mills (`BK2055` / `BF2055`), which are the ones I use most in the shop. On coarse pitches where whole turns plus the lead arc push the start or end of the helix above `Z TOP`, `thread_r_plane()` raises the thread-milling R-plane to clear it so the machine never feeds upward from R or rapids downward back to R.
- `pocket_gen.py` generates inside-out clearing for rectangular and circular pockets centered at `X0 Y0`. On small mills or retrofits with a bit of screw wear, zig-zag clearing constantly reverses load and eats backlash on every pass, so these toolpaths always cut in a single direction (climb or conventional) from the center outward, with helical or center-ramp entry, tangent S-curve step-overs (`step_s()`) between rectangular loops, and tangential arc lead-in/out on the finishing pass (capped to the roughed area in narrow/short pockets, at edge-referred `lead_feed()`). The optional adaptive roughing (`adaptive = True`) swaps the offset loops for a constant-engagement spiral, a trochoidal channel along the pocket axis, a stadium spiral out to the long walls and shrinking corner passes. It's all closed-form arcs and lines from `math`: these shapes are simple enough that there's no need for a polygon clipping library or a stock simulation.
- `contour_gen.py` subclasses `PocketParams` (`ContourParams`) and reuses the loop, S-curve, and G-code emission routines from `pocket_gen.py`, working from the outside of a rectangular stock block (`STOCK X` x `STOCK Y`) inward to leave a finished rectangular or circular island at `X0 Y0` (with optional `ADAPTIVE` load control and direct transition into wall finishing at the bottom level).
- `effort.py` estimates the peak cutting load of a pocket or contour (`pocket_gen.effort(p, k)` / `contour_gen.effort(p, k)`). Instead of trusting the nominal stepover, `_engage()` samples the forward half of the cutter (`RAYS = 36`, every 5°) against the solid material left by the previous pass (`sd_rrect()` for rounded rectangles, circles, and stock boundaries, so all distance checks are closed-form). `_rrect_path()` and `_side_steps()` sample straight walls coarsely along the middle and finely near the corners, where engagement spikes. From the engaged width `w` and contact arc `phi`, `Load` computes material removal rate `Q`, mean chip thickness `hm = fz * w / (rt * phi)` (floored at `HM_MIN = 0.005 mm` where Kienzle breaks down), specific cutting force `kc = kc1 * hm^-mc` from `MATERIALS` (ISCAR material groups), net spindle power `P` and torque `M`. Pocket loops are symmetric about both axes so `_peak_loop()` only scans the first quadrant (`quarter=True`), `rect_loops()` caches identical corner geometries, and `contour_loops()` skips ray sampling when a loop is completely inside the stock block. The whole calculation takes a few milliseconds so it updates live on every keystroke.

### Validation guards and RS274NGC output

Because the UI calls `validate()`, `plan()`, and `effort()` live as you type, the generators enforce hard sanity limits so half-typed values (like `0.001` in `STEP Z` or `RAMP ANGLE` on the way to something else) don't lock up the screen or generate broken G-code:
- `MAX_LEVELS = 200` Z levels, `MAX_SIZE = 200` cutter diameters for pocket/stock size, `RAMP_ANGLE_MIN = 0.5°`, `MAX_PASSES = 20000` in adaptive spirals/corners, `MAX_PECKS = 500` in drilling (so a tiny peck never silently stops halfway down the hole), and `MAX_TURNS = 1000` in thread milling.
- `emit_moves()` formats coordinates to 4 decimal places (`_fmt()`) and emits any arc whose radius is smaller than `ARC_MIN = 0.001` as a straight `G1` move so LinuxCNC never halts on a zero-radius `I0.0000 J0.0000` corner arc.

## UI screens and live sketches (`qtpy`)

All UI modules import from `qtpy` rather than `PyQt5` or `PySide6`. That way the same files run unmodified on Probe Basic 0.6.x (Debian 12 Bookworm, PyQt5) and Probe Basic 1.0.x (Debian 13 Trixie, PySide6).

`conv_common.py` holds `ConvPage`, the base widget shared by the six conversational screens. It takes care of reading `[DISPLAY] PROGRAM_PREFIX` and `[TRAJ] LINEAR_UNITS` from the machine `.ini`, talking to QtPyVCP's `status` and `tooltable` plugins when running live inside LinuxCNC, picking the right Probe Basic font (`Bebas Kai` vs `Probe Basic Bebas Mono`), saving the last-used values per unit system (`MM` / `IN`) into `last_*.json`, and writing `.ngc` files with auto-incremented names (`_1`, `_2`...) so you don't accidentally overwrite a program you already proved out.

The screens themselves live in `pb_conversational.py` (`ThreadPage` and the `UserTab` container that docks everything into Probe Basic on startup), `pocket_page.py` (`PocketPage`), and `contour_page.py` (`ContourPage`, which subclasses `PocketPage` and swaps in the stock fields and island geometry).

For the visuals (`thread_sketch.py` and `pocket_sketch.py`), instead of static bitmaps I wrote `QPainter` widgets that draw both a schematic cross-section (with the Z input boxes aligned to their reference planes) and a scaled top-down plan view. Because the plan view renders the actual output of `plan(p)` / `sample_paths(p, k)` (or a coarser `PREVIEW_LOAD = 0.40` pass in adaptive mode so the individual stages stay readable), you can immediately see the helix diameter, number of radial passes, cutter size relative to the bore or island, and climb/conventional arc direction before posting anything.

## Backlash panel and `.ini` parser

`backlash.py` and `backlash_ini.py` follow the same separation: `backlash_ini.py` is pure Python and deals with parsing and rewriting `[JOINT_n] BACKLASH` in the LinuxCNC `.ini` file without trashing comments or formatting, while `backlash.py` (`Holgura`) builds the touchscreen-friendly panel that docks into the empty left frame inside Probe Basic's `SETTINGS` tab.
