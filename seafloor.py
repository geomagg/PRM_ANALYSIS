"""Seafloor / bathymetry grid from scattered (x, y, z) points -- ported from
nodesqc (Computation > Fundo do Mar): IDW interpolation on a regular grid,
contour lines by marching squares on that SAME grid, the grid written as an
ENVI raster (plain Python, read back through QGIS's core 'gdal' provider)
and copied to GeoPackage, and the blue depth color ramp.

The math helpers are pure Python (numpy/scipy used only as an optional fast
path for IDW), so they don't depend on QGIS Processing or osgeo/GDAL-Python.
"""
import heapq
import math
import os
import sys
from array import array

# fewer points than this: brute force IDW is fast enough
_IDW_INDEX_MIN_POINTS = 200
_NO_FAST = object()

# default depth ramp: dark at the shallow end (zmin), pale at the deep end
COLOR_DARK = (0, 20, 90)
COLOR_PALE = (180, 220, 255)
DEFAULT_PALETTE = [COLOR_DARK, COLOR_PALE]


# ---------------------------------------------------------------------------
# IDW
# ---------------------------------------------------------------------------
def _idw(cands, x, y, power, k):
    """IDW of the k nearest of `cands` ((x, y, z) list); exact hit -> z."""
    dists = []
    for px, py, pz in cands:
        d2 = (px - x) ** 2 + (py - y) ** 2
        if d2 == 0.0:
            return pz
        dists.append((d2, pz))
    if not dists:
        return None
    nearest = heapq.nsmallest(k, dists, key=lambda t: t[0]) if k else dists
    wsum = zsum = 0.0
    for d2, pz in nearest:
        w = 1.0 / (d2 ** (power / 2.0))
        wsum += w
        zsum += w * pz
    return zsum / wsum if wsum > 0 else None


def _bucketSize(points):
    """About the mean point spacing (never collapses for collinear data)."""
    if len(points) < 2:
        return 1.0
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    extent = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    return max(extent / max(len(points) ** 0.5, 1.0), 1e-6)


def _buildIndex(points, bucket):
    index = {}
    for p in points:
        index.setdefault((int(math.floor(p[0] / bucket)),
                          int(math.floor(p[1] / bucket))), []).append(p)
    return index


def _idwIndexed(index, bucket, x, y, power, k, max_ring):
    """Same result as _idw over all points, scanning only nearby buckets
    (ring search, stops once no farther point can be closer)."""
    bx, by = int(math.floor(x / bucket)), int(math.floor(y / bucket))
    cands = []
    ring = 0
    while ring <= max_ring:
        for gx in range(bx - ring, bx + ring + 1):
            for gy in range(by - ring, by + ring + 1):
                if max(abs(gx - bx), abs(gy - by)) != ring:
                    continue
                pts = index.get((gx, gy))
                if pts:
                    cands.extend(pts)
        if len(cands) >= k:
            kth = heapq.nsmallest(k, ((px - x) ** 2 + (py - y) ** 2
                                      for px, py, _ in cands))[-1]
            safe = ring * bucket
            if kth <= safe * safe:
                break
        ring += 1
    return _idw(cands, x, y, power, k)


def _idwGridFast(points, xs, ys, power, k, progress):
    try:
        import numpy as np
        from scipy.spatial import cKDTree
    except Exception:
        return _NO_FAST
    pts = np.asarray(points, dtype=float)
    kk = int(min(k, len(pts)))
    tree = cKDTree(pts[:, :2])
    gx = np.asarray(xs, dtype=float)
    nx, ny = len(xs), len(ys)
    total = nx * ny
    grid = []
    rows_per_chunk = max(1, 20000 // max(nx, 1))
    for j0 in range(0, ny, rows_per_chunk):
        yy = np.asarray(ys[j0:j0 + rows_per_chunk], dtype=float)
        qx, qy = np.meshgrid(gx, yy)
        d, idx = tree.query(np.column_stack([qx.ravel(), qy.ravel()]), k=kk)
        if kk == 1:
            d, idx = d[:, None], idx[:, None]
        z = pts[idx, 2]
        with np.errstate(divide='ignore'):
            w = 1.0 / np.power(d, power)
        exact = d[:, 0] == 0.0
        w[exact] = 0.0
        w[exact, 0] = 1.0
        vals = ((w * z).sum(axis=1) / w.sum(axis=1)).reshape(len(yy), nx)
        grid.extend(row.tolist() for row in vals)
        if progress is not None and progress(min((j0 + len(yy)) * nx, total),
                                             total) is False:
            return None
    return grid


def idwGrid(points, xs, ys, power=2.0, k=12, progress=None):
    """ Grid (list of rows, grid[j][i] at (xs[i], ys[j])) of IDW values
    (k nearest points, weight 1/d^power). `progress(done, total)` may
    return False to cancel -> None. numpy/scipy if available, otherwise a
    pure-Python bucket index (same result). """
    fast = _idwGridFast(points, xs, ys, power, k, progress)
    if fast is not _NO_FAST:
        return fast
    total = len(xs) * len(ys)
    use_index = len(points) >= _IDW_INDEX_MIN_POINTS
    if use_index:
        bucket = _bucketSize(points)
        index = _buildIndex(points, bucket)
        span = max(max(p[0] for p in points) - min(p[0] for p in points),
                   max(p[1] for p in points) - min(p[1] for p in points), bucket)
        max_ring = min(int(math.ceil(span / bucket)) + 2, 2000)
    grid, done = [], 0
    for y in ys:
        row = []
        for x in xs:
            row.append(_idwIndexed(index, bucket, x, y, power, k, max_ring)
                       if use_index else _idw(points, x, y, power, k))
            done += 1
            if progress is not None and progress(done, total) is False:
                return None
        grid.append(row)
    return grid


# ---------------------------------------------------------------------------
# Contours
# ---------------------------------------------------------------------------
def marchingSquares(grid, xs, ys, level):
    """((x1, y1), (x2, y2)) segments where `grid` crosses `level`."""
    segments = []
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            x0, x1 = xs[i], xs[i + 1]
            y0, y1 = ys[j], ys[j + 1]
            z00, z10 = grid[j][i], grid[j][i + 1]
            z11, z01 = grid[j + 1][i + 1], grid[j + 1][i]
            if None in (z00, z10, z11, z01):
                continue
            case = ((z00 > level) | (z10 > level) << 1
                    | (z11 > level) << 2 | (z01 > level) << 3)
            if case in (0, 15):
                continue

            def interp(pa, za, pb, zb):
                t = 0.5 if zb == za else (level - za) / (zb - za)
                return (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]))

            edge = {
                'b': lambda: interp((x0, y0), z00, (x1, y0), z10),
                'r': lambda: interp((x1, y0), z10, (x1, y1), z11),
                't': lambda: interp((x0, y1), z01, (x1, y1), z11),
                'l': lambda: interp((x0, y0), z00, (x0, y1), z01),
            }
            table = {1: ['lb'], 14: ['lb'], 2: ['br'], 13: ['br'],
                     3: ['lr'], 12: ['lr'], 4: ['rt'], 11: ['rt'],
                     6: ['bt'], 9: ['bt'], 7: ['lt'], 8: ['lt'],
                     5: ['lt', 'br'], 10: ['lb', 'rt']}
            for a, b in table[case]:
                pa, pb = edge[a](), edge[b]()
                if math.hypot(pa[0] - pb[0], pa[1] - pb[1]) > 1e-9:
                    segments.append((pa, pb))
    return segments


def chainSegments(segments, tol=1e-6):
    """Join segments sharing endpoints into polylines (point lists)."""
    def key(pt):
        return (round(pt[0] / tol), round(pt[1] / tol))

    ends = {}
    for idx, (a, b) in enumerate(segments):
        ends.setdefault(key(a), []).append(idx)
        ends.setdefault(key(b), []).append(idx)
    used = [False] * len(segments)
    chains = []
    for start in range(len(segments)):
        if used[start]:
            continue
        used[start] = True
        chain = list(segments[start])
        for at_end in (True, False):
            extended = True
            while extended:
                extended = False
                k = key(chain[-1] if at_end else chain[0])
                for idx in ends.get(k, []):
                    if used[idx]:
                        continue
                    sa, sb = segments[idx]
                    nxt = sb if key(sa) == k else sa if key(sb) == k else None
                    if nxt is None:
                        continue
                    used[idx] = True
                    if at_end:
                        chain.append(nxt)
                    else:
                        chain.insert(0, nxt)
                    extended = True
                    break
        chains.append(chain)
    return chains


# ---------------------------------------------------------------------------
# Raster output
# ---------------------------------------------------------------------------
def writeEnviGrid(path, grid, xs, ys, cell_size, nodata=-9999.0, crs_wkt=None):
    """ Write `grid` (ys increasing south->north, None = no data) as a
    32-bit float little-endian ENVI raster: `path` (.bin) + `.hdr`. """
    flat = array('f')
    for j in range(len(ys) - 1, -1, -1):          # north row first
        flat.extend(nodata if v is None else v for v in grid[j])
    if sys.byteorder != 'little':
        flat.byteswap()
    with open(path, 'wb') as f:
        flat.tofile(f)
    hdr = os.path.splitext(path)[0] + '.hdr'
    with open(hdr, 'w') as f:
        f.write("ENVI\ndescription = {PRM bathymetry}\n")
        f.write("samples = %d\nlines = %d\nbands = 1\n" % (len(xs), len(ys)))
        f.write("header offset = 0\nfile type = ENVI Standard\n")
        f.write("data type = 4\ninterleave = bsq\nbyte order = 0\n")
        f.write("data ignore value = %r\n" % nodata)
        f.write("map info = {Arbitrary, 1.0000, 1.0000, %r, %r, %r, %r}\n"
                % (xs[0] - cell_size / 2.0, ys[-1] + cell_size / 2.0,
                   cell_size, cell_size))
        if crs_wkt:
            f.write("coordinate system string = {%s}\n" % crs_wkt)
    if crs_wkt:
        with open(os.path.splitext(path)[0] + '.prj', 'w') as f:
            f.write(crs_wkt)
    return hdr


def writeRasterLayerAsGpkg(raster_layer, gpkg_path, table_name=None):
    """Copy a single-band QgsRasterLayer into a GeoPackage raster."""
    from qgis.core import QgsRasterPipe, QgsRasterFileWriter
    try:
        provider = raster_layer.dataProvider()
        pipe = QgsRasterPipe()
        if not pipe.set(provider.clone()):
            return False
        writer = QgsRasterFileWriter(gpkg_path)
        writer.setOutputFormat('GPKG')
        if table_name:
            writer.setCreateOptions(['RASTER_TABLE=%s' % table_name])
        err = writer.writeRaster(pipe, provider.xSize(), provider.ySize(),
                                 provider.extent(), provider.crs())
        return err == QgsRasterFileWriter.NoError
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------
def paletteColorAt(palette, t):
    t = min(max(t, 0.0), 1.0)
    n = len(palette)
    if n == 1:
        return tuple(palette[0])
    seg = 1.0 / (n - 1)
    idx = min(int(t / seg), n - 2)
    lt = (t - idx * seg) / seg
    c0, c1 = palette[idx], palette[idx + 1]
    return tuple(int(round(c0[i] + lt * (c1[i] - c0[i]))) for i in range(3))


# Named ramps (anchors evenly spread from the shallow end to the deep end)
PALETTES = {
    'Azul (padrao)': DEFAULT_PALETTE,
    'Oceano (verde-azulado)': [(0, 40, 45), (170, 235, 225)],
    'Terra (marrom-areia)': [(60, 35, 15), (235, 220, 175)],
    'Espectral (arco-iris)': [(30, 30, 120), (0, 130, 200), (0, 160, 90),
                              (230, 200, 30), (200, 40, 30)],
    'Cinza': [(25, 25, 25), (235, 235, 235)],
}
DEFAULT_PALETTE_NAME = 'Azul (padrao)'


def colorStops(zmin, zmax, palette=None, invert=False, interval=None):
    """ (value, (r, g, b)) stops of the ramp between zmin and zmax: just
    zmin/mid/zmax, or one stop every `interval` (m) when given. """
    palette = list(palette or DEFAULT_PALETTE)
    if invert:
        palette.reverse()
    if zmax <= zmin:
        return [(zmin, tuple(palette[0])), (zmax, tuple(palette[-1]))]
    if interval and interval > 0 and (zmax - zmin) / interval <= 500:
        levels = [zmin]
        lv = math.floor(zmin / interval) * interval + interval
        while lv < zmax - 1e-9:
            if lv > zmin + 1e-9:
                levels.append(lv)
            lv += interval
        levels.append(zmax)
    else:
        levels = [zmin, (zmin + zmax) / 2.0, zmax]
    return [(lv, paletteColorAt(palette, (lv - zmin) / (zmax - zmin)))
            for lv in levels]


def levels(zmin, zmax, interval):
    """Contour levels (multiples of `interval`) inside [zmin, zmax]."""
    out = []
    lv = math.ceil(zmin / interval) * interval
    while lv <= zmax + 1e-9:
        out.append(round(lv, 6))
        lv += interval
    return out


def autoCellSize(xmin, xmax, ymin, ymax):
    return max(round(max(xmax - xmin, ymax - ymin, 1.0) / 60.0, 1), 0.1)


def autoInterval(zmin, zmax):
    return max(round((zmax - zmin) / 10.0, 1), 0.1)


def colorAtValue(stops, v):
    """Color of value `v` on the interpolated ramp given by `stops`."""
    if v <= stops[0][0]:
        return tuple(stops[0][1])
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if v <= b:
            t = 0.0 if b <= a else (v - a) / (b - a)
            return tuple(int(round(ca[i] + t * (cb[i] - ca[i]))) for i in range(3))
    return tuple(stops[-1][1])


def downsampledDims(w, h, max_cells):
    """(w, h) shrunk proportionally so that w*h <= max_cells."""
    if w * h <= max_cells:
        return w, h
    f = (max_cells / float(w * h)) ** 0.5
    return max(int(w * f), 2), max(int(h * f), 2)
