#!/usr/bin/env python3
"""Data hall hall_seed000_d000: coordinated MEP model (IFC4), built from drawing set A-101..F-101.
All values read off the sheets are baked in below as literals (mm, FF = 0, x east, y north,
origin = south-west interior corner of the hall)."""
import sys, os, math
import numpy as np
import ifcopenshell, ifcopenshell.api, ifcopenshell.guid
from ifcopenshell.api import run

HALL_X, HALL_Y = 27000.0, 21000.0
SOFFIT, FF, SLAB_TOP = 3600.0, 0.0, -900.0          # A-301 callouts
DEFLECTOR = 3346.0                                   # A-301: deflector plane 254 below soffit
RACK_H, RACK_W, RACK_D = 2000.0, 600.0, 1200.0
ROOF_Z0, ROOF_T = 2010.0, 50.0
COL_SIZE = 700.0   # A-101 column square ~9 px = ~690 mm; modelled 700 (conservative)
COLUMNS = [(8400, 16800), (16800, 16800), (25200, 16800), (8400, 8400), (16800, 8400), (25200, 8400)]
# rows: plan-y centre (north-up), facing
ROWS = {'A': (16800, 'N'), 'B': (13800, 'S'), 'C': (11400, 'N'), 'D': (8400, 'S'), 'E': (6000, 'N'), 'F': (3000, 'S')}
TILES = {
 'A': 'wwwggggtgggggwktwyygKggggggwktggggwwwowwwwwww',
 'B': 'wwwggggtggggggKtwyyggggggwtgggggwwwowwwwwwwww',   # A-101 top strip (label boxes mask the band centre)
 'C': 'wwwggggtggggKKKgKyygggggggwtgggggwwwowwwwwwww',
 'D': 'wwwgggtggggggwwtwyygggggTwggwggggwwOwwwwwwkww',   # A-101 top strip (label boxes mask the band centre)
 'E': 'wwwggggtggggggKKTyygggggggwtgggggwwwowwwwwwww',
 'F': 'wwwggggtggggKggTTyyggggggwtgggggwwwowwwwwwww'}
PDUS = [(22430, 16979), (21440, 13511), (22011, 11586), (21630, 8156), (22011, 6174), (21440, 2725)]   # E-101
PDU_S, PDU_H = 800.0, 1900.0
CRAHS = [(1220, 418), (9629, 418), (17447, 418), (25837, 418)]   # M-101 perimeter CRAHs
CRAH_W, CRAH_D, CRAH_H = 1200.0, 840.0, 1900.0
HEADS = [(1500 + 3000 * i, 1500 + 3000 * j, DEFLECTOR) for i in range(9) for j in range(7)]
AISLES = [(12000, 13200), (6600, 7800)]   # contained cold aisles B/C and D/E (y range)
ROW_X0, ROW_X1 = 1800.0, 20400.0
for (y0, y1) in AISLES:
    for k in range(8):
        HEADS.append((3000 + 2400 * k, (y0 + y1) / 2, 1900.0))
ENTRY = (0.0, 9870.0)   # M-101 / E-101 entry circles on west wall (px y 476.5 / 486 -> 9870 mm north-up)
# services: (name, class, predefined, width, height, z-centre, round?)
SERV = {
 'TRAY':  dict(cls='IfcCableCarrierSegment', pre='CABLETRAYSEGMENT', w=683.0, h=127.0, z=-150.0),   # A-602 section 683 x 127
 'BUSWAY': dict(cls='IfcCableSegment', pre='BUSBARSEGMENT', w=128.0, h=147.0, z=-650.0),   # A-602 section 128 x 147
 'CHW':   dict(cls='IfcPipeSegment', pre='RIGIDSEGMENT', d=114.3, ins=25.4, z=-350.0),   # A-602 OD 114.3, insulation 25.4
}
XT = 1800.0          # west trunk x = first rack tile edge (tile 3) of every row
# chosen so that >= 83 % of each row is served by length, by unit count and by unit footprint (row A/D racks govern)
X_END = {'AB': 18400.0, 'CD': 18400.0, 'EF': 17150.0}
# row-pair lines (y), per service; design reach <= 2420 mm from each row centre (limit 2500)
LINE_Y = {'TRAY':   {'AB': 14380.0, 'CD': 9870.0, 'EF': 5420.0},
          'BUSWAY': {'AB': 14470.0, 'CD': 9870.0, 'EF': 5330.0},
          'CHW':    {'AB': 14410.0, 'CD': 9870.0, 'EF': 3610.0}}
# plan reach to outer rows: tray 2420, busway 2330, CHW 2390 mm, so the 3D reach from each centreline
# to the row centreline at finished floor is also <= 2425 mm (tray 2424.6, busway 2419.0, CHW 2415.5)
CRAH_REACH = 2400.0  # design reach to CRAH centre (limit 2500)


def routes():
    """Axis-aligned centreline segments (axis, fixed coord, a0, a1); every junction is a shared end point."""
    out = {}
    for s in SERV:
        yab, ycd, yef = LINE_Y[s]['AB'], LINE_Y[s]['CD'], LINE_Y[s]['EF']
        segs = [('x', ycd, ENTRY[0], XT), ('x', ycd, XT, X_END['CD']),
                ('y', XT, ycd, yab), ('x', yab, XT, X_END['AB']),
                ('y', XT, yef, ycd)]
        if s != 'CHW':
            segs.append(('x', yef, XT, X_END['EF']))
        else:
            # reach CRAH-01 by extending the trunk south
            c1 = CRAHS[0]; dx = abs(c1[0] - XT)
            ylo = c1[1] + math.sqrt(CRAH_REACH ** 2 - dx ** 2)
            segs.append(('y', XT, ylo, yef))
            # E/F line split at the CRAH-02 drop; at CRAH-03 the pipe turns down to the 45 deg reach
            # level of CRAH-04 and runs east on it, so one monotone path serves CRAH-03 and CRAH-04
            c2, c3, c4 = CRAHS[1], CRAHS[2], CRAHS[3]; a = CRAH_REACH / math.sqrt(2)
            xe = c4[0] - a; yd4 = c4[1] + a
            xt3 = max(X_END['EF'], c3[0])
            segs.append(('x', yef, XT, c2[0]))
            segs.append(('x', yef, c2[0], xt3))
            segs.append(('y', c2[0], c2[1] + CRAH_REACH, yef))
            segs.append(('y', xt3, yd4, yef))
            segs.append(('x', yd4, xt3, xe))
        out[s] = segs
    return out

def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'model.ifc')
    f = run('project.create_file', version='IFC4')
    proj = run('root.create_entity', f, ifc_class='IfcProject', name='Data Hall hall_seed000_d000')
    run('unit.assign_unit', f, length={'is_metric': True, 'raw': 'MILLIMETRE'})
    ctx = run('context.add_context', f, context_type='Model')
    body = run('context.add_context', f, context_type='Model', context_identifier='Body', target_view='MODEL_VIEW', parent=ctx)
    site = run('root.create_entity', f, ifc_class='IfcSite', name='Site')
    bld = run('root.create_entity', f, ifc_class='IfcBuilding', name='Building')
    sto = run('root.create_entity', f, ifc_class='IfcBuildingStorey', name='Data Hall Level')
    run('aggregate.assign_object', f, relating_object=proj, products=[site])
    run('aggregate.assign_object', f, relating_object=site, products=[bld])
    run('aggregate.assign_object', f, relating_object=bld, products=[sto])
    for e in (site, bld, sto):
        run('geometry.edit_object_placement', f, product=e)
    elems = []

    def place(el, M):
        run('geometry.edit_object_placement', f, product=el, matrix=M)

    def mk(cls, name, pre=None, ot=None):
        el = run('root.create_entity', f, ifc_class=cls, name=name, predefined_type=pre)
        if ot: el.ObjectType = ot
        elems.append(el); return el

    def solid(profile, depth):
        ax = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0., 0., 0.)))
        ex = f.createIfcExtrudedAreaSolid(profile, ax, f.createIfcDirection((0., 0., 1.)), float(depth))
        return ex

    def rect(xd, yd):
        return f.createIfcRectangleProfileDef('AREA', None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0., 0.))), float(xd), float(yd))

    def setrep(el, items):
        rep = f.createIfcShapeRepresentation(body, 'Body', 'SweptSolid', items)
        run('geometry.assign_representation', f, product=el, representation=rep)

    def box(el, cx, cy, z0, xd, yd, h, rot=0.0):
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        M = np.array([[c, -s, 0, cx / 1000.], [s, c, 0, cy / 1000.], [0, 0, 1, z0 / 1000.], [0, 0, 0, 1.]])
        place(el, M)
        setrep(el, [solid(rect(xd, yd), h)])

    def pset(el, name, props):
        ps = run('pset.add_pset', f, product=el, name=name)
        run('pset.edit_pset', f, pset=ps, properties=props)

    # access floor
    # A-602: access floor panel 35 thick; split into rectangles that stop at the column faces so the
    # full-height columns pass through the floor without any solid overlap
    h = COL_SIZE / 2
    ycut = sorted(set([0.0, HALL_Y] + [c[1] - h for c in COLUMNS] + [c[1] + h for c in COLUMNS]))
    xcut = sorted(set([0.0, HALL_X] + [c[0] - h for c in COLUMNS] + [c[0] + h for c in COLUMNS]))
    pieces = []
    for ya, yb in zip(ycut[:-1], ycut[1:]):
        band_cols = [c for c in COLUMNS if c[1] - h < (ya + yb) / 2 < c[1] + h]
        if not band_cols:
            pieces.append((0.0, HALL_X, ya, yb)); continue
        xs = [0.0]
        for c in sorted(band_cols):
            xs += [c[0] - h, c[0] + h]
        xs.append(HALL_X)
        for k in range(0, len(xs), 2):
            if xs[k + 1] > xs[k]: pieces.append((xs[k], xs[k + 1], ya, yb))
    for k, (xa, xb, ya, yb) in enumerate(pieces):
        fl = mk('IfcCovering', 'Access Floor %02d' % (k + 1), 'FLOORING')
        box(fl, (xa + xb) / 2, (ya + yb) / 2, -35.0, xb - xa, yb - ya, 35.0)
        pset(fl, 'Pset_DCM_AccessFloor', {'TopElevation': 0.0, 'PlenumDepth': 900.0, 'TileSize': 600.0})
    for i, (x, y) in enumerate(COLUMNS):
        c = mk('IfcColumn', 'C%02d' % (i + 1), 'COLUMN')
        box(c, x, y, SLAB_TOP, COL_SIZE, COL_SIZE, SOFFIT - SLAB_TOP)
        pset(c, 'Pset_DCM_Column', {'Size': COL_SIZE, 'Height': SOFFIT - SLAB_TOP})
    def hits_col(x0, x1, y0, y1):
        for (cx, cy) in COLUMNS:
            if x0 < cx + COL_SIZE / 2 and x1 > cx - COL_SIZE / 2 and y0 < cy + COL_SIZE / 2 and y1 > cy - COL_SIZE / 2: return True
        return False
    nr = 0
    for r, (yc, fac) in ROWS.items():
        for i, ch in enumerate(TILES[r]):
            x0 = 600.0 * i
            if hits_col(x0, x0 + 600, yc - 600, yc + 600): continue
            rot = 0.0 if fac == 'N' else 180.0
            if ch in 'gK':
                nr += 1
                e = mk('IfcFurniture', 'RACK-%s%02d' % (r, i), 'USERDEFINED', 'Rack')
                box(e, x0 + 300, yc, 0.0, RACK_W, RACK_D, RACK_H, rot)
                pset(e, 'Pset_DCM_Rack', {'Row': r, 'Facing': fac, 'Tile': i})
            elif ch in 'tT':
                e = mk('IfcUnitaryEquipment', 'CU-%s%02d' % (r, i), 'USERDEFINED', 'InRowCooler')
                box(e, x0 + 300, yc, 0.0, RACK_W, RACK_D, RACK_H, rot)
                pset(e, 'Pset_DCM_CRAH', {'Row': r, 'Facing': fac, 'Tile': i})
    for i, (x, y) in enumerate(CRAHS):
        e = mk('IfcUnitaryEquipment', 'CRAH-%02d' % (i + 1), 'USERDEFINED', 'CRAH')
        box(e, x, y, 0.0, CRAH_W, CRAH_D, CRAH_H)
        pset(e, 'Pset_DCM_CRAH', {'Tag': 'CRAH-%02d' % (i + 1), 'Perimeter': True})
    for i, (x, y) in enumerate(PDUS):
        e = mk('IfcElectricDistributionBoard', 'PDU-%s' % 'ABCDEF'[i], 'USERDEFINED', 'PDU')
        box(e, x, y, 0.0, PDU_S, PDU_S, PDU_H)
        pset(e, 'Pset_DCM_PDU', {'Row': 'ABCDEF'[i], 'DedicatedSpace': 1800.0})
    for i, (y0, y1) in enumerate(AISLES):
        e = mk('IfcBuildingElementProxy', 'CONTAINMENT-ROOF-%d' % (i + 1), 'USERDEFINED', 'ContainmentRoof')
        box(e, (ROW_X0 + ROW_X1) / 2, (y0 + y1) / 2, ROOF_Z0, ROW_X1 - ROW_X0, y1 - y0, ROOF_T)
        pset(e, 'Pset_DCM_Containment', {'Type': 'ColdAisleRoof', 'Elevation': ROOF_Z0})
    for i, (x, y, z) in enumerate(HEADS):
        # F-101 draws grid heads at (16500, 16500) and (25500, 16500) on the face of columns C02/C03;
        # a head solid there would sit 50 mm inside the 700 mm column, so such a head is moved the least
        # distance (along x or y) to stand 5 mm clear of the column face (65 mm shift)
        for (cx, cy) in COLUMNS:
            hc = COL_SIZE / 2 + 10.0 + 5.0
            if abs(x - cx) < hc and abs(y - cy) < hc:
                opts = [(abs(x - (cx - hc)), cx - hc, y), (abs(x - (cx + hc)), cx + hc, y),
                        (abs(y - (cy - hc)), x, cy - hc), (abs(y - (cy + hc)), x, cy + hc)]
                _, x, y = min(opts)
        e = mk('IfcFireSuppressionTerminal', 'SPK-%03d' % (i + 1), 'SPRINKLER')
        box(e, x, y, z, 20.0, 20.0, 60.0)
        pset(e, 'Pset_DCM_Sprinkler', {'DeflectorElevation': z, 'KeepClear': 460.0})
    nseg = 0
    for s, segs in routes().items():
        p = SERV[s]
        for k, (ax, fixed, a0, a1) in enumerate(segs):
            nseg += 1
            e = mk(p['cls'], '%s-%02d' % (s, k + 1), p['pre'], p.get('ot'))
            L = a1 - a0
            if ax == 'x':
                M = np.array([[0, 0, 1, a0 / 1000.], [1, 0, 0, fixed / 1000.], [0, 1, 0, p['z'] / 1000.], [0, 0, 0, 1.]])
            else:
                M = np.array([[-1, 0, 0, fixed / 1000.], [0, 0, 1, a0 / 1000.], [0, 1, 0, p['z'] / 1000.], [0, 0, 0, 1.]])
            place(e, M)
            if 'd' in p:
                prof = f.createIfcCircleProfileDef('AREA', None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0., 0.))), p['d'] / 2)
            else:
                prof = rect(p['w'], p['h'])
            setrep(e, [solid(prof, L)])
            pset(e, 'Pset_DCM_Route', {'Service': s, 'Elevation': p['z'], 'Insulation': p.get('ins', 0.0), 'Segment': k + 1, 'Location': 'UnderFloor'})
    # containment built directly (deterministic order); storey/building/site placements are identity,
    # so placing each element relative to the storey keeps its world coordinates unchanged
    f.createIfcRelContainedInSpatialStructure(ifcopenshell.guid.new(), None, 'Data Hall contents', None, elems, sto)
    for e in elems:
        e.ObjectPlacement.PlacementRelTo = sto.ObjectPlacement
    ua = f.by_type('IfcUnitAssignment')[0]
    ua.Units = sorted(ua.Units, key=lambda u: u.id())
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    import uuid  # deterministic GlobalIds: same input -> identical file content
    for k, e in enumerate(sorted(f.by_type('IfcRoot'), key=lambda e: e.id())):
        e.GlobalId = ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_URL, f'hall_seed000_d000/{e.is_a()}/{e.id()}').hex)
    f.write(path)
    # deterministic header: pin the FILE_NAME time stamp written by ifcopenshell
    import re
    with open(path, encoding='utf-8') as fh:
        txt = fh.read()
    txt = re.sub(r"(FILE_NAME\('[^']*',')[^']*(')", r"\g<1>2026-01-01T00:00:00\g<2>", txt, count=1)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(txt)
    print('wrote', path, 'racks', nr, 'segments', nseg)

if __name__ == '__main__':
    main()
