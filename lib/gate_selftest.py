"""Proves `lib/gate.py` can FAIL (`./run selftest`).

For each check module in `lib/assembly/` and `lib/subassembly/`:
  1. Builds a temporary symlink farm (`N64_CAD_LIB_DIR`) mirroring `lib/`.
  2. Replaces one target module with a mutated copy containing a real geometric
     or datum defect.
  3. Runs `lib/gate.py` against that farm and asserts the gate exits non-zero
     and prints `FAIL` on the expected row.
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, "gate.py")

# (check_filter, target_relpath, old_snippet, new_snippet, expected_failed_row_prefix)
MUTATIONS = [
    # C8: every row that measures the solids has a planted defect it must catch
    (
        "cooling_check",
        "part/cooling_duct.py",
        "HS_STOP_GAP = 0.3",
        "HS_STOP_GAP = 2.0",
        "HS_STOP",
    ),
    # Paint: the door drawn at its bare working fit, with nothing allowed for the paint
    (
        "top_controls_check",
        "assembly/datum.py",
        "FRONT_COVER_CLEAR = FRONT_COVER_FIT + 2.0 * PAINT_T",
        "FRONT_COVER_CLEAR = FRONT_COVER_FIT",
        "PAINT_FIT",
    ),
    # The FEM's stop-flex limit reads this; the row must notice it drifting from the solids
    (
        "top_controls_check",
        "assembly/datum.py",
        "OMRON_TIP_AT_STOP = 7.82",
        "OMRON_TIP_AT_STOP = 7.60",
        "OMRON_ACT",
    ),
    # The glued-in duct floor: drawn too big for its frame, and a ledge it never reaches
    (
        "cooling_check",
        "part/cooling_duct.py",
        "FLOOR_GAP = 0.15",
        "FLOOR_GAP = -0.2",
        "G13_COOL",
    ),
    (
        "cooling_check",
        "part/cooling_duct.py",
        "FLOOR_GAP = 0.15",
        "FLOOR_GAP = 0.02",
        "FLOOR_SEAT",
    ),
    (
        "cooling_check",
        "part/cooling_duct.py",
        "z_ledge = (Z_PLATE1, Z_PLATE1 + LEDGE_T)",
        "z_ledge = (Z_PLATE1 + 0.3, Z_PLATE1 + 0.3 + LEDGE_T)",
        "FLOOR_SEAT",
    ),
    # C9: the floor floating 0.45 mm over a corner foot, the way the original underside was drawn
    (
        "radxa_mount_check",
        "part/lower_tub.py",
        "upper_body = C.n64_plan_prism(z0=0.0, height=D.SPLIT_Z, inset=0.0)",
        "upper_body = C.n64_plan_prism(z0=0.45, height=D.SPLIT_Z - 0.45, inset=0.0).fuse("
        "cq.Solid.makeCylinder(10.6, 0.5, cq.Vector(-D.FRONT_POD_X, D.FRONT_POD_Y, 0.0)))",
        "lower_tub:overhang",
    ),
    # The overhang check against the real print (coupon plate 1, 2026-11-14): let a cantilever
    # reach a whole bracket-peg out and the V-pin that failed on the bed reads as printable...
    (
        "print_outcome_check",
        "process/printable.py",
        "LINE_W_MM = 0.42",
        "LINE_W_MM = 20.0",
        "PRINT_OUTCOME 2_switch_tower_tub_tower",
    ),
    # ...and refuse every bridge: a window in a wall needs support...
    (
        "print_outcome_check",
        "process/printable.py",
        "    if any(_bridges(region, held, max_bridge, a) for a in BRIDGE_ANGLES):",
        "    if False:",
        "PRINT_RULE a 6 mm window",
    ),
    # ...and let a line end in air: a pin held at one end bridges.
    (
        "print_outcome_check",
        "process/printable.py",
        "            if any(h.distance(e) > ANCHOR_REACH_MM for e in ends):",
        "            if all(h.distance(e) > ANCHOR_REACH_MM for e in ends):",
        "PRINT_RULE a sideways pin",
    ),
    # ...and the bed limit both ways: none, and the lever pocket that printed clean fails;
    # 2 mm, and the button cap that failed 1.3 mm up passes.
    (
        "print_outcome_check",
        "process/printable.py",
        "BED_CATCH_MM = 1.0",
        "BED_CATCH_MM = 0.0",
        "PRINT_OUTCOME 1_button_chimney_power_button",
    ),
    (
        "print_outcome_check",
        "process/printable.py",
        "BED_CATCH_MM = 1.0",
        "BED_CATCH_MM = 2.0",
        "PRINT_OUTCOME 1_button_chimney_power_button_on_side",
    ),
    # ...and the slicing plane sized as it first was: the outer ends of a long part go unsliced.
    (
        "print_outcome_check",
        "process/printable.py",
        "    side = 2.0 * max(bb.xlen, bb.ylen) + 20.0",
        "    side = bb.ylen + 10.0",
        "PRINT_RULE a pin 60 mm along",
    ),
    # Manufacturing profiles (2026-11-15): a made part that names no profile...
    (
        "profile_check",
        "part/power_slider.py",
        'PROFILE = "fdm_petg_x2d"  # process/profiles.py: allowances added at print time',
        "PROFILE = None",
        "PROFILE part/power_slider",
    ),
    # ...and one moved to resin before a resin print has been measured.
    (
        "profile_check",
        "part/power_slider.py",
        'PROCESS = "fdm"\nMANUFACTURE = "fdm"\nPROFILE = "fdm_petg_x2d"',
        'PROCESS = "resin"\nMANUFACTURE = "resin"\nPROFILE = "resin_mars"',
        "PROFILE part/power_slider",
    ),
    # Slicing stage: a profile's hole allowance left out of the slice...
    (
        "slice_check",
        "slicing/bambu.py",
        '"xy_hole_compensation": f"{profile.hole_shrink:.2f}",',
        '"xy_hole_compensation": "0",',
        "SLICE_REFUSES coupon plate 3",
    ),
    # ...and a sliced file whose settings are never compared.
    (
        "slice_check",
        "slicing/bambu.py",
        '            problems.append(f"{key} = {got!r}, want {want!r}")',
        "            pass",
        "SLICE_REFUSES coupon plate 3",
    ),
    # Weak joints (coupon plate 3): the tub's lip stood on a ledge only one layer deep...
    (
        "neck_check",
        "part/lower_tub.py",
        "    z_ledge = D.SPLIT_Z - D.LIP_LEDGE_DROP",
        "    z_ledge = D.SPLIT_Z - 0.2",
        "NECK lower_tub",
    ),
    # ...and the counterbore bridge's slot corners back in the boss wall.
    (
        "neck_check",
        "part/lower_tub.py",
        ").intersect(cq.Solid.makeCylinder(D.M3_CBORE_D / 2.0, layer, cq.Vector(0, 0, z_roof)))",
        ")",
        "NECK lower_tub",
    ),
    # A part that needs more support than it declares
    (
        "top_controls_check",
        "variant/upper_shell.py",
        "SUPPORT_MM2 = 9010.0",
        "SUPPORT_MM2 = 8000.0",
        "upper_shell:overhang",
    ),
    # The sleeve loose on its pole: the button rocks again
    (
        "top_controls_check",
        "assembly/datum.py",
        "SLEEVE_ID = BUTTON_POLE_D + 2.0 * SLEEVE_CLEAR",
        "SLEEVE_ID = 4.0",
        "BTN_TILT",
    ),
    # The sleeve too tight to cover the pole being off the chimney's axis: the guides fight
    (
        "top_controls_check",
        "assembly/datum.py",
        "SLEEVE_CLEAR = 0.15",
        "SLEEVE_CLEAR = 0.01",
        "BTN_STACK",
    ),
    # A round guide pole instead of the oblong stadium pole: button rotates about Z with shell off
    (
        "top_controls_check",
        "assembly/datum.py",
        "BUTTON_POLE_LEN_Y = 4.20",
        "BUTTON_POLE_LEN_Y = 2.80",
        "BTN_TILT",
    ),
    # The bracket's stop out of reach of the sleeve
    (
        "top_controls_check",
        "assembly/datum.py",
        "SLEEVE_STOP_Z = SLEEVE_Z0 - RESET_STROKE_Z",
        "SLEEVE_STOP_Z = SLEEVE_Z0 - RESET_STROKE_Z - 0.3",
        "BTN_STOP",
    ),
    # D4: the spindle torus (R2 > R1) that once made a dimpled front-pod dome
    (
        "top_controls_check",
        "variant/upper_shell.py",
        "    return base.cut(*cuts)\n",
        "    return base.cut(*cuts).fuse(cq.Solid.makeTorus(6.0, 6.5, cq.Vector(0, 10, 24)))\n",
        "upper_shell:manifold",
    ),
    (
        "console_check",
        "assembly/datum.py",
        "CORNER_SCREW_L = 14.0",
        "CORNER_SCREW_L = 12.0",
        "J01_SCREW",
    ),
    (
        "datum_check",
        "assembly/datum.py",
        "RADXA_X_CENTRE = -5.5",
        "RADXA_X_CENTRE = -6.5",
        "RADXA_FIT",
    ),
    (
        "radxa_mount_check",
        "assembly/datum.py",
        "RADXA_STANDOFF_H = 6.6",
        "RADXA_STANDOFF_H = 6.0",
        "M2_CLEAR",
    ),
    (
        "console_check",
        "assembly/datum.py",
        "RADXA_STANDOFF_H = 6.6",
        "RADXA_STANDOFF_H = 9.6",
        "G13_FULL",
    ),
    (
        "top_controls_check",
        "assembly/datum.py",
        "RESET_FLANGE_W = 11.0",
        "RESET_FLANGE_W = 14.0",
        "G13_TOP",
    ),
    (
        "top_controls_check",
        "part/reset_button.py",
        "        D.RESET_SHAFT_W,\n",
        "        D.RESET_SHAFT_W + 0.6,\n",
        "J04_RESET",
    ),
    (
        "top_controls_check",
        "part/front_bezel.py",
        "y0=D.BEZEL_Y0,",
        "y0=D.BEZEL_Y0 + 1.5,",
        "J06_BEZEL",
    ),
    (
        "front_panel_check",
        "part/led_light_pipe.py",
        "width_x=D.LED_FLANGE_W,",
        "width_x=D.LED_FLANGE_W + 0.6,",
        "J07_PIPE",
    ),
    (
        "front_panel_check",
        "part/front_port_cover.py",
        "t = D.FRONT_COVER_T - 0.2",
        "t = D.FRONT_COVER_T + 0.6",
        "G13_FRONT",
    ),
    (
        "datum_check",
        "subassembly/front_panel_mech.py",
        "    cx = 47.00",
        "    cx = 36.50",
        "REAR_IO",
    ),
    (
        "datum_check",
        "assembly/datum.py",
        "SCALE = 0.50",
        "SCALE = 0.65",
        "SCALE",
    ),
    (
        "datum_check",
        "subassembly/front_panel_mech.py",
        "    return cq.Compound.makeCompound(covers())\n",
        '    return cq.Compound.makeCompound(covers()).mirror("XZ")\n',
        "HANDED",
    ),
    (
        "radxa_mount_check",
        "assembly/datum.py",
        "RADXA_STANDOFF_H = 6.6",
        "RADXA_STANDOFF_H = 2.0",
        "G13_CLEAR",
    ),
    (
        "radxa_mount_check",
        "variant/lower_tub.py",
        "bore_dia=D.INSERT_M25_BORE_D,",
        "bore_dia=0.01,",
        "J02_SEAT",
    ),
    (
        "radxa_mount_check",
        "variant/lower_tub.py",
        '"volume_mm3": 107.37,',
        '"volume_mm3": 999.00,',
        "VARIANT   lower_tub.rear_usbc_cutout",
    ),
    (
        "top_controls_check",
        "variant/upper_shell.py",
        '"volume_mm3": 52.45,',
        '"volume_mm3": 999.00,',
        "VARIANT   upper_shell.rear_dome_exhaust_l",
    ),
    (
        "top_controls_check",
        "part/upper_shell.py",
        "T.memory_expansion_prisms(z0=25.0, height=10.0)",
        "T.memory_expansion_prisms(z0=35.0, height=1.0)",
        "DOME_TOP",
    ),
    (
        "top_controls_check",
        "assembly/datum.py",
        "CARTRIDGE_FLAP_CLEAR = CARTRIDGE_FLAP_FIT + 2.0 * PAINT_T",
        "CARTRIDGE_FLAP_CLEAR = 0.01",
        "J09_FLAPS",
    ),
    (
        "top_controls_check",
        "part/upper_shell.py",
        "22.10,",
        "27.20,",
        "J03_SLIDE",
    ),
    (
        "top_controls_check",
        "assembly/datum.py",
        "OMRON_SCREW_L = 10.0",
        "OMRON_SCREW_L = 12.0",
        "OMRON_SCREW",
    ),
    # The tower hole drawn as the old Ø3.4 clearance: the switch is no longer held without play.
    (
        "top_controls_check",
        "assembly/datum.py",
        "OMRON_SCREW_CLEAR_D = 2.6",
        "OMRON_SCREW_CLEAR_D = 3.4",
        "OMRON_SCREW",
    ),
    # Coupon plate 2: something in the switch's way down. The stop post pushed 2 mm forward over
    # the switch: it can't be dropped in.
    (
        "top_controls_check",
        "part/front_io_carrier_l.py",
        "            cq.Vector(cx - 2.50, -20.80, 17.50),",
        "            cq.Vector(cx - 2.50, -22.80, 17.50),",
        "OMRON_INSTALL",
    ),
    (
        "top_controls_check",
        "assembly/datum.py",
        "BUTTON_UNDERSIDE_Z = RESET_Z0 - 0.33",
        "BUTTON_UNDERSIDE_Z = RESET_Z0 - 0.60",
        "OMRON_ACT",
    ),
    (
        "top_controls_check",
        "assembly/datum.py",
        "RESET_STROKE_Z = 2.10",
        "RESET_STROKE_Z = 1.90",
        "OMRON_ACT",
    ),
    (
        "front_panel_check",
        "assembly/datum.py",
        "FRONT_COVER_CLEAR = FRONT_COVER_FIT + 2.0 * PAINT_T",
        "FRONT_COVER_CLEAR = 0.01",
        "J05_COVER",
    ),
    (
        "front_panel_check",
        "assembly/datum.py",
        "FRONT_BAY_DROP = 2.5 + 1.5",
        "FRONT_BAY_DROP = 2.5 + 0.0",
        "J05_COVER",
    ),
    # The strip beside the door's outer end left at the curved front: 0.13 mm over the pin
    (
        "front_panel_check",
        "assembly/datum.py",
        "HINGE_BARREL_R = 1.65",
        "HINGE_BARREL_R = 1.10",
        "HINGE_PINS",
    ),
    (
        "radxa_mount_check",
        "assembly/datum.py",
        "FRONT_SUBASM_BOSS_BORE_Z0 = 0.85",
        "FRONT_SUBASM_BOSS_BORE_Z0 = 1.60",
        "J02_SEAT",
    ),
    (
        "front_panel_check",
        "part/front_io_carrier_l.py",
        "cq.Vector(side_sign * 25.00 - 7.0, -11.65, 0.0)",
        "cq.Vector(side_sign * 25.00 - 7.0, -5.00, 0.0)",
        "SUBASM_CLEAR",
    ),
    (
        "front_panel_check",
        "assembly/datum.py",
        # the pocket is drawn from the boss plus the fit, so grow the boss alone and nothing is
        # wrong: plant the defect in the pocket (no room left for paint or glue)
        "PORT_POCKET_D = PORT_INSERT_BOSS_D + 2.0 * (PORT_POCKET_FIT + 2.0 * PAINT_T)",
        "PORT_POCKET_D = PORT_INSERT_BOSS_D + 0.04",
        "J08_PORT",
    ),
    (
        "radxa_mount_check",
        "assembly/datum.py",
        "RADXA_STANDOFF_TOP_D, RADXA_STANDOFF_TOP_H = 6.4, 1.0",
        "RADXA_STANDOFF_TOP_D, RADXA_STANDOFF_TOP_H = 7.0, 1.0",
        "G13_CLEAR",
    ),
    (
        "radxa_mount_check",
        "step/build_radxa_x4.py",
        "SOLIDS = 363",
        "SOLIDS = 357",
        "RADXA_REF",
    ),
    (
        "radxa_mount_check",
        "variant/radxa_x4.py",
        '"volume_mm3": 2445.58,',
        '"volume_mm3": 9999.00,',
        "VARIANT   radxa_x4.usb3_dual_stack",
    ),
    (
        "console_check",
        "assembly/datum.py",
        "WAIST_HALF_W = 60.00",
        "WAIST_HALF_W = 64.50",
        "SH_OUTSIDE",
    ),
    (
        "console_check",
        "assembly/datum.py",
        "LIP_IN0 = SHELL_WALL_T + LIP_CLEAR  #",
        "LIP_IN0 = SHELL_WALL_T + 0.5  #",
        "J01_SPLIT",
    ),
    (
        "radxa_mount_check",
        "part/usb_retainer_bracket.py",
        "BRIDGE_Z0 = 16.85",
        "BRIDGE_Z0 = 18.00",
        "USB_LOCK",
    ),
    (
        "radxa_mount_check",
        "assembly/datum.py",
        "USB_SOLDER_BAY_W = 8.40",
        "USB_SOLDER_BAY_W = 1.00",
        "USB_WIRING",
    ),
    (
        "radxa_mount_check",
        "variant/lower_tub.py",
        "12.80, 6.80, 48.40, 3.60",
        "9.60, 3.70, 48.40, 3.60",
        "REAR_PLUGS",
    ),
    (
        "top_controls_check",
        "part/shared/n64_text.py",
        "PLAQUE_FONT_SIZE = 2.6",
        "PLAQUE_FONT_SIZE = 4.0",
        "PLAQUE",
    ),
    # Cooling (REQ-04): a vent that stops being a vent, a fan that drops into the retainer
    # bridge, a weaker fan, and a cover that no longer clamps the heat sink.
    (
        "cooling_check",
        "variant/upper_shell.py",
        "for x0, y0, x1, y1 in C.TOP_LOUVER_BOXES_50:",
        "for x0, y0, x1, y1 in C.TOP_LOUVER_BOXES_50[:3]:",
        "COOL_VENT",
    ),
    (
        "cooling_check",
        "assembly/datum.py",
        "FAN_Z0 = 18.6",
        "FAN_Z0 = 16.0",
        "G13_COOL",
    ),
    (
        "cooling_check",
        "component/sunon_mf30060v2.py",
        "P_MAX_PA = 0.110 * INH2O_PA",
        "P_MAX_PA = 0.030 * INH2O_PA",
        "THERMAL",
    ),
    (
        "cooling_check",
        "part/cooling_duct.py",
        "Z_COVER0 = D.HS_Z1  # cover rests on the pin tips",
        "Z_COVER0 = D.HS_Z1 + 0.5  # cover rests on the pin tips",
        "COOL_SEAT",
    ),
    (
        "cooling_check",
        "part/cooling_duct.py",
        # No pocket floor: the plenum opens down into the case under the fan's front strip.
        "        _box(-X_POCKET, X_POCKET, Y_POCKET_OUT, Y_FRONT_OUT, Z_HIGH, Z_HIGH + W),"
        "  # floor\n",
        "",
        "COOL_SEAL",
    ),
    (
        "cooling_check",
        "part/cooling_duct.py",
        "X_POCKET = 9.0",
        "X_POCKET = 4.0",
        "COOL_FAN",
    ),
    (
        "cooling_check",
        "assembly/datum.py",
        "DUCT_COVER_T = 2.1",
        "DUCT_COVER_T = 1.6",
        "CLAMP",
    ),
    # The fan header (REQ-04): CPU_FAN1 desoldered like J10, and a switch connector lifted off
    # the tub floor into the fan plug's path
    (
        "fan_lead_check",
        "variant/radxa_x4.py",
        "DEVIATIONS = {",
        'DEVIATIONS = {\n    "cpu_fan1": {"kind": "removed", "why": "planted", '
        '"bbox": (37.0, -4.8, -5.5, 42.7, 3.1, -1.0), "volume_mm3": 0.0, "tolerance_mm3": 0.5},',
        "FAN_HDR",
    ),
    (
        "fan_lead_check",
        "subassembly/front_panel_mech.py",
        "cq.Vector(cx2 - 2.25, y0, 2.10)",
        "cq.Vector(cx2 - 2.25, y0, 8.00)",
        "FAN_PLUG",
    ),
    # A slot's edge counted as a hold, as the face-by-face check did (E #7): vent slots would
    # cut a wide ceiling into "bridges" between them
    (
        "print_outcome_check",
        "process/printable.py",
        "h = rotate(hold, -angle, origin=c)",
        "h = rotate(hold.union(region.boundary), -angle, origin=c)",
        "PRINT_RULE a 20 mm ceiling cut",
    ),
    # The FEM (REQ-12, 2026-12-08): the USB bracket's bridge half as thick, so the guide pole
    # leans past its sleeve's play; and loads far past what each other part was sized for
    (
        "fem_lc1",
        "part/usb_retainer_bracket.py",
        "BRIDGE_Z1 = 18.45",
        "BRIDGE_Z1 = 17.65",
        "FEM_LC1",
    ),
    ("fem_lc2", "testing/fem_check.py", "(0.0, 40.0, 0.0)", "(0.0, 800.0, 0.0)", "FEM_LC2"),
    ("fem_lc3", "testing/fem_check.py", "(0.0, 0.0, -100.0)", "(0.0, 0.0, -2000.0)", "FEM_LC3"),
    ("fem_lc4", "testing/fem_check.py", "(0.0, -30.0, -60.0)", "(0.0, -30.0, -6000.0)", "FEM_LC4"),
]


def _make_farm(root: str) -> str:
    """Create a symlink farm of `lib/` inside `root/lib`."""
    farm = os.path.join(root, "lib")
    for dirpath, dirnames, filenames in os.walk(HERE):
        rel = os.path.relpath(dirpath, HERE)
        if "__pycache__" in rel:
            continue
        dest_dir = farm if rel == "." else os.path.join(farm, rel)
        os.makedirs(dest_dir, exist_ok=True)
        for fn in filenames:
            if fn.endswith(".pyc"):
                continue
            src = os.path.join(dirpath, fn)
            dst = os.path.join(dest_dir, fn)
            os.symlink(src, dst)
    # Symlink notes/ beside lib/ so datum_check can find notes/TOLERANCES.md
    repo_notes = os.path.join(os.path.dirname(HERE), "notes")
    if os.path.isdir(repo_notes):
        os.symlink(repo_notes, os.path.join(root, "notes"))
    return farm


def stale_snippets() -> list[str]:
    """Mutations whose search text no longer exists in their file (checked by `./run lint`).

    A renamed constant once left two planted defects searching for text that was gone, and only
    the full self-test, which nobody ran, would have said so (Gemini review, 2026-11-14).
    """
    stale = []
    for _check, target_rel, old_s, _new, expected_row in MUTATIONS:
        src = open(os.path.join(HERE, target_rel), encoding="utf-8").read()
        if old_s not in src:
            stale.append(f"{expected_row}: {old_s!r} not in {target_rel}")
    return stale


def main(argv: list[str]) -> int:
    """Run every mutation, or with `--only ROW [ROW...]` those expected to fail rows ROW*."""
    if "--check-snippets" in argv:
        stale = stale_snippets()
        for s in stale:
            print(f"  STALE {s}")
        print(f"selftest snippets: {len(MUTATIONS) - len(stale)}/{len(MUTATIONS)} found")
        return 1 if stale else 0
    only = argv[argv.index("--only") + 1 :] if "--only" in argv else []
    chosen = [m for m in MUTATIONS if not only or any(m[4].startswith(r) for r in only)]
    if not chosen:
        print(f"no mutation expects a failure on {only}")
        return 2
    print(f"=== GATE MUTATION SELF-TEST (REQ-12): {len(chosen)}/{len(MUTATIONS)} ===\n")
    failed = 0
    for check_filter, target_rel, old_s, new_s, expected_row in chosen:
        with tempfile.TemporaryDirectory(prefix="n64_selftest_") as tmp:
            farm = _make_farm(tmp)
            target_path = os.path.join(farm, target_rel)
            real_src = open(os.path.join(HERE, target_rel), encoding="utf-8").read()
            if old_s not in real_src:
                print(f"  FAIL  [{check_filter}] snippet {old_s!r} not found in {target_rel}")
                failed += 1
                continue
            os.unlink(target_path)
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(real_src.replace(old_s, new_s, 1))

            env = os.environ.copy()
            env["N64_CAD_LIB_DIR"] = farm
            proc = subprocess.run(
                [sys.executable, GATE, check_filter],
                cwd=HERE,
                env=env,
                capture_output=True,
                text=True,
                timeout=600,
            )
            caught = proc.returncode != 0 and f"FAIL  {expected_row}" in proc.stdout
            tag = "PASS" if caught else "FAIL"
            print(
                f"  {tag}  {check_filter:20s} mutate {target_rel} ({old_s} -> {new_s}) "
                f"=> caught by {expected_row}"
            )
            if not caught:
                failed += 1
                print(f"        gate exit={proc.returncode}")
                for ln in proc.stdout.splitlines()[-10:]:
                    print(f"        {ln}")

    print(f"\n{len(chosen) - failed}/{len(chosen)} mutations caught by gate.py")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
