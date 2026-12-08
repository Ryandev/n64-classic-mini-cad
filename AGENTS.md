# Working in `cad/`

Repo-wide rules in [`../AGENTS.md`](../AGENTS.md) apply here. This file covers CadQuery, geometry checks, and mechanical design rules for `cad/`.

## Environment & Gate

All Python commands in `cad/` run inside the `cadquery` micromamba environment via `./run`:

```bash
./run all        # lint + gate + export + export-validate
./run gate       # run all *_check.py rows in parallel (cached by recorded file reads)
./run selftest   # plant geometry mutations and prove ./run gate fails on each
./run lint       # ruff check + ruff format --check + AST structural lint
./run export     # write STEP/SVG files into export/
./run bom        # regenerate notes/BOM_COMPLETE.md
```

Also re-run `../frontend/run check` from the repo root before finishing so repo-wide `typos`, `shellcheck`, `detect-secrets`, and `test_docs.py` pass.

## Directory Layout

- `PROJECT.md`: coordinate frame (`+X` right, `+Y` rear, `+Z` up) and `REQ-01..REQ-12`.
- `notes/`:
  - [`notes/DESIGN_RULES.md`](notes/DESIGN_RULES.md): datums, fits, FDM/laser process rules (`G1..G13`), model discipline, and check-writing rules.
  - [`notes/TOLERANCES.md`](notes/TOLERANCES.md): process figures, fit classes, and the **Joint Register**.
  - [`notes/MANUFACTURING.md`](notes/MANUFACTURING.md): printer settings, heat-set insert specs, and post-processing.
  - [`notes/TROUBLESHOOTING.md`](notes/TROUBLESHOOTING.md): OCCT/CadQuery pitfalls and fixes.
- `lib/`:
  - `lib/assembly/datum.py` & `lib/assembly/datum_check.py`: master dimensions, coordinate transforms, and envelope/fitment gate checks.
  - `lib/component/`: bought hardware reference envelopes (`radxa_x4.py`).
  - `lib/part/`: individual parametric parts exposing `PROCESS = "fdm" | "laser"`, `MANUFACTURE = "fdm" | "laser"`, and `get_shape() -> cq.Shape`.
  - `lib/subassembly/`: multi-part mechanisms (`<name>_mech.py` + `<name>_check.py`). Every `*_mech.py` that exposes `get_shape()` **must** have a matching `*_check.py` exposing `check_all()`, enforced by `lib/testing/lint_subassembly.py`.
  - `lib/process/`: how a part is made, between the nominal design and slicing (owner, 2026-11-15).
    The design stays at true size, fits drawn as the finished gap; a process adds its own
    allowances at print time, so a part can change process without changing its geometry.
    Holds the FDM rules (`printable.py`: layer overhang, walls, footprint), print-test coupons
    (`coupons.py`), orientation study, and the record of real prints (`print_outcome_check.py`,
    `fixtures/`). Process profiles and their per-profile gates go here.
  - `lib/slicing/`: turning parts into print files. `bambu.py` (`./run slice`) slices one
    profile's parts with its compensation and refuses a file that doesn't carry it
    (`slice_check.py`); `plate.py` packs the full plate. Resin slicing goes here when it comes.
  - `lib/gate.py` & `lib/gate_selftest.py`: parallel cached gate runner and mutation self-tester.
  - `lib/min_wall.py`, `lib/standoffs.py`, `lib/cad_lint.py`, `lib/bom.py`: shared geometry checks and helpers.

## Rules

1. **Units:** Millimetres (`mm`) everywhere. Angles carry a `_DEG` suffix.
2. **No string selectors on curved/boolean geometry:** Select faces/edges by measured coordinates instead of `.faces(">Z")` string selectors in `lib/part/` (enforced by `lib/testing/lint_structure.py`).
3. **One feature holds an axis:** Every mating pair in [`notes/TOLERANCES.md`](notes/TOLERANCES.md) names one datum per axis; every other feature on that axis clears the tolerance stack.
4. **Never treat a bounding box as a surface:** Check interference by boolean common volume (`BRepAlgoAPI_Common`) or `BRepExtrema_DistShapeShape` / point classification (`BRepClass3d_SolidClassifier`), not bounding-box arithmetic.
5. **Write the failing row first, and red-confirm it:** Add a mutation case in `lib/gate_selftest.py` for every new check module.
6. **Fix the cause, not the side effect (owner, 2026-11-16).** When a feature needs a second
  feature to make up for a problem it creates, redesign or remove the first; don't add the patch.
  Before adding anything, ask "what is this making up for?" and if the answer is another of our
  features, change that one. And prefer the standard solution for a common job (joining two
  halves, locating a part, holding a screw) unless there is a written reason not to. Example: the
  shell's lip groove left its bottom edge 1 mm wide, so an inner rim was added as a printing
  foot; the groove then left the rim hanging on a 0.2 mm, later 1.2 mm, seam, and it broke off on
  two coupon plates. The standard joint (shell wall on tub wall, a small lip inside) needs
  neither. Same pattern: the printed switch V-pin needed support, then blocked the switch from
  going in; two screws were the plain answer.

## Lessons (cooling, 2026-11-11)

- **A sampled grid misses thin parts; a boolean doesn't.** A 1 mm occupancy grid placed the fan
  clear of everything; the boolean `G13_COOL` row then found it inside the USB retainer bridge.
  Use grids to search, booleans to decide.
- **A clash bounding box is not geometry.** The duct was designed around "tub structure up to
  Z 11.6" read off an intersection's bounding box; point classification showed the corner was
  empty, and the plenum leaked there. Classify points or measure volumes (rule 4).
- **Airflow parts need a seal check, not just a clash check.** Three leaks (a fan bore cutting the
  plenum's front wall, an open seat strip, a screw-head relief) passed every fit row. `COOL_SEAL`
  floods air through a voxel grid and traces the route of any leak; it found all of them.
- **A check's modelling shortcut is a blind spot; check the shortcut too.** `COOL_SEAL` treats the
  fan as a solid wall, so it never asked where the fan blows. 13 % of the bore overhung the
  plenum's front wall onto open case air, a bypass the thermal model (all flow through the pins)
  couldn't see; the owner spotted it in FreeCAD. `COOL_FAN` now requires every voxel under the
  bore to be wall or flooded plenum (red-confirmed on the old duct: 56 mm2 open).
  The fix made the old `COOL_SEAL` selftest mutation (a slot through the front wall) harmless,
  since that wall now opens into the pocket: the selftest flagged it as uncaught. A planted defect
  must stay a defect after a design change; it now removes the pocket floor instead.

## Lessons (Radxa reference, C10, 2026-11-12)

- **A reference model is built by a script, never by hand.** `lib/step/radxa_x4.step` had been
  assembled by hand: connectors picked by index, an invented HDMI shield, a USB-C socket with a
  corner cut away "to clear the standoff". Every clearance row graded the case against a board
  edited to pass. `./run radxa-ref` now builds it from Radxa's download (SHA-256 pinned), whole,
  moved only onto the datum's hole pattern; `RADXA_REF` holds it to Radxa's 363 solids. On the
  real board the duct, the upper shell and a Radxa standoff all touched parts the edited model
  lacked (G13_COOL, G13_FULL, G13_CLEAR); each got a relief, and the standoffs a Ø6.4 top step.
- **A boolean that never finishes is a failing check, not a slow one.** The variant manifest cut
  the whole 363-solid board in one boolean: 887 s, then "Null TopoDS_Shape". Unchanged solids are
  now matched by geometry and only the changed ones are cut (147 s). Matching by identity
  (`isSame`) silently matched nothing: the base and variant each import the STEP.
- **One number, one meaning.** A deviation's `volume_mm3` is what the manifest measures removed
  (a header less its pins inside the PCB). Reusing it to *find* the header solid broke both; the
  header is now the dominant solid in its box, and an ambiguous box fails loud.

## Lessons (port doors, C1, 2026-11-12)

- **A moving part's check must move everything attached to it, through the whole arc.** J05 swung
  the bare doors at 30 and 80 deg and passed; the glued port bezels, which stand 2.47 mm proud of
  the hinge, hit the sill from 13 deg. J05 now swings doors + bezels every 5 deg to 90 deg and
  requires 0.3 mm clear when open flat (red-confirmed: 48.9 mm3 with the old hinge).
- **The owner's idea beat the agent's options.** Asked to fix it, the agent offered a sill notch,
  an external hinge or trimmed bezels, and argued a lower hinge couldn't help (it only looked at
  how far the bezel drops below the pin, not that the case front is ~1 mm ahead of it). The owner's
  lower hinge with a taller door clears with no visible change. Model a suggestion before arguing.

## Running the heavy checks (the owner's laptop)

- `./run gate` takes ~5–10 min at full load; `N64_GATE_JOBS=2 ./run gate` caps the workers.
- `./run selftest` reruns a 3–6 min check per mutation (hours in all): after a change, run the
  mutations for the rows it touched with `./run selftest --only ROW [ROW...]`.
- Run heavy jobs one at a time, say when each starts and ends, and leave nothing running.
- Never `pkill -f NAME` from a shell whose own command line contains NAME: it kills itself.

## Lessons (switch actuation, C3, 2026-11-12)

- **A mechanism check must move the real parts.** `OMRON_ACT` multiplied constants (a 0.72 lever
  ratio, a 3.2 mm preload) and passed while the button's flat underside actually met the lever's
  raised tip, 1:1 and 4 mm off-centre, so a nominal switch never clicked. It now lowers each real
  button onto the real lever and reads off where the tip sits (red-confirmed: the old 1.9 mm
  travel fails).
- **Check the agent's arithmetic before the owner decides on it.** The agent told the owner the
  ridge would keep every switch within Omron's guaranteed overtravel; it can't, because the OP
  spread (1.6 mm) exceeds OT (1.2 mm) whatever the ratio. Corrected before building.

## Lessons (self-graded rows, C8, 2026-11-13)

- **A planted defect must change the geometry the row measures.** Two C8 mutations proved
  nothing: one changed `LED_SHAFT_D`, which no part uses (it only fed the old constant-based J07),
  and one swapped the button X datums, which crashed the part builds instead of making a wrong
  console. Mutate something a part is built from, and confirm the row (not the build) fails.
- **Measuring finds what constants hide.** On the solids: the light pipe's tightest gap is
  0.06 mm (the datum claimed 0.10), the RJ45 jack is 1.7 mm from the wall (constants said 3.0),
  and the M3x12 corner screws engaged only 2.8 mm of their insert (now M3x14, J01_SCREW).

## Lessons (published pictures, 2026-11-14)

- On the owner's machine `cad/local/` holds the owner's own plaque lettering, and every local build
  engraves it. A README re-render from a local export came out with the private lettering on
  the plaque; it was caught by looking before committing. Anything rendered for the published
  repo is built with **`N64_PUBLIC=1`**, which forces the public CLASSIC lettering
  (`part/shared/n64_text._local_glyphs`). CI never has `cad/local/`, so released files are
  public by construction. Look at every picture before committing it.

## Lessons (front carrier bosses, 2026-11-19)

- **A seat probe must reach as deep as the part it seats.** The front carrier floor bosses had a
  `3.20 mm` blind bore (`Z = 1.60 .. 4.80 mm`) for a `4.00 mm` Ruthex `RX-M2.5x4.0` insert, but
  `J02_SEAT` only probed `1.5 mm` deep, so it passed. Cutting the bore down to `Z = 0.70 mm` then
  left a `0.70 mm` floor under it, below the `0.80 mm` minimum, which `NECK lower_tub` caught. Now
  `FRONT_SUBASM_BOSS_TOP_Z = 5.00 mm` and `FRONT_SUBASM_BOSS_BORE_Z0 = 0.85 mm` (a `4.15 mm` bore
  over a `0.85 mm` floor), and `J02_SEAT` probes `4.0 mm` deep and checks the `M2.5 x 6` screw
  tip's clearance, red-confirmed in `gate_selftest.py`.

## Lessons (FEM, 2026-12-07)

- **A check outside the gate rots unseen.** `./run fem` crashed from 2026-11-19 to 2026-12-07:
  Gmsh's default surface mesher crossed its own mesh on the new `lower_tub`, and it raised before
  printing any case. So nobody saw that the 2026-11-17 oblong pole (`SLEEVE_CLEAR` 0.15 mm) flexes
  0.36 mm under LC1's sideways load. It has been in the gate since 2026-12-08
  (`lib/assembly/fem_lc*_check.py`, one check per load case).
- **A support is what holds the part now, not when the model was written.** LC1 held the
  bracket's front face rigidly as a glue joint; since `2ee2255` the bracket is screwed with no
  glue, and that face only stops it moving forward. Read a load case's supports against
  `notes/MANUFACTURING.md` when the assembly changes (`y_stop_pred` holds a face in Y only).
- **Compare two meshes over the same region.** The stress was judged clear of `2 x clmax` round
  the loads and supports, so the finer mesh's zone was smaller and took in the corner spikes
  beside LC1's pressed stop: a 20 % "non-convergence" that was really a different sample. Both
  meshes now use the coarse mesh's zone (`clear_mm`); LC1 changes 4 %. Before blaming the part's
  geometry for a mesh change, map where the top 1 % sits on each mesh.
- **A load is what the user can actually apply.** LC1 put 15 N sideways on the guide pole, but
  the shell's channel guides the button: a press tilted 10 deg leaves the pole only its share
  (`pole_share`, about half of the sideways part). Derive a load from how the part is driven.

## Lessons (button guide and door hinge, 2026-11-17)

- **Sweep a proposed fix on the real parts before recommending it.** The review said moving the
  door pivot to its outer bottom edge would remove the lowered sill and swing chamfers. A sweep
  of the real door and bezels showed the drop is set by the bezels standing proud of the door,
  and a steel pin needed it 1.5 mm deeper, not removed. The owner had already approved the
  wrong version. Probe first, then propose.
- **A probe started on a face's edge measures the next face, not the wall.** The wall row took
  each face's UV midpoint: on a hinge knuckle's ring end it landed on the bore's edge, and on a
  louver slat's side under the dome 0.06 mm below the top, so both read as thin; on a plain
  ring it landed in the hole and the face was skipped. It now starts inside the face
  (`_point_inside_face`) and re-probes from the point furthest from its edges before calling a
  wall thin. `WALL_RULE` rows red-confirm all three shapes.
- **One button guide is not enough, two far apart are.** The chimney alone let the plate 4
  buttons tip 4.8 deg; a sleeve 3.5 mm below on the bracket's pole holds them to 2.2.
  `BTN_TILT` searches every pivot height, because the worst tilt moved from 27 to 23 mm.

## Lessons (coupon plate 3, 2026-11-15)

- **A feature can hang on a joint no row measured.** The shell's inner rim was joined to the
  wall by one 0.2 mm layer above the lip groove and came off both shell coupons.
  `process/neck_check.py` (`printable.check_necks`) slices every printed part across X and Y
  and fails where a shrunk slice splits: a piece hanging on less than the 0.8 mm minimum wall.
  A 2D slice can show a wall joined along its length as hanging; such a spot is accepted by
  name with the reason, never by loosening the check.
- **Fixing one weak joint made three more.** Raising the hollow above the rim left a 0.4 mm
  skin across the whole shell and pushed the front corners' hollow into their domed tops (a
  0.7 mm wall); the two-layer counterbore bridge's slot corners cut the boss wall to 0.69 mm.
  The neck check found all three before anything was printed. Re-run it after every fix.
- **GEOS can segfault on a raw traced section** (near-duplicate points from following curves).
  Sections are snapped to a 0.001 mm grid before any buffer.

## Lessons (coupon plate 2, 2026-11-15)

- **A part that clears in place can still have no way in.** The switch sat on a horizontal pin
  with its legs down in the tower's slots: in place nothing clashed (G13), but it could only
  slide along the pin, and its legs hit the slot wall after 1 mm. Only the printed coupon showed
  it. `OMRON_INSTALL` now drops each switch in from above and fails on any contact on the way;
  the pin became a second screw.
- **A real-print record checks what was printed, not today's CAD.** The plate-1 outcome rows
  rebuilt each piece from the current design; removing the switch pin would have made the
  failed tower "pass". They now load the STLs the slicer was given
  (`process/fixtures/coupon_plate1/`).

## Lessons (coupon plate 1, 2026-11-14)

- **Four of seven coupons failed on the printer; the overhang row had passed them all, and they
  were sliced with no supports on its word.** The row took one normal per face (a cylinder's
  underside read as level, so the bracket peg and the switch V-pin showed nothing overhanging)
  and called any face under 10 mm a bridge without asking what held it (the shell skin, cut out
  of its walls, was 100+ narrow faces). It now slices each part in 0.2 mm layers and fails what
  a layer prints onto air unless it bridges in some direction, is within half a line of a hold,
  or sits in the first 1.0 mm (`printable.check_overhang`). `process/print_outcome_check.py` holds it to the real print:
  each piece's check verdict must match what the printer did.
- **When a part needs support, it is PETG with a PLA interface from the external spool, never
  "no supports".** The owner had said so repeatedly (notes/PRINTING.md, from GBA). Slice nothing
  with supports off unless the overhang row passes it, coupons included: a crop loses the walls
  that held the part up.
- **Every limit in the row names the print that set it, and that print was checked.** A 1.35 mm
  "ledge" allowance was written citing the button's flange stepping out from its shaft; the
  button prints flange-first and has no such step. It was removed before commit. Look at the
  geometry before quoting it as evidence.
- **A check that compares against its own input can't see what both left out.** The slicing
  plane was built (xlen, ylen) and came out with its sides swapped, so every section of the
  130 mm tub and shell stopped at +-55 mm, and the exact-area check agreed because it measured
  the same clipped faces. It surfaced as four "counterbores breaking out of the wall" that a
  FreeCAD section showed were enclosed. Sections now raise if they reach the plane's edge, and
  a 130 mm bar with a pin at its end (`PRINT_RULE`) red-confirms it.
- **A traced section is checked against OpenCASCADE's exact area.** The first version rebuilt
  loops from loose edges, filled the shell's holes and reported 32,000 mm^2 of support for 8,200.
