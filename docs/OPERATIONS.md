# Shop guide to the conversational operations

Here is how each screen works in practice at the machine, along with machining notes on why the toolpaths and power estimates are set up the way they are.

*(The screenshots below were taken on my own machine running the original Spanish labels; in this release all UI strings, tooltips, and G-code comments are in English.)*

## Thread milling (`CONVERSATIONAL > HOLE OPS`)

<p align="center">
  <img src="images/int_thread.png" width="380" alt="Internal thread screen">
  <img src="images/ext_thread.png" width="380" alt="External thread screen">
</p>

Thread milling is easily one of the most useful things you can do on a CNC mill - one single-form cutter can cut right-hand, left-hand, blind-hole, or oddball threads across a range of diameters without risking a snapped tap at the bottom of a part. The catch is that calculating tool-center compensation, radial pass depths, and helical tangential lead-in by hand at the control is tedious.

### Internal threads (`INT. THREAD`)

On the middle column you have a 30-row X/Y coordinate table so you can drill and thread a whole bolt pattern in one program.

If **PRE-DRILL** is set to `YES` in the `DRILL` tab, the program starts with the twist drill (`T.. M6`), peck-drills every coordinate in the table, and then switches to the thread mill. Instead of relying on a canned cycle where chip clearing depends on controller parameters, the generator emits explicit peck moves with full retract to the `APPROACH` R-plane on every peck, rapid re-entry stopping `REENTRY` clearance above the previous bottom, decreasing peck depth (`FIRST PECK`, `REDUCTION`, `MIN PECK`), and an optional bottom dwell. By default, cylindrical drill depth is auto-calculated from your thread length + tip-to-tooth offset + 2 pitches (rounded up to `0.5 mm` / `0.02 in`), accounting for the drill's point angle (`118°` / `135°`) so the full diameter reaches below the thread mill tip. If you type a custom depth, it stays manual until you clear the box.

In the `THREAD` tab you can pick any standard metric coarse/fine thread (`M1.6` to `M64`) or Unified inch thread (`#0` to `2"` UNC/UNF), or select `CUSTOM` for non-standard pitches. Choosing a preset automatically fills nominal diameter, pitch (or TPI in `IN` mode), and the standard tap drill size.

A few practical details worth noting:
- **Climb vs. conventional:** With the spindle running clockwise (`M3`), climb-milling an internal right-hand thread means helixing **from the bottom up** in `G3` (CCW). That's almost always what you want - chips fall below the cutter instead of getting recut, and tool deflection pushes away from the thread root.
- **Radial passes (`EQUAL` vs `DECREASING`):** Just like single-point threading on a lathe, taking constant radial step-downs makes each pass engage a wider V-flank than the previous one. `DECREASING` scales radial steps by $\sqrt{i/n}$ (roughly constant chip cross-section) so the final pass is light, and you can add a zero-DOC `SPRING PASS` if the tool has a long slender neck.
- **Fit adjustment (`DIA. OFFSET`):** Carbides deflect and cutters wear. Instead of lying about the cutter diameter to get a thread gauge or bolt to fit, leave `CUTTER Ø` at the actual measured crest diameter of your tool and tweak `DIA. OFFSET` by `+0.02` or `+0.05 mm` until your go/no-go plug gauge feels right.
- **Mouth chamfer (`CHAMFER`):** If your single-form thread mill has a small flat/cone below the lowest tooth (`TIP-TOOTH > 0`), enabling `CHAMFER` uses the lower 60° flank of the tooth to interpolate a 120° countersink at the top of the hole before retracting.
- **BB catalog button (`USE BB`):** In the `ENDMILL` tab, clicking `USE BB` looks up the thread in the built-in BB (`BK2055` / `BF2055`) single-tooth carbide thread mill table and fills in crest diameter, flute count, and usable neck reach (`REACH`), warning you if your thread depth exceeds the tool's relieved neck length.
- **Tool-center feedrate:** When you enter `FZ` (chip load per tooth), the generator computes the peripheral cutting-edge feedrate and scales it down to the tool-center path radius (`F_center = F_edge * R_center / R_major`) so you don't accidentally feed the tooth tips at 2x or 3x the intended chip load inside a small bore.
- **Lead-in / lead-out (`LEAD FEED %`):** Every radial pass enters and leaves the thread on a tangential arc, but on that arc the cutting edge at the contact point travels on a bigger radius than the tool center (lead arc radius + cutter radius). Feeding the lead arc at the helix feedrate meant the tooth hit the wall at 1.6x to 3x the programmed edge feed, right when it was loading up. The lead arcs now get their own feedrate, referred to the edge at the contact point (`F_lead = F_edge * LEAD% * R_lead / (R_lead + R_cutter)`, 50% by default, set in the `ENDMILL` tab), and the helix feed is restored as soon as the tooth is on the thread. The same rule applies to the chamfer lead arcs.
- **Coarse pitches and the R-plane:** Because the generator runs whole turns starting above `z_bottom` plus the lead arc, on coarse threads (like `M12x1.75` or `M24x3` with the default 2 mm `APPROACH`) the helix start or exit can sit above `Z TOP + APPROACH`. Rather than forcing you to crank `APPROACH` up by hand, the R-plane for the thread mill rises automatically to match that point (noted in the header as `raised: the helix lead starts above Z TOP`), so the cutter never feeds upward from R or rapids downward back to R. Just make sure `SAFETY Z` clears that raised R-plane.
- **Sanity limits:** Peck drilling is capped at 500 pecks and thread length at 1000 turns so a typo in `FIRST PECK`, `MIN PECK`, or `PITCH` throws an immediate error instead of stopping halfway down a hole before the thread mill goes in.

### External threads (`EXT. THREAD`)

Works the same way on a boss or stud centered at `CENTER X` / `CENTER Y`. The cutter rapids to a safe clearance point outside the cylinder OD, feeds down to start height, arcs tangentially into the thread flank, spirals around the boss (`G2` CW going down for climb milling a right-hand thread with `M3`), and arcs tangentially clear before retracting.

The external lead arc is a quarter circle with its radius sized from the thread depth + clearance gap + cutter radius, so the tooth swings in gently instead of turning tight around the crest. Its Z travel matches the angle it actually sweeps around the thread axis (about 1/12 to 1/8 of a pitch for typical sizes), so the tooth follows the thread lead on the way in and out. On internal threads the semicircle from the hole center sweeps a quarter turn around the axis, so the 1/4 pitch it climbs was already right.

---

## Pockets (`CONVERSATIONAL > POCKETS`)

<p align="center">
  <img src="images/rect_pocket.png" width="380" alt="Rectangular pocket screen">
  <img src="images/circ_pocket.png" width="380" alt="Circular pocket screen">
</p>

Both `RECT. POCKET` and `CIRC. POCKET` are always centered at **`X0 Y0`** in your active WCS (`G54`..`G59.3`). When I need a quick bearing pocket or a counterbore slot at the mill, I find it much faster and less error-prone to probe or edge-find the center of the feature as `X0 Y0` than to mentally offset from a corner.

For entry into solid stock, `HELIX` spirals down at the center at your chosen `RAMP ANGLE` (2°-3° works well in steel, 3°-5° in aluminum, minimum 0.5°) using the reduced `ENTRY FEED %`. If a rectangular pocket is too narrow for a helix, it automatically drops back to a zig-zag center `RAMP` along the long axis (or you can choose `PLUNGE` if you already pre-drilled a starter hole).

Once at depth on each Z level, clearing works strictly from the center outward in one consistent direction (`CLIMB` = `G3` CCW inside a pocket) with stepover capped at 70% of cutter diameter so no uncut triangles are left in the corners. If you specify `WALL STOCK` or `FLOOR STOCK`, roughing leaves that material and finishes the floor and full-depth wall at the end (using a tangential arc lead-in/lead-out on the wall, plus an optional `SPRING PASS`).

Going from one roughing loop to the next, the rectangular pocket no longer steps straight out into the wall and turns a 90° corner: the loop stops one stepover short and an S-curve of two tangent quarter arcs carries the cutter onto the next loop, at `ENTRY FEED %`, so it loads up gradually. Circular pockets already spiral out on tangent half-turns. The wall-finish lead arcs also run at `ENTRY FEED %`, referred to the cutting edge at the contact point, because on a lead arc the edge travels on twice the radius of the tool center and would otherwise hit the wall at about 2x the finishing feed. On narrow or short rectangular pockets (`WIDTH` or `LENGTH` under ~2x D), the lead-in radius shrinks automatically so the arc never dips into unfinished wall stock.

To keep half-typed numbers (like `0.001` in `STEP Z` or `0.1` in `CUTTER Ø`) from freezing the UI while calculating preview paths, roughing is limited to 200 Z levels and pockets/stock to 200x cutter diameter. Any corner arc smaller than `0.001` is emitted as a straight `G1` move so LinuxCNC never stops on an `I0.0000 J0.0000` corner.

### Adaptive roughing (`ADAPTIVE`)

Offset loops are fine along straight walls, but in every inside corner of a rectangular pocket the cutter wraps around the corner and the engagement shoots up to almost a full-width slot: 150° to 170° of the cutter in contact, even with a 15% stepover. On a light mill with steppers that's the spot where you hear it, lose steps, or snap a small endmill.

With `ADAPTIVE` set to `YES`, `STEPOVER %` is replaced by `OPT. LOAD %` (radial width of cut as % of D; 10% by default, 8-10% is a good place to start on a small mill, up to about 20% in aluminum on a stiffer one) and the roughing path is built so the engagement stays close to what you'd get on a straight wall at that load:

- Helical entry at one end of the pocket axis.
- A spiral out to a narrow channel. Inside a concave wall the same radial step engages more of the cutter, so the step is reduced near the center and grows as the radius opens up.
- A trochoidal pass along the axis to open that channel. The trailing half of every circle runs through cleared area at 2x feed. The channel width is worked out for each pocket to give the shortest cutting time.
- A stadium-shaped spiral from the channel out to the long walls: every straight and every end cuts at the target load.
- Corner passes that shrink the corner radius down to the finished one. The spans along walls that are already cut are linked at 2x feed. Corner radii never go below 0.15x D on the way down, since tiny arcs only make LinuxCNC slow down. If `CORNER R` is tighter than that, the last pass goes straight into the corner: a round cutter still wraps around a sharp corner there, so that one pass runs at your plain `FZ` feed, without the chip-thinning boost.

Everything is plain `G2`/`G3` arcs and tangent lines in a single cutting direction, so the LinuxCNC planner sees no sharp corners and no thousands of tiny segments. Circular pockets get the same constant-engagement spiral. Because the real adaptive path is too dense to read in the small plan box, the preview sketch draws the exact same stages at 40% load so you can still tell the spiral, channel, stadium, and corner passes apart. If you leave `FLOOR STOCK`, the floor finish level runs plain offset loops at 50% of D and plain `FZ` feed: it's only a few tenths deep, so there's no point running the whole adaptive path again.

Be clear about what adaptive buys you, though. At the same `STEP Z`, a 10% load with the chip-thinning feed removes less than half the material per minute of a 40% stepover, so the pocket takes longer: on a 60 x 40 x 10 mm pocket with a 10 mm cutter, 40% at 2 mm per level takes about 7.4 min of cutting, adaptive at 10% takes about 10 min at 5 mm per level and about 6 min at 10 mm per level. What you get is a steady load with no full-width corners, which is what lets you go deeper without the corners stalling the spindle or making the steppers lose steps. Removal rate (and spindle power) grows in proportion to `STEP Z`: on a small mill start around 0.5x D, go to 1x D in aluminum if the spindle doesn't bog down, and leave 1.5-2x D for a spindle with real power, since that's several times the removal rate of a normal pocket and it adds up fast in steel. You get a warning above 1x D. The roughing feed is raised automatically for radial chip thinning (x1.67 at 10%, x1.4 at 15%) so the actual chip matches your `FZ`, and link moves run at twice that: make sure `MAX_VELOCITY` and `MAX_ACCELERATION` in your `.ini` are values your steppers really hold. Keep in mind LinuxCNC slows arcs down to roughly the square root of acceleration x radius, so on a stepper mill with modest acceleration the small spiral turns next to the entry will run slower than programmed.

Adaptive needs room for its 1.5x D helical entry bore: if the pocket is narrower than 1.5x D plus twice the wall stock, you get an error and have to go back to `ADAPTIVE` = `NO`. On rectangular pockets the adaptive entry sits at one end of the pocket axis, not at the center (the exact X is in the program header), so `PLUNGE` into a pre-drilled center hole is rejected there: use `HELIX`, or `ADAPTIVE` = `NO`. On circular and square pockets the entry is at the center and `PLUNGE` works as usual. The wall finishing pass works exactly the same.

---

## External island contouring (`CONVERSATIONAL > PERIMETER`)

<p align="center">
  <img src="images/rect_contour.png" width="380" alt="Rectangular contour screen">
  <img src="images/circ_contour.png" width="380" alt="Circular contour screen">
</p>

`RECT. CONTOUR` and `CIRC. CONTOUR` are the inverse of the pocket screens: you touch off `X0 Y0` at the center of your raw stock block (`STOCK X` x `STOCK Y`), tell it the finished rectangular or circular boss (`ISLAND`) you want left standing in the middle (with corner radius and rotation angle if rectangular), and it clears away all the surrounding stock down to `DEPTH`.

Because it plunges outside the stock boundary (25% of cutter diameter clear of the stock edge) and steps inward in concentric loops (`G2` CW for outside climb milling), **make sure your stock sticks up above the vise jaws by more than `DEPTH`**.

The loops are joined tangentially, the same as in the pockets: an S-curve between rectangular loops, and a half-turn whose radius shrinks from one circle to the next on circular islands. The wall-finish lead arcs use `ENTRY FEED %` referred to the cutting edge. On the last roughing level, if `WALL STOCK` is non-zero, the cutter stays right next to the island and goes straight into the wall finishing lead-in instead of retracting out to the stock edge and coming back empty.

`ADAPTIVE` is also available here. Offset loops around a convex island are always exactly one stepover apart and the convex corners only lower the engagement, so the loops are already constant-engagement paths: adaptive mode just runs them at `OPT. LOAD %` with the chip-thinning feed, meant for deep `STEP Z` values. The floor finish level, if any, runs at 50% of D and plain `FZ` feed.

---

## Cutting effort estimate (`MATERIAL`)

A stepover or `OPT. LOAD %` figure on its own doesn't tell you how hard the machine is working: that depends on width of cut, `STEP Z`, feed, RPM and material all together, and on a small mill what matters is the worst spot in the program, not the average. So the pocket and contour screens have a `MATERIAL` selector in the `ENDMILL` tab, and the info text below it shows the **peak** load of the operation:

```text
PEAK ~366 W  ·  0.58 NM  ·  MRR 9.9 CM3/MIN
75° ENGAGED IN LAST CORNER PASS
```

That line gives you four things: net cutting power at the tool, spindle torque at your `SPINDLE RPM`, material removal rate (`cm³/min` in `MM`, `in³/min` in `IN`) at that worst moment, and the exact engagement angle and stage of the program where that peak occurs (`helical entry`, `ramp entry`, `plunge entry`, `center slot`, `roughing passes`, `adaptive passes`, `corner passes`, `last corner pass`, or `floor level`). The same two lines go into the `.ngc` header.

### How the calculation works

Instead of taking the nominal stepover at face value, `effort.py` walks the actual toolpath pass by pass against the material left behind by the previous pass:

1. **Real cutter engagement:** Along each loop, the forward half of the cutter is checked every 5° (36 rays) against the exact boundary of the previous pass, entry bore/slot, and stock rectangle (`sd_rrect()`). Straight sides are sampled sparsely in the middle and tightly around the corners, where the cutter wraps into the stock. That is why full-width center slots (`180°` engaged), inside corners on offset loops (`150°-170°` engaged), and the last sharp adaptive corner pass (`~75°` engaged) show up accurately instead of being hidden behind a "10% load" label.
2. **Mean chip thickness and Kienzle model:** From the width across the feed `w` and the engaged arc `phi` (in radians), the removal rate is `Q = w * ap * F` and the mean undeformed chip thickness is `hm = fz * w / (rt * phi)` (floored at `0.005 mm`, since below a few microns the cutting edge rubs rather than shearing cleanly and Kienzle stops being valid). The specific cutting force is `kc = kc1 * hm^-mc`, giving net cutting power `P = Q * kc` and spindle torque `M = P / (2 * pi * RPM / 60)`.
3. **Entry moves:** Helical, ramp, and plunge entries are evaluated by their actual swept volume rate at `ENTRY FEED %` with chip thickness ~ `fz` at 180° engagement. A `PLUNGE` entry or a shallow high-feed `RAMP` can easily be the peak of a light adaptive program, and it will show up right there.

### Built-in material groups

The `MATERIAL` dropdown uses standard Kienzle constants (`kc1` at `h = 1 mm` and exponent `mc`) based on ISCAR material groups:

| `MATERIAL` | Typical alloys | `kc1` (N/mm²) | `mc` |
|---|---|---|---|
| `ALUMINUM` | Wrought, hardenable (6061, 6082, 7075) | 800 | 0.25 |
| `CAST ALUMINUM` | Sand/die-cast silicon aluminum | 700 | 0.25 |
| `BRASS / COPPER` | Free-machining brass, copper | 700 | 0.27 |
| `MILD STEEL` | Low carbon < 0.25% C (S235, 1018) | 1350 | 0.21 |
| `C45 STEEL` | Medium carbon, annealed (C45, 1045) | 1500 | 0.22 |
| `ALLOY STEEL` | Annealed Cr-Mo / alloy (42CrMo4, 4140) | 1775 | 0.24 |
| `STAINLESS` | Austenitic (304, 316) | 2150 | 0.20 |
| `CAST IRON` | Grey iron, ferritic / pearlitic | 1150 | 0.20 |
| `TITANIUM` | Alpha-beta (Ti6Al4V) | 2110 | 0.22 |

### How to read and calibrate it on your machine

Treat the numbers as a **comparative shop estimate (±30%)**:
- It calculates **net power at the cut**, not wall plug watts. Belt/gear losses, VFD/motor efficiency, cutter rake/helix angle, flute wear, and coolant/MQL aren't in the formula.
- **Watch torque (`NM`), not just watts:** A 1.5 kW or 2.2 kW high-speed Chinese spindle has plenty of power at 18,000 rpm, but at 3,000 rpm in steel its available torque drops sharply. If you run a bigger cutter at low RPM, `P` might look modest (`400 W`) while `M` (`1.3 Nm`) stalls the spindle.
- **Keep a baseline from a real cut:** Run a pocket in aluminum or mild steel that you know your machine cuts cleanly without chatter, lost steps, or spindle bogging. Note the peak `W` and `NM` shown on screen for that job, and keep new programs under that baseline for the same spindle speed range.
- **What to adjust if the peak is too high:** Lower `STEP Z` first (power and torque drop linearly with axial depth `ap`), then reduce `OPT. LOAD %` / `STEPOVER %` or `FZ`. Remember that in offset-loop pockets, cutting `STEP Z` in half only halves the corner peak, whereas switching to `ADAPTIVE = YES` often cuts the corner peak in half *at double the `STEP Z`*:

On a 60 x 40 mm pocket, R5 corners, 10 mm 3-flute endmill at 6000 rpm and `FZ` 0.033, 5 mm `STEP Z`, in aluminum:

| Strategy | Peak | Where |
|---|---|---|
| Offset loops, 40% stepover | ~980 W, 1.56 Nm, 28.6 cm³/min | inside corners, 160° engaged |
| Adaptive, 10% load | ~370 W, 0.58 Nm, 9.9 cm³/min | last corner pass, 75° engaged |
| Adaptive, 10% load, R8 corners | ~180 W, 0.29 Nm, 5.0 cm³/min | adaptive passes, 37° engaged |

The offset loops run at around 430 W along the walls, but they hit almost 1 kW every time the cutter wraps around a corner: that's the spot where a small spindle bogs down. With adaptive, the peak is the last corner pass when the corner is tighter than 0.15x D (here the R5 corner with a 10 mm cutter is a sharp corner for the tool center); with a corner radius the cutter can follow, the load stays flat all the way through.

---

## Backlash compensation (`SETTINGS`)

Lets you check, measure, toggle, and save `[JOINT_n] BACKLASH` per axis right from the `SETTINGS` tab with automatic `.ini` backups and a step-by-step dial-indicator guide. See [Backlash compensation details](BACKLASH_COMPENSATION.md) for the full rundown.
