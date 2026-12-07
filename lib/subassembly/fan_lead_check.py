"""The fan's lead plugs into the Radxa X4's own fan header, CPU_FAN1 (REQ-04).

CPU_FAN1 is the X4's 2-pin 1.25 mm fan header (Radxa's product brief; `CPU_FAN1` on the v1.11
bottom placement map, beside the RTC header J1). It is on the CPU side, so with the board
inverted it faces up into the dome, beside the fan, at the board's +X edge.

The variant once called J10 PWR-IN (the 2-pin 2.54 mm 12 V input header) the fan header and
removed it, with the fan "wire soldered directly to pads", while MANUFACTURING.md plugged the
fan into the header. Nothing checked the real header or that its plug has room. Rows:

  FAN_HDR   the console's board keeps CPU_FAN1 (one dominant solid of Radxa's in its box), and
            its mouth is the board-edge end (the hollow behind the face; the other end is the
            solid back wall)
  FAN_PLUG  a mated plug and the lead's first bend, out of that mouth, clear every other body
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cadquery as cq  # noqa: E402
from assembly import datum as D  # noqa: E402
from assembly import n64_mini  # noqa: E402
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common  # noqa: E402
from OCP.BRepExtrema import BRepExtrema_DistShapeShape  # noqa: E402
from variant import radxa_x4  # noqa: E402

CLEAR_MM3 = 0.01
# CPU_FAN1 in Radxa's local PCB frame (`variant/radxa_x4.py`): the 5.4 x 7.5 mm part at the +X
# edge on the CPU side, the upper of the two identical 2-pin headers (the lower is J1, RTC).
CPU_FAN1_BOX = (37.0, -4.8, -5.5, 42.7, 3.1, -1.0)
# A mated 1.25 mm 2-pin plug stands about 4 mm out of the socket; its lead needs ~6 mm to turn.
PLUG_OUT = 4.0
LEAD_BEND = 6.0
# The mouth end is hollow behind its face; the back end is a solid wall (measured 0.26 vs 0.83
# of the section filled, 0.45..2.85 mm in).
MOUTH_DEPTHS = (0.45, 0.85, 1.25, 1.65, 2.05, 2.45, 2.85)
MOUTH_RATIO = 0.5


def _common(a: cq.Shape, b: cq.Shape) -> float:
    op = BRepAlgoAPI_Common(a.wrapped, b.wrapped)
    op.Build()
    if not op.IsDone():
        return -1.0
    return cq.Shape.cast(op.Shape()).Volume()


def _distance(a: cq.Shape, b: cq.Shape) -> float:
    d = BRepExtrema_DistShapeShape(a.wrapped, b.wrapped)
    d.Perform()
    return d.Value()


def _place(shape: cq.Shape) -> cq.Shape:
    """Local PCB frame to console frame, as `variant/radxa_x4.placed()` does."""
    return shape.rotate((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 180.0).translate(
        (D.RADXA_X_CENTRE, D.RADXA_Y_CENTRE, D.RADXA_PCB_Z0)
    )


def cpu_fan1() -> cq.Solid | None:
    """CPU_FAN1 as the console's board has it (local frame), or None if the board lacks it."""
    x0, y0, z0, x1, y1, z1 = CPU_FAN1_BOX
    inside = []
    for s in radxa_x4.get_shape().Solids():
        b = s.BoundingBox()
        if b.xmin >= x0 and b.xmax <= x1 and b.ymin >= y0 and b.ymax <= y1:
            if b.zmin >= z0 and b.zmax <= z1:
                inside.append(s)
    if not inside:
        return None
    biggest, *rest = sorted(inside, key=lambda s: -s.Volume())
    if rest and rest[0].Volume() > 0.5 * biggest.Volume():
        raise ValueError(f"CPU_FAN1's box holds no one dominant solid: {len(inside)} solids")
    return biggest


def _fill(header: cq.Solid, at_x: float) -> float:
    """Share of the header's Y-Z section that is solid, in a 0.1 mm slab at X = at_x."""
    b = header.BoundingBox()
    slab = cq.Solid.makeBox(0.1, b.ylen, b.zlen, cq.Vector(at_x, b.ymin, b.zmin))
    return header.intersect(slab).Volume() / (0.1 * b.ylen * b.zlen)


def check_all():
    rows = []
    header = cpu_fan1()
    if header is None:
        rows.append(("FAN_HDR   the board keeps the fan header CPU_FAN1", False, "not kept"))
        return rows
    b = header.BoundingBox()
    edge = sum(_fill(header, b.xmax - d - 0.1) for d in MOUTH_DEPTHS) / len(MOUTH_DEPTHS)
    back = sum(_fill(header, b.xmin + d) for d in MOUTH_DEPTHS) / len(MOUTH_DEPTHS)
    rows.append(
        (
            "FAN_HDR   the board keeps the fan header CPU_FAN1, its mouth at the +X edge",
            edge < MOUTH_RATIO * back,
            f"CPU_FAN1 {b.xlen:.2f} x {b.ylen:.2f} x {b.zlen:.2f} mm kept; section filled "
            f"{edge:.2f} behind the edge face, {back:.2f} behind the inner face (mouth needs "
            f"< {MOUTH_RATIO:.1f} x)",
        )
    )

    p = _place(header).BoundingBox()
    reach = PLUG_OUT + LEAD_BEND
    plug = cq.Solid.makeBox(reach, p.ylen, p.zlen, cq.Vector(p.xmax, p.ymin, p.zmin))
    hits, nearest = [], (None, 1e9)
    for name, _, body in n64_mini.named_bodies():
        v = _common(plug, body)
        if v > CLEAR_MM3 or v < 0:
            hits.append(f"{name}={v:.2f}")
        elif name != "radxa_x4":  # the header's own board touches the envelope's root
            d = _distance(plug, body)
            if d < nearest[1]:
                nearest = (name, d)
    rows.append(
        (
            "FAN_PLUG  the fan's plug and lead bend at CPU_FAN1 clear every other body",
            not hits,
            (
                f"{PLUG_OUT:.0f} mm plug + {LEAD_BEND:.0f} mm bend out of the mouth "
                f"(X {p.xmax:.2f}..{p.xmax + reach:.2f}) clear; nearest {nearest[0]} "
                f"{nearest[1]:.2f} mm"
            )
            if not hits
            else "overlap mm3: " + ", ".join(hits),
        )
    )
    return rows


if __name__ == "__main__":
    results = check_all()
    for label, ok, detail in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}\n        {detail}")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)
