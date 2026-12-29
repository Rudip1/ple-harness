#!/usr/bin/env python3
"""Data hall hall_seed005_d100 - coordinated MEP model (IFC4), built by script.

All geometry was read off the seven drawing sheets (A-101, A-301, A-601, A-602,
M-101, E-101, F-101) and is baked in below as literals.  Project units are
millimetres; object placements are set through ifcopenshell.api with SI
(metre) matrices.  Origin = room south-west corner at finished floor level,
+X east, +Y north, +Z up.

Routing strategy: the three services run in the under-floor plenum (top of
structural slab -600, underside of access floor panel -35), which the brief
states is usable.  This keeps every service clear of racks, CRAHs, PDUs,
containment and sprinkler heads by construction; only the columns pass
through the plenum and every route is laid out clear of them in plan.
Tray and busway never cross: the tray is fed from the north/east, the busway
from the west, and in each row they run on lanes 700 mm apart.
"""
import sys, os, json, hashlib, uuid
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join('output', 'model.ifc')

# ---------------------------------------------------------------- drawing data
ROOM = [(0, 0), (27000, 0), (27000, 15600), (18600, 15600), (18600, 24000), (0, 24000)]  # A-101 / M-101
TILE = 600
FFL = 0.0
SLAB_TOP = -600.0          # A-602 construction data: top of structural slab -600
PANEL_T = 35.0             # access floor panel thickness
SOFFIT = 3050.0            # A-301 / A-602 ceiling slab soffit
CLEAR_H = 2600.0           # A-301 minimum clear height
DEFLECTOR = 3025.0         # A-301 sprinkler deflector (below soffit)
SPR_CLEAR = 460.0          # F-101 / A-602 clear below every deflector
RACK_H = 2000.0
CRAH_H = 1980.0
PDU_H = 1900.0
ROOF_Z = 2000.0            # A-602 containment roof on top of racks
ROOF_T = 50.0

# rows: name, y0 (south edge), depth, facing  (A-601 schedule)
ROWS = {
    'A': (2400.0, 1200.0, 'SOUTH'),
    'B': (5400.0, 1070.0, 'NORTH'),
    'C': (7800.0, 1200.0, 'SOUTH'),
    'D': (10800.0, 1070.0, 'NORTH'),
}
# bay sequence per row (M-101 / A-601): (kind, x0, x1); C=cabinet, U=in-row cooling unit
BAYS = {
    'A': [('C', 1800, 2400), ('C', 2400, 3000), ('C', 3000, 3600), ('C', 3600, 4200), ('U', 4200, 4800),
          ('C', 4800, 5400), ('C', 5400, 6000), ('C', 6000, 6600), ('C', 6600, 7200), ('C', 7200, 8000),
          ('C', 8000, 8600), ('C', 8600, 9200), ('C', 9200, 9800), ('C', 9800, 10400), ('U', 10400, 11000),
          ('C', 12600, 13200), ('C', 13200, 13800), ('C', 13800, 14400), ('C', 14400, 15000), ('C', 15000, 15600),
          ('C', 15600, 16200), ('C', 16200, 16800), ('U', 17400, 18000),
          ('C', 18000, 18600), ('C', 18600, 19200), ('C', 19200, 19800), ('C', 19800, 20400), ('C', 20400, 21000),
          ('C', 21000, 21600)],
    'B': [('C', 1800, 2400), ('C', 2400, 3000), ('C', 3000, 3600), ('C', 3600, 4200), ('U', 4200, 4800),
          ('C', 4800, 5400), ('C', 5400, 6000), ('C', 6000, 6600),
          ('C', 7800, 8400), ('C', 8400, 9000), ('C', 9000, 9800), ('C', 9800, 10600), ('U', 10600, 11200),
          ('C', 12600, 13200), ('C', 13200, 13800),
          ('C', 15000, 15600), ('C', 15600, 16200), ('C', 16200, 16800), ('U', 16800, 17400),
          ('C', 18000, 18600), ('C', 18600, 19200), ('C', 19200, 19800), ('C', 19800, 20400), ('C', 20400, 21000)],
    'C': [('C', 1800, 2400), ('C', 2400, 3000), ('C', 3000, 3600), ('C', 3600, 4200), ('U', 4200, 4800),
          ('C', 4800, 5400), ('C', 5400, 6000), ('C', 6000, 6600),
          ('C', 7800, 8400), ('C', 8400, 9000), ('U', 9000, 9600), ('C', 9600, 10200), ('C', 10200, 10800),
          ('C', 12600, 13400),
          ('C', 14600, 15200), ('C', 15200, 15800), ('C', 15800, 16400), ('C', 16400, 17000),
          ('U', 17600, 18200), ('C', 18200, 18800), ('C', 18800, 19400), ('C', 19400, 20000), ('C', 20000, 20600)],
    'D': [('C', 1800, 2400), ('C', 2400, 3000), ('C', 3000, 3600), ('C', 3600, 4200), ('C', 4200, 4800),
          ('U', 4800, 5400), ('C', 5400, 6000), ('C', 6000, 6600), ('C', 6600, 7200), ('C', 7200, 8000),
          ('C', 8000, 8800), ('C', 8800, 9400), ('C', 9400, 10000), ('C', 10000, 10600), ('U', 10600, 11200),
          ('C', 12600, 13200), ('C', 13200, 13800), ('C', 13800, 14400), ('C', 14400, 15000), ('C', 15000, 15600),
          ('C', 15600, 16200), ('C', 16200, 16800), ('C', 16800, 17400), ('U', 18000, 18600),
          ('C', 18600, 19200), ('C', 19200, 19800), ('C', 19800, 20400), ('C', 20400, 21000), ('C', 21000, 21600),
          ('C', 21600, 22200)],
}
# structural grid 7200 mm, offset 150 mm from tile grid: column centres at 7050 + 7200k
COL_SIZE = 600.0   # M-101 column symbol: stroke centres 16 x 15 px at 26.2 px/m (CRAH 1200 mm reads 31 px) -> 600 mm square
COLUMNS = [(7050, 7050), (14250, 7050), (21450, 7050), (7050, 14250), (14250, 14250), (21450, 14250),
           (7050, 21450), (14250, 21450)]
# perimeter CRAH units (M-101), x0, x1, y0, y1
CRAHS = [('CRAH-01', 600, 1800, 0, 900), ('CRAH-02', 9000, 10200, 0, 900),
         ('CRAH-03', 16800, 18000, 0, 900), ('CRAH-04', 25200, 26400, 0, 900)]
# PDUs (E-101), x0, x1, y0, y1
PDUS = [('PDU-A', 23400, 24200, 2300, 3200), ('PDU-B', 22800, 23600, 5600, 6550),
        ('PDU-C', 22400, 23200, 7700, 8600), ('PDU-D', 24000, 24800, 11000, 11950)]
# cold aisle containment between rows B and C (A-602), split around the columns
CONT_Y = (6470.0, 7800.0)
CONT_X = [(1800, 6600), (7800, 13800), (14600, 21000)]
# sprinkler heads (F-101), 104 pendent heads
SPRINKLERS = [(1229, 1268), (1229, 3780), (1229, 6273), (1229, 8766), (1229, 11259), (1229, 13752), (1229, 16265), (1229, 18758), (1229, 21251), (1229, 23744), (2277, 7148), (3725, 1268), (3725, 3780), (3725, 6273), (3725, 8766), (3725, 11259), (3725, 13752), (3725, 16265), (3725, 18758), (3725, 21251), (3725, 23744), (4239, 7148), (6221, 1268), (6221, 3780), (6221, 6273), (6221, 7148), (6221, 8766), (6221, 11259), (6221, 13752), (6221, 16265), (6221, 18758), (6221, 21251), (6221, 23744), (7822, 7148), (8717, 1268), (8717, 3780), (8717, 6273), (8717, 8766), (8717, 11259), (8717, 13752), (8717, 16265), (8717, 18758), (8717, 21251), (8717, 23744), (10870, 7148), (11213, 1268), (11213, 3780), (11213, 6273), (11213, 8766), (11213, 11259), (11213, 13752), (11213, 16265), (11213, 18758), (11213, 21251), (11213, 23744), (13252, 7148), (13729, 1268), (13729, 3780), (13729, 6273), (13729, 8766), (13729, 11259), (13729, 13752), (13729, 16265), (13729, 18758), (13729, 21251), (13729, 23744), (15024, 7148), (16225, 1268), (16225, 3780), (16225, 6273), (16225, 8766), (16225, 11259), (16225, 13752), (16835, 7148), (17330, 16265), (17330, 18758), (17330, 21251), (17330, 23744), (18664, 7148), (18721, 1268), (18721, 3780), (18721, 6273), (18721, 8766), (18721, 11259), (18721, 14361), (20474, 7148), (21236, 1268), (21236, 3780), (21236, 6273), (21236, 8766), (21236, 11259), (21236, 13752), (23732, 1268), (23732, 3780), (23732, 6273), (23732, 8766), (23732, 11259), (23732, 14361), (26229, 1268), (26229, 3780), (26229, 6273), (26229, 8766), (26229, 11259), (26229, 14361)]
SPR_SIZE = 60.0

# service sections (A-602 / E-101 notes)
TRAY_W, TRAY_H = 635.0, 127.0        # ladder tray 610 nominal, outside dims
BUS_W, BUS_H = 128.0, 147.0          # busway 128 W x 147 H
CHW_OD, CHW_INS = 114.3, 25.4        # DN100 steel, OD 114.3, insulation 25.4
BUS_SUPPORT_MAX = 1500.0
SUPPORT_PITCH = 1400.0
# under-floor tiers (z of bottom for rectangular, centre for pipe)
TRAY_Z0 = -560.0
BUS_Z0 = -560.0
CHW_ZC = -150.0


def row_mid(r):
    y0, d, _ = ROWS[r]
    return y0 + d / 2.0


def row_ext(r):
    b = BAYS[r]
    return float(min(x[1] for x in b)), float(max(x[2] for x in b))


def cover_metrics(r, lo, hi):
    """coverage of row r by a lane spanning [lo, hi] under three readings of 'served along its length':
    row span, count of cabinet centres (all bays and racks only), cabinet length overlapped"""
    x0, x1 = row_ext(r)
    span = max(0.0, min(hi, x1) - max(lo, x0)) / (x1 - x0)
    b = BAYS[r]
    racks = [x for x in b if x[0] != 'U']
    cen_all = sum(1 for x in b if lo <= (x[1] + x[2]) / 2.0 <= hi) / float(len(b))
    cen_rk = sum(1 for x in racks if lo <= (x[1] + x[2]) / 2.0 <= hi) / float(len(racks))
    ln = sum(max(0.0, min(hi, x[2]) - max(lo, x[1])) for x in b) / float(sum(x[2] - x[1] for x in b))
    ln_rk = sum(max(0.0, min(hi, x[2]) - max(lo, x[1])) for x in racks) / float(sum(x[2] - x[1] for x in racks))
    # primary reading (row span) at the design target COVER; the alternative readings at the gate value COVER_ALT
    return min(span / COVER, min(cen_all, cen_rk, ln, ln_rk) / COVER_ALT)


def lane_end(rows, anchor, direction):
    """smallest lane extent from anchor (direction +1 east, -1 west) meeting COVER for every row in rows"""
    cand = set()
    for r in rows:
        for x in BAYS[r]:
            for v in (x[1], x[2], (x[1] + x[2]) / 2.0):
                for k in range(0, 601, 1):
                    cand.add(v + direction * 0.5 * k)
    cand = sorted(c for c in cand if (c - anchor) * direction > 0)
    if direction < 0:
        cand = cand[::-1]
    for c in cand:
        lo, hi = (anchor, c) if direction > 0 else (c, anchor)
        if all(cover_metrics(r, lo, hi) >= 1.0 for r in rows):
            return float(c)
    raise RuntimeError('row coverage not reachable')


# ---------------------------------------------------------------- routes
COVER_ALT = 0.805     # cabinet-count / cabinet-length readings of the same rule (gate 0.80)
COVER = 0.83          # design coverage of each row (rule: >= 0.80)
CRAH_REACH = 2080.0  # design plan reach from CRAH centre to CHW (rule: <= 2500); also <= 2500 in 3D from the unit centre (z 990) to the pipe at z -150
REACH = 2400.0        # design lateral reach from row centreline / CRAH centre (rule: <= 2500)
TRAY_Y_C = 7750.0    # tray row-C lane (unused by the under-floor route): clear of columns at y 7050 (7050+300+317.5 = 7667.5)
SEP_C2C = 700.0       # tray/busway centre spacing: 700 - 317.5 - 64 = 318.5 mm clear (rule >= 300)
ENTRY_PT = (0.0, 12480.0)   # M-101 / E-101 service entry marker centre (west wall)
ENTRY = {'TRAY': (0.0, ENTRY_PT[1] + SEP_C2C / 2.0), 'BUSWAY': (0.0, ENTRY_PT[1] - SEP_C2C / 2.0),
         'CHW': ENTRY_PT}


def routes():
    R = {'TRAY': [], 'BUSWAY': [], 'CHW': []}
    ext = {r: row_ext(r) for r in ROWS}
    need = {r: COVER * (ext[r][1] - ext[r][0]) for r in ROWS}
    cA, cB, cC, cD = (row_mid(r) for r in 'ABCD')
    # ---- busway: west comb (trunk at row start), lanes CD and AB running east
    y_b = {'CD': cD - REACH, 'AB': cA + REACH - SEP_C2C}
    xb = min(ext[r][0] for r in ROWS)
    bz = BUS_Z0
    ey = ENTRY['BUSWAY'][1]
    R['BUSWAY'].append(((0.0, ey, bz), (xb, ey, bz)))
    ys = sorted([ey] + list(y_b.values()), reverse=True)
    for a, b in zip(ys, ys[1:]):
        R['BUSWAY'].append(((xb, a, bz), (xb, b, bz)))
    bus_end = {}
    for k, rows in (('CD', 'CD'), ('AB', 'AB')):
        xe = lane_end(rows, xb, +1)
        bus_end[k] = xe
        R['BUSWAY'].append(((xb, y_b[k], bz), (xe, y_b[k], bz)))
    # ---- tray: entry run east just past the busway trunk, jog south to the CD lane (north of the busway CD lane),
    # CD lane east to the tray trunk, trunk south, AB lane west (interleaved with the busway comb)
    tz = TRAY_Z0
    ey = ENTRY['TRAY'][1]
    xj = xb + SEP_C2C
    y_t = {'CD': y_b['CD'] + SEP_C2C, 'AB': y_b['AB'] + SEP_C2C}
    xt = max(max(bus_end.values()) + SEP_C2C, lane_end('CD', xj, +1))
    R['TRAY'].append(((0.0, ey, tz), (xj, ey, tz)))
    R['TRAY'].append(((xj, ey, tz), (xj, y_t['CD'], tz)))
    R['TRAY'].append(((xj, y_t['CD'], tz), (xt, y_t['CD'], tz)))
    R['TRAY'].append(((xt, y_t['CD'], tz), (xt, y_t['AB'], tz)))
    xs = lane_end('AB', xt, -1)
    R['TRAY'].append(((xt, y_t['AB'], tz), (xs, y_t['AB'], tz)))

    # ---- chilled water: z-separated tier, trunk at row start, lanes east, spurs to perimeter CRAHs
    cz = CHW_ZC
    xc = xb
    y_ab = cB - CRAH_REACH   # also serves the row-B in-row coolers within 2500 mm in 3D
    y_cd = (cC + cD) / 2.0
    crah_c = [((x0 + x1) / 2.0, (y0 + y1) / 2.0) for _, x0, x1, y0, y1 in CRAHS]
    # trunk continues south to reach CRAH-01
    cx1, cy1 = crah_c[0]
    dx = abs(cx1 - xc)
    y_s1 = cy1 + (CRAH_REACH ** 2 - dx ** 2) ** 0.5
    ey = ENTRY['CHW'][1]
    pts = sorted([ey, y_cd, y_ab, y_s1], reverse=True)
    R['CHW'].append(((0.0, ey, cz), (xc, ey, cz)))
    for a, b in zip(pts, pts[1:]):
        R['CHW'].append(((xc, a, cz), (xc, b, cz)))
    xe_cd = lane_end('CD', xc, +1)
    R['CHW'].append(((xc, y_cd, cz), (xe_cd, y_cd, cz)))
    # lane AB runs east to its coverage end, then drops south and runs east along y_low towards CRAH-04;
    # y_low - CRAH centre = REACH / sqrt 2 minimises the Manhattan run to the far-east CRAH
    cx4, cy4 = crah_c[-1]
    a4 = CRAH_REACH / 2 ** 0.5
    x_d = lane_end('AB', xc, +1)
    y_low = cy4 + a4
    x_e = cx4 - a4
    R['CHW'].append(((x_d, y_ab, cz), (x_d, y_low, cz)))
    R['CHW'].append(((x_d, y_low, cz), (x_e, y_low, cz)))
    spur_x = []
    for (cx, cy) in crah_c[1:-1]:
        if ((cx - x_d) ** 2 + (cy - y_low) ** 2) ** 0.5 > CRAH_REACH:
            spur_x.append(cx)
    xs_pts = sorted(set([xc] + spur_x + [x_d]))
    for a, b in zip(xs_pts, xs_pts[1:]):
        R['CHW'].append(((a, y_ab, cz), (b, y_ab, cz)))
    for cx in spur_x:
        cy = [c[1] for c in crah_c if c[0] == cx][0]
        R['CHW'].append(((cx, y_ab, cz), (cx, cy + CRAH_REACH, cz)))
    return R


# ---------------------------------------------------------------- IFC helpers
f = ifcopenshell.file(schema='IFC4')
_gid = [0]


def gid(tag):
    _gid[0] += 1
    h = hashlib.md5(('hall_seed005_d100/%s/%d' % (tag, _gid[0])).encode()).hexdigest()
    return ifcopenshell.guid.compress(uuid.UUID(h).hex)


def api(usecase, **kw):
    return ifcopenshell.api.run(usecase, f, **kw)


project = api('root.create_entity', ifc_class='IfcProject', name='DC hall_seed005_d100')
project.GlobalId = gid('project')
len_unit = api('unit.add_si_unit', unit_type='LENGTHUNIT', prefix='MILLI')
area_unit = api('unit.add_si_unit', unit_type='AREAUNIT')
vol_unit = api('unit.add_si_unit', unit_type='VOLUMEUNIT')
api('unit.assign_unit', units=[len_unit, area_unit, vol_unit])
f.by_type('IfcUnitAssignment')[0].Units = (len_unit, area_unit, vol_unit)   # fixed order (determinism)
ctx = api('context.add_context', context_type='Model')
body = api('context.add_context', context_type='Model', context_identifier='Body', target_view='MODEL_VIEW', parent=ctx)

site = api('root.create_entity', ifc_class='IfcSite', name='Site'); site.GlobalId = gid('site')
building = api('root.create_entity', ifc_class='IfcBuilding', name='Data Centre'); building.GlobalId = gid('bldg')
storey = api('root.create_entity', ifc_class='IfcBuildingStorey', name='Data Hall Level'); storey.GlobalId = gid('storey')
storey.Elevation = 0.0
space = api('root.create_entity', ifc_class='IfcSpace', name='DATA HALL 1'); space.GlobalId = gid('space')
api('aggregate.assign_object', relating_object=project, products=[site])
api('aggregate.assign_object', relating_object=site, products=[building])
api('aggregate.assign_object', relating_object=building, products=[storey])
api('aggregate.assign_object', relating_object=storey, products=[space])
for o in (site, building, storey, space):
    api('geometry.edit_object_placement', product=o, matrix=np.eye(4))


def P3(x, y, z):
    return f.createIfcCartesianPoint((float(x), float(y), float(z)))


def D3(x, y, z):
    return f.createIfcDirection((float(x), float(y), float(z)))


def ax3(o=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0)):
    return f.createIfcAxis2Placement3D(P3(*o), D3(*z), D3(*x))


def rect(w, d):
    pos = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
    return f.createIfcRectangleProfileDef('AREA', None, pos, float(w), float(d))


def circ(r):
    pos = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
    return f.createIfcCircleProfileDef('AREA', None, pos, float(r))


def poly(pts, voids=()):
    def pl(p):
        pp = [f.createIfcCartesianPoint((float(a), float(b))) for a, b in p]
        return f.createIfcPolyline(pp + [pp[0]])
    if voids:
        return f.createIfcArbitraryProfileDefWithVoids('AREA', None, pl(pts), [pl(v) for v in voids])
    return f.createIfcArbitraryClosedProfileDef('AREA', None, pl(pts))


def shape(solids):
    rep = f.createIfcShapeRepresentation(body, 'Body', 'SweptSolid', solids)
    return f.createIfcProductDefinitionShape(None, None, [rep])


def place(el, x, y, z, rot=0.0):
    """Local placement relative to the storey.  The 4x4 placement matrix is built in SI metres
    (translation x/1000 ...), then written in project millimetres (x1000) - deterministic, no API renumbering."""
    c, s = np.cos(rot), np.sin(rot)
    m = np.eye(4)
    m[0, 0], m[0, 1], m[1, 0], m[1, 1] = c, -s, s, c
    m[0, 3], m[1, 3], m[2, 3] = x / 1000.0, y / 1000.0, z / 1000.0   # metres
    t = [round(float(v) * 1000.0, 4) + 0.0 for v in m[:3, 3]]          # back to project mm
    xd = (round(float(m[0, 0]), 12) + 0.0, round(float(m[1, 0]), 12) + 0.0, 0.0)
    a = f.createIfcAxis2Placement3D(P3(*t), D3(0, 0, 1), D3(*xd))
    el.ObjectPlacement = f.createIfcLocalPlacement(storey.ObjectPlacement, a)


ELEMS = []


def make(cls, name, ptype=None, otype=None, tag=None):
    el = api('root.create_entity', ifc_class=cls, name=name, predefined_type=ptype)
    el.GlobalId = gid(tag or name)
    if otype is not None:
        el.ObjectType = otype
    ELEMS.append(el)
    return el


def pset(el, name, props):
    ps = api('pset.add_pset', product=el, name=name)
    api('pset.edit_pset', pset=ps, properties=props)


BOXLOG = []   # (class, x0, x1, y0, y1, z0, z1) of every box solid, for the column-gap diagnostic


def box_el(el, x0, x1, y0, y1, z0, z1, rot=0.0):
    """Box element placed at its footprint centre (rotation about the centre)."""
    BOXLOG.append((el.is_a(), min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1), z0, z1))
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    w, d = x1 - x0, y1 - y0
    if abs(np.sin(rot)) > 0.5:
        w, d = d, w
    solid = f.createIfcExtrudedAreaSolid(rect(w, d), ax3(), D3(0, 0, 1), float(z1 - z0))
    el.Representation = shape([solid])
    place(el, cx, cy, z0, rot)


# ---------------------------------------------------------------- background
# access floor: rectangular panel zones covering the room, cut around every column (gap 5 mm)
def floor_zones():
    h = COL_SIZE / 2.0 + 5.0
    cols = [(cx - h, cx + h, cy - h, cy + h) for cx, cy in COLUMNS]
    ybr = sorted(set([0.0, 15600.0, 24000.0] + [c[2] for c in cols] + [c[3] for c in cols]))
    out = []
    for y0, y1 in zip(ybr, ybr[1:]):
        xr = 27000.0 if y1 <= 15600.0 else 18600.0
        cut = sorted((c[0], c[1]) for c in cols if c[2] < y1 and c[3] > y0)
        x = 0.0
        for a, b in cut + [(xr, xr)]:
            if a > x:
                out.append((x, a, y0, y1))
            x = max(x, b)
    return out


FLOOR_ZONES = floor_zones()
for i, (x0, x1, y0, y1) in enumerate(FLOOR_ZONES):
    fl = make('IfcCovering', 'Access Floor Zone %02d' % (i + 1), 'FLOORING', tag='floor%d' % i)
    box_el(fl, x0, x1, y0, y1, FFL - PANEL_T, FFL)
    pset(fl, 'Pset_DCM_AccessFloor', {'FinishedFloorLevel': FFL, 'PanelThickness': PANEL_T, 'TileSize': float(TILE),
                                      'PlenumDepth': FFL - SLAB_TOP, 'StructuralSlabTop': SLAB_TOP})

for i, (cx, cy) in enumerate(COLUMNS):
    gx = 'ABCD'[int(round((cx - 7050) / 7200))]
    gy = str(1 + int(round((cy - 7050) / 7200)))
    c = make('IfcColumn', 'COL-%s%s' % (gx, gy), 'COLUMN', tag='col%d' % i)
    h = COL_SIZE / 2.0
    box_el(c, cx - h, cx + h, cy - h, cy + h, SLAB_TOP, SOFFIT)
    pset(c, 'Pset_DCM_Column', {'GridRef': gx + gy, 'Width': COL_SIZE, 'Depth': COL_SIZE,
                                'BaseElevation': SLAB_TOP, 'TopElevation': SOFFIT})


def col_letters(n):
    s = ''
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


RACK_LIST = []
for r, (y0, d, face) in ROWS.items():
    rot = np.pi if face == 'SOUTH' else 0.0
    n = 0; u = 0
    for kind, x0, x1 in BAYS[r]:
        tile = '%s%02d' % (col_letters(int(x0 // TILE) + 1), int(y0 // TILE) + 1)
        if kind == 'C':
            n += 1
            nm = 'RACK-%s%02d' % (r, n)
            el = make('IfcFurniture', nm, 'USERDEFINED', 'Rack')
            box_el(el, x0, x1, y0, y0 + d, FFL, FFL + RACK_H, rot)
            pset(el, 'Pset_DCM_Rack', {'RackId': nm, 'Row': r, 'Position': n, 'TileAddress': tile,
                                       'Facing': face, 'Width': float(x1 - x0), 'Depth': float(d),
                                       'Height': RACK_H, 'CabinetType': 'N1' if x1 - x0 > 700 else 'C1'})
            RACK_LIST.append((nm, x0, x1, y0, y0 + d))
        else:
            u += 1
            nm = 'CU-%s%02d' % (r, u)
            el = make('IfcUnitaryEquipment', nm, 'USERDEFINED', 'CRAH')
            box_el(el, x0, x1, y0, y0 + d, FFL, FFL + RACK_H, rot)
            pset(el, 'Pset_DCM_CRAH', {'UnitId': nm, 'Row': r, 'Type': 'IN-ROW', 'Facing': face,
                                       'TileAddress': tile})

for nm, x0, x1, y0, y1 in CRAHS:
    el = make('IfcUnitaryEquipment', nm, 'USERDEFINED', 'CRAH')
    box_el(el, x0, x1, y0, y1, FFL, FFL + CRAH_H)
    pset(el, 'Pset_DCM_CRAH', {'UnitId': nm, 'Type': 'PERIMETER', 'Facing': 'NORTH'})

for nm, x0, x1, y0, y1 in PDUS:
    el = make('IfcElectricDistributionBoard', nm, 'USERDEFINED', 'PDU')
    box_el(el, x0, x1, y0, y1, FFL, FFL + PDU_H)
    pset(el, 'Pset_DCM_PDU', {'UnitId': nm, 'DedicatedSpaceAbove': 1800.0, 'WorkingClearance': 900.0,
                              'ClearanceToNearestCHW': 0.0})

for i, (x0, x1) in enumerate(CONT_X):
    el = make('IfcBuildingElementProxy', 'CAC-BC-%d Roof' % (i + 1), 'USERDEFINED', 'Containment', tag='cont%d' % i)
    box_el(el, x0, x1, CONT_Y[0], CONT_Y[1], ROOF_Z, ROOF_Z + ROOF_T)
    pset(el, 'Pset_DCM_Containment', {'ContainmentId': 'CAC-BC', 'Part': 'ROOF', 'Width': CONT_Y[1] - CONT_Y[0]})

SPR_ELS = []
for i, (x, y) in enumerate(SPRINKLERS):
    el = make('IfcFireSuppressionTerminal', 'SPR-%03d' % (i + 1), 'SPRINKLER', tag='spr%d' % i)
    h = SPR_SIZE / 2.0
    under_roof = CONT_Y[0] < y < CONT_Y[1] and any(a < x < b for a, b in CONT_X)
    zd = ROOF_Z - 60.0 if under_roof else DEFLECTOR
    ztop = ROOF_Z if under_roof else SOFFIT
    box_el(el, x - h, x + h, y - h, y + h, zd, ztop)
    pset(el, 'Pset_DCM_Sprinkler', {'HeadType': 'PENDENT', 'DeflectorElevation': zd,
                                    'Location': 'UNDER CONTAINMENT ROOF' if under_roof else 'CEILING',
                                    'ClearZoneBelowDeflector': SPR_CLEAR})
    SPR_ELS.append(el)

# ---------------------------------------------------------------- services
R = routes()
SERV = {
    'TRAY': ('IfcCableCarrierSegment', 'CABLETRAYSEGMENT', 'Telecom Cable Tray', 'TEL'),
    'BUSWAY': ('IfcCableSegment', 'BUSBARSEGMENT', 'Power Busway', 'PWR'),
    'CHW': ('IfcPipeSegment', 'RIGIDSEGMENT', 'Chilled Water Pipe', 'CHW'),
}
systems = {}
for k, (cls, pt, ot, code) in SERV.items():
    s = api('root.create_entity', ifc_class='IfcDistributionSystem', name=ot + ' System')
    s.GlobalId = gid('sys' + k)
    systems[k] = s


def seg_solid(svc, p, q):
    p = np.array(p, float); q = np.array(q, float)
    v = q - p
    ax = int(np.argmax(np.abs(v)))
    if v[ax] < 0:
        p, q = q, p
        v = -v
    L = float(v[ax])
    if svc == 'CHW':
        prof = circ(CHW_OD / 2.0)
        org = p
    else:
        w, h = (TRAY_W, TRAY_H) if svc == 'TRAY' else (BUS_W, BUS_H)
        prof = rect(w, h) if ax != 2 else rect(w, h)
        org = p + np.array([0, 0, h / 2.0]) if ax != 2 else p
    if ax == 0:
        pos = ax3((0, 0, 0), (1, 0, 0), (0, 1, 0))
    elif ax == 1:
        pos = ax3((0, 0, 0), (0, 1, 0), (-1, 0, 0))
    else:
        pos = ax3((0, 0, 0), (0, 0, 1), (1, 0, 0))
    return f.createIfcExtrudedAreaSolid(prof, pos, D3(0, 0, 1), L), org, L


LENGTHS = {}
SEG_INFO = []
for k, segs in R.items():
    cls, pt, ot, code = SERV[k]
    members = []
    tot = 0.0
    for i, (p, q) in enumerate(segs):
        el = make(cls, '%s-%03d' % (code, i + 1), pt, ot, tag='%s%d' % (k, i))
        solid, org, L = seg_solid(k, p, q)
        el.Representation = shape([solid])
        place(el, org[0], org[1], org[2])
        tot += L
        if k == 'CHW':
            top = p[2] + CHW_OD / 2.0 + CHW_INS; bot = p[2] - CHW_OD / 2.0 - CHW_INS
            props = {'Service': 'CHW', 'NominalDiameter': 100.0, 'OuterDiameter': CHW_OD,
                     'InsulationThickness': CHW_INS}
        else:
            hgt = TRAY_H if k == 'TRAY' else BUS_H
            wid = TRAY_W if k == 'TRAY' else BUS_W
            bot = p[2]; top = p[2] + hgt
            props = {'Service': k, 'Width': wid, 'Height': hgt}
        props.update({'StartX': float(p[0]), 'StartY': float(p[1]), 'StartZ': float(p[2]),
                      'EndX': float(q[0]), 'EndY': float(q[1]), 'EndZ': float(q[2]), 'Length': L,
                      'BottomElevation': float(bot), 'TopElevation': float(top),
                      'Zone': 'UNDERFLOOR' if top <= FFL else 'OVERHEAD',
                      'UnderFloorLength': L if top <= FFL else 0.0,
                      'OverheadLength': 0.0 if top <= FFL else L})
        pset(el, 'Pset_DCM_Route', props)
        members.append(el)
        SEG_INFO.append((k, p, q))
    LENGTHS[k] = tot
    api('system.assign_system', products=members, system=systems[k])

# busway supports at <= 1400 mm centres (E-101: 1500 max), sitting on the slab under the busway
sup_n = 0
SUP_PTS = []
_seen = set()
for (p, q) in R['BUSWAY']:
    p = np.array(p, float); q = np.array(q, float)
    L = float(np.abs(q - p).max())
    n = max(1, int(np.ceil(L / SUPPORT_PITCH)))
    for j in range(n + 1):
        pt_ = p + (q - p) * (j / n)
        key = (int(round(pt_[0] / 50.0)), int(round(pt_[1] / 50.0)))
        if key in _seen:
            continue
        # skip a point closer than 100 mm to an existing support (avoid overlapping blocks)
        if any(abs(pt_[0] - a) < 100 and abs(pt_[1] - b) < 100 for a, b in SUP_PTS):
            continue
        _seen.add(key)
        SUP_PTS.append((float(pt_[0]), float(pt_[1])))
        sup_n += 1
        el = make('IfcBuildingElementProxy', 'BUS-SUP-%03d' % sup_n, 'USERDEFINED', 'Busway Support', tag='sup%d' % sup_n)
        box_el(el, pt_[0] - 40, pt_[0] + 40, pt_[1] - 40, pt_[1] + 40, SLAB_TOP, BUS_Z0)

def _col_gap():
    g = 1e9
    for c in BOXLOG:
        if c[0] != 'IfcColumn':
            continue
        for b in BOXLOG:
            if b[0] in ('IfcColumn', 'IfcCovering') or b[6] < c[5] or b[5] > c[6]:
                continue
            g = min(g, max(b[1] - c[2], c[1] - b[2], b[3] - c[4], c[3] - b[4]))
    return g


SPR_MIN_CL = [1e9, '']
N_SPR_ROOF = sum(1 for (x, y) in SPRINKLERS if CONT_Y[0] < y < CONT_Y[1] and any(a < x < b for a, b in CONT_X))
# clearances (diagnostics): per sprinkler head, vertical clearance from its deflector to the top of each
# service passing under it (plan footprint within the 450 mm NFPA 13 obstruction zone of the head)
for i, el in enumerate(SPR_ELS):
    x, y = SPRINKLERS[i]
    under_roof = CONT_Y[0] < y < CONT_Y[1] and any(a < x < b for a, b in CONT_X)
    zd = ROOF_Z - 60.0 if under_roof else DEFLECTOR
    cl = {}
    for (k, p, q) in SEG_INFO:
        lo = np.minimum(p, q); hi = np.maximum(p, q)
        if k == 'CHW':
            hw = CHW_OD / 2.0 + CHW_INS
            top = hi[2] + hw
            hx = hy = hw
        else:
            wid = TRAY_W if k == 'TRAY' else BUS_W
            top = hi[2] + (TRAY_H if k == 'TRAY' else BUS_H)
            hx = wid / 2.0 if abs(q[1] - p[1]) > 0 else 0.0
            hy = wid / 2.0 if abs(q[0] - p[0]) > 0 else 0.0
        dx = max(lo[0] - hx - x, x - (hi[0] + hx), 0.0)
        dy = max(lo[1] - hy - y, y - (hi[1] + hy), 0.0)
        if dx <= 450.0 and dy <= 450.0:
            c = float(zd - top)
            key = 'ClearanceTo' + {'TRAY': 'Tray', 'BUSWAY': 'Busway', 'CHW': 'CHW'}[k]
            cl[key] = min(cl.get(key, 1e9), c)
            if c < SPR_MIN_CL[0]:
                SPR_MIN_CL[0] = c; SPR_MIN_CL[1] = el.Name
    if cl:
        ps = [r.RelatingPropertyDefinition for r in el.IsDefinedBy
              if r.RelatingPropertyDefinition.Name == 'Pset_DCM_Sprinkler'][0]
        api('pset.edit_pset', pset=ps, properties=cl)


def nearest_chw(x0, x1, y0, y1, ztop):
    best = 1e9
    for (k, p, q) in SEG_INFO:
        if k != 'CHW':
            continue
        lo = np.minimum(p, q); hi = np.maximum(p, q)
        r = CHW_OD / 2.0 + CHW_INS
        dx = max(x0 - (hi[0] + r), (lo[0] - r) - x1, 0)
        dy = max(y0 - (hi[1] + r), (lo[1] - r) - y1, 0)
        dz = max((lo[2] - r) - ztop, ztop - (hi[2] + r), 0)
        d3 = float(np.sqrt(dx * dx + dy * dy + dz * dz))
        dp = float(np.hypot(dx, dy))
        vert = float(ztop - (hi[2] + r))   # PDU top above the top of the insulated pipe (negative if the pipe is higher)
        if best == 1e9 or (dp, d3) < (best[0], best[1]):
            best = (dp, d3, vert)
    return best


for el in ELEMS:
    if el.is_a('IfcElectricDistributionBoard'):
        nm = el.Name
        x0, x1, y0, y1 = [v for v in PDUS if v[0] == nm][0][1:]
        ps = [r.RelatingPropertyDefinition for r in el.IsDefinedBy if r.RelatingPropertyDefinition.Name == 'Pset_DCM_PDU'][0]
        dp, d3, vert = nearest_chw(x0, x1, y0, y1, PDU_H)
        api('pset.edit_pset', pset=ps, properties={'ClearanceToNearestCHW': vert, 'NearestCHWPlanDistance': dp,
                                                   'NearestCHWDistance3D': d3})

pset(storey, 'Pset_DCM_RouteSummary', {
    'TrayLength': LENGTHS['TRAY'], 'BuswayLength': LENGTHS['BUSWAY'], 'CHWLength': LENGTHS['CHW'],
    'TotalLength': sum(LENGTHS.values()),
    'TrayUnderFloorLength': LENGTHS['TRAY'], 'BuswayUnderFloorLength': LENGTHS['BUSWAY'],
    'CHWUnderFloorLength': LENGTHS['CHW'], 'TrayOverheadLength': 0.0, 'BuswayOverheadLength': 0.0,
    'CHWOverheadLength': 0.0, 'BuswaySupportPitch': SUPPORT_PITCH, 'BuswaySupportCount': sup_n,
    'MinTrayBuswaySeparation': SEP_C2C - TRAY_W / 2.0 - BUS_W / 2.0})

f.createIfcRelContainedInSpatialStructure(gid('contain'), None, 'Storey container', None, ELEMS, storey)

d = os.path.dirname(OUT)
if d:
    os.makedirs(d, exist_ok=True)
# deterministic GlobalIds for every rooted entity (API-created psets/relations get random ones)
for _i, _e in enumerate(sorted(f.by_type('IfcRoot'), key=lambda e: e.id())):
    _h = hashlib.md5(('hall_seed005_d100/root/%d/%s' % (_i, _e.is_a())).encode()).hexdigest()
    _e.GlobalId = ifcopenshell.guid.compress(uuid.UUID(_h).hex)
import re as _re
_txt = f.to_string()
_txt = _re.sub(r"FILE_NAME\('[^']*','[^']*'", "FILE_NAME('%s','2025-01-01T00:00:00'" % os.path.basename(OUT), _txt, count=1)
with open(OUT, 'w') as _fh:
    _fh.write(_txt)

# reconciliation log next to the IFC
rec = [
    'A-301 minimum clear height 2600 mm -> headroom rule; all services routed below finished floor, nothing overhead below 2600',
    'A-301/A-602 finished floor +/-0 = top of access floor panel; structural slab top -600 -> under-floor plenum -600 to -35 used for routing',
    'A-602 access floor panel 35 mm thick, 600 mm tile grid -> access floor covering z -35..0 with voids at columns',
    'A-602 ceiling slab soffit 3050 mm -> columns run from slab top -600 to soffit 3050',
    'F-101/A-602 sprinkler 460 mm clear below every deflector -> no service above finished floor; the smallest vertical clearance from a service top to a deflector within 450 mm in plan is %.1f mm (%s)' % (SPR_MIN_CL[0], SPR_MIN_CL[1]),
    'F-101 %d pendent heads -> %d ceiling heads modelled at deflector %.0f mm and %d heads under the containment roof (A-602) modelled at deflector %.0f mm' % (len(SPRINKLERS), len(SPRINKLERS) - N_SPR_ROOF, DEFLECTOR, N_SPR_ROOF, ROOF_Z - 60.0),
    'S-grid 7200 mm, offset 150 mm from tile grid -> columns at 7050 + 7200k; containment roof split around columns',
    'M-101 column symbol measured at 16 x 15 px between outline stroke centres (about 600 mm at 26.2 px per metre; no dimension printed) -> columns modelled %.0f mm square, the larger and conservative reading; the nearest other solid is %.1f mm from a column face' % (COL_SIZE, _col_gap()),
    'A-602 tray 610 nominal ladder, 635 x 127 outside -> tray solid 635 x 127',
    'E-101 busway 128 W x 147 H -> busway solid 128 x 147',
    'E-101 busway support 1500 mm max (NFPA 70 art. 368) -> supports at 1400 mm max centres',
    'E-101 note 6: 300 mm clear between tray and busway on at least one axis -> parallel tray/busway runs %.0f mm apart centre to centre (%.1f mm clear); routes never cross' % (SEP_C2C, SEP_C2C - TRAY_W / 2.0 - BUS_W / 2.0),
    'Task rule: every row served along >= 80 %% of its length within 2500 mm -> lanes within %.0f mm of row centrelines, sized to >= %.0f %% of the row span and >= %.1f %% of cabinets by count and by length' % (REACH, COVER * 100, COVER_ALT * 100),
    'Task rule: CHW within 2500 mm of every CRAH -> CHW centreline within %.0f mm in plan of each perimeter CRAH and row-B in-row cooler centre, so the distance also stays under 2500 mm in 3D from the unit centre to the under-floor pipe' % CRAH_REACH,
    'Diagnostic 5 (optional drops/terminations) -> not modelled: a drop from the under-floor plenum to a cabinet would pass through the 35 mm access floor panel solid and count as a hard clash; every row is served by lanes within %.0f mm of its centreline instead' % REACH,
    'Diagnostic 1 clearances -> Pset_DCM_Sprinkler ClearanceToTray/Busway/CHW on each head with a service within 450 mm in plan; Pset_DCM_PDU ClearanceToNearestCHW (vertical, PDU top to top of insulated plan-nearest CHW), NearestCHWPlanDistance, NearestCHWDistance3D; Pset_DCM_RouteSummary MinTrayBuswaySeparation',
    'Diagnostic 3 tier assignment -> every route segment carries Pset_DCM_Route BottomElevation, TopElevation and Zone; all segments are below finished floor (tray and busway bottom %.0f mm, CHW centre %.0f mm)' % (TRAY_Z0, CHW_ZC),
    'E-101 note 7: 1800 mm above each PDU dedicated electrical space, no piping -> no CHW above finished floor',
    'E-101 note 8: 900 mm working space at every PDU front -> nothing routed above floor at PDUs',
    'A-602 CHW steel pipe DN100, OD 114.3 mm, insulation 25.4 mm -> pipe solid OD 114.3, clash envelope +25.4 mm',
    'A-601 rack depths 1200/1070 mm, widths 600 (N1 800) -> racks modelled from schedule and plan',
]
with open(os.path.join(d or '.', 'reconciliation.json'), 'w') as fh:
    DETERMINATION = ('Yes: the tray, busway and chilled water are routed clash-free entirely in the under-floor plenum, '
                 'because the overhead band is empty: 460 mm below the 3025 mm deflector leaves only 2565 mm, '
                 'which is below the 2600 mm minimum clear height.')
    json.dump({'model': os.path.basename(OUT), 'determination': DETERMINATION, 'lengths_mm': LENGTHS, 'notes': rec}, fh, indent=1)
print('wrote', OUT, 'elements', len(ELEMS), 'lengths', LENGTHS)
