# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy", "scipy", "scikit-image"]
# ///
"""Sculpts the stylised character + camera path and writes web/public/models/me.glb.

Run from anywhere:  uv run blender/build_me.py [out.glb]
Solid parts are signed-distance functions (negative = inside) turned into meshes; hair, brows and
lashes are small tapered tubes planted on them. Units match the scene (+y up, +z front).
"""
import json, struct, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from skimage.measure import marching_cubes

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "web/public/models/me.glb"

SKIN, SKIN_WARM, SKIN_DEEP = "#6d462f", "#7c432e", "#3a2016"
LIP_UP, LIP_LOW = "#5c3528", "#754637"
HAIR, HOODIE, CORD = "#1a1310", "#1d3d45", "#8a6a3e"
EYE_C = np.array([.108, .468, .134])
EYE_R = .072
LID = .0085      # eyelid thickness
BOX = 1.1        # positions are stored as int16 fractions of this
LIFT = .072      # raises the hoodie: shorter neck
rng = np.random.default_rng(7)


# ---------- helpers ----------
def rgb(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)

def ss(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)

def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)

def smax(a, b, k):
    return -smin(-a, -b, k)

def ell(p, c, r):
    q = p - np.array(c)
    r = np.array(r)
    k0 = np.linalg.norm(q / r, axis=-1)
    k1 = np.linalg.norm(q / r ** 2, axis=-1)
    return k0 * (k0 - 1) / np.maximum(k1, 1e-6)

def cap(p, a, b, ra, rb=None):
    a, b = np.array(a), np.array(b)
    rb = ra if rb is None else rb
    h = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return np.linalg.norm(p - a - h[..., None] * (b - a), axis=-1) - (ra + (rb - ra) * h)

def mirror(p):
    return np.stack([np.abs(p[..., 0]), p[..., 1], p[..., 2]], -1)

def wave(p, f, s=0.0):
    x, y, z = p[..., 0] * f, p[..., 1] * f, p[..., 2] * f
    return (np.sin(x + 1.7 * np.sin(y * .7 + s)) + np.sin(y * 1.1 + 1.3 * np.sin(z * .9 + s)) + np.sin(z + 1.5 * np.sin(x * .8 + s))) / 3


def blob(p, c, r):
    """Soft brush: 1 at c, fading out over radii r."""
    return np.exp(-(((p - np.array(c)) / np.array(r)) ** 2).sum(-1))


# ---------- sculpt ----------
def skull(p):
    """Head without features; the hair thickness is measured from here."""
    d = ell(p, (0, .600, -.040), (.226, .232, .245))
    d = smin(d, ell(p, (0, .575, .050), (.198, .185, .168)), .08)       # rounded forehead
    d = smin(d, ell(p, (0, .400, .045), (.214, .250, .178)), .08)       # face
    d = smin(d, ell(p, (0, .262, .045), (.170, .130, .150)), .08)       # jaw
    return smin(d, ell(p, (0, .172, .122), (.078, .060, .072)), .09)    # chin

MOUTH = (.258, .080)   # height, half width
def mouth(p):
    """u along the mouth (+-1 at the corners), v above the parting, lip heights there."""
    u = p[..., 0] / MOUTH[1]
    a = np.minimum(np.abs(u), 1)
    v = p[..., 1] - MOUTH[0] - .0155 * u ** 2 + .003 * np.exp(-(u / .22) ** 2) - .002 * u
    up = .030 * (1 - a ** 2.1) ** .9 - .0050 * np.exp(-(u / .15) ** 2)
    lo = .035 * (1 - a ** 2.3) ** .9
    return u, v, up, lo

def pillow(t, peak):
    """Lip cross-section from the parting (0) to the outer edge (1); stays full where the lips touch."""
    return np.where(t < peak, 1 - .45 * (1 - t / peak) ** 2, np.clip(1 - ((t - peak) / (1 - peak)) ** 2, 0, 1))

def skin(p):
    m = mirror(p)
    d = skull(p)
    d = smin(d, cap(p, (0, .16, -.055), (0, -.16, -.070), .112, .116), .06)
    d = smin(d, cap(m, (.100, .22, -.035), (.022, -.13, .028), .018, .016), .035)   # neck muscle
    # soft forms
    d = d - .020 * blob(m, (.128, .385, .150), (.062, .055, .10))       # cheeks, lifted by the smile
    d = d - .010 * blob(m, (.115, .555, .190), (.065, .026, .08))       # brow
    d = d - .016 * blob(p, (0, .255, .210), (.090, .075, .08))          # muzzle
    d = d + .016 * blob(m, (.068, .490, .215), (.028, .036, .06))       # inner eye corner
    d = d + .004 * blob(m, (.112, .285, .190), (.016, .040, .08))       # smile fold
    d = d + .005 * blob(p, (0, .197, .200), (.050, .014, .08))          # under the lip
    # nose: one soft form, broad at the wings
    n = cap(p, (0, .510, .196), (0, .374, .246), .021, .032)
    n = smin(n, ell(p, (0, .360, .254), (.037, .031, .035)), .035)
    n = smin(n, ell(m, (.040, .351, .224), (.025, .022, .032)), .026)
    n = smax(n, -ell(m, (.023, .328, .243), (.011, .007, .013)), .012)
    d = smin(d, n, .034)
    d = d + .0025 * blob(p, (0, .312, .235), (.008, .018, .05))         # philtrum
    # lips: two pillows pressed together
    u, v, up, lo = mouth(p)
    front_ = ss(.10, .16, p[..., 2])
    t = v / np.maximum(up, 1e-4)
    d = d - front_ * .015 * np.sqrt(np.clip(up / .030, 0, 1)) * pillow(t, .38) * (v > 0)
    t = -v / np.maximum(lo, 1e-4)
    d = d - front_ * .0155 * np.sqrt(np.clip(lo / .035, 0, 1)) * pillow(t, .46) * (v <= 0)
    d = d + front_ * .0045 * np.exp(-(v / .0028) ** 2) * ss(1.12, .9, np.abs(u))
    d = d + .008 * blob(m, (MOUTH[1] + .004, MOUTH[0] + .0165, .200), (.012, .013, .05))   # tucked corners
    # ears
    e = m - np.array([.222, .440, -.030])
    c, s = np.cos(.52), np.sin(.52)
    e = np.stack([e[..., 0] * c + e[..., 2] * s, e[..., 1] + .12 * e[..., 2], -e[..., 0] * s + e[..., 2] * c], -1)
    ear = ell(e, (.012, .012, 0), (.022, .070, .047))
    ear = smin(ear, ell(e, (.006, -.052, .010), (.018, .026, .024)), .02)
    ear = smax(ear, -ell(e, (.036, .016, .004), (.024, .052, .034)), .007)             # rim stands round a hollow
    ear = smin(ear, cap(e, (.010, .044, .004), (.013, .012, -.013), .006, .009), .010)  # inner fold
    ear = smin(ear, cap(e, (.013, .012, -.013), (.013, -.026, -.004), .009, .008), .010)
    ear = smax(ear, -ell(e, (.022, -.006, .012), (.017, .020, .014)), .008)             # bowl
    ear = smin(ear, ell(e, (.012, -.006, .032), (.012, .017, .010)), .012)
    d = smin(d, ear, .020)
    # eyelids: a shell over the eyeball, opened with an almond slot; upper lid covers the top of the iris
    q = m - EYE_C
    r = np.linalg.norm(q, axis=-1)
    d = smax(d, -ell(q, (0, 0, .035), (.072, .046, .075)), .03)         # clear the face from in front of the lids
    d = smin(d, r - EYE_R - LID, .024)
    top, bot = lid_gap(q)
    d = d + .0050 * np.exp(-((top - .0165) / .0050) ** 2) * ss(.072, .045, np.abs(q[..., 0])) * (q[..., 2] > 0)   # crease
    slot = np.maximum(np.maximum(top, bot), np.maximum(.012 - q[..., 2], np.abs(q[..., 0] + .002) - .058))
    d = smax(d, -slot, .004)
    return smax(d, EYE_R + .0010 - r, .0015)

def lid_line(x, upper):
    """Height of the lid edge above the eye centre at offset x (outer corner sits a little higher)."""
    u = np.clip((x + .002) / .060, -1, 1)
    if upper:
        return .08 * x + .0235 * (1 - np.abs(u) ** 2.3) ** .8
    return .08 * x - .0265 * (1 - np.abs(u) ** 2.1) ** .85

def lid_gap(q):
    return q[..., 1] - lid_line(q[..., 0], True), lid_line(q[..., 0], False) - q[..., 1]

def hair_edge(p):
    """Positive where hair grows: rounded hairline, temples, sideburns, round the ears, nape."""
    m = mirror(p)
    x, y, z = m[..., 0], p[..., 1], p[..., 2]
    top = (y - .728 + 1.0 * x ** 2) * .9
    side = np.interp(y, [.36, .44, .52, .60, .68, .74], [.020, .040, .080, .112, .125, .110]) - z
    s = smax(top, side, .05)
    s = smin(s, ell(m, (.235, .425, -.040), (.080, .080, .056)), .02)
    return smin(s, y - .365 + 1.0 * np.clip(-.03 - z, 0, .15), .03)

def hair(p):
    s = hair_edge(p)
    y = p[..., 1]
    thick = .014 + .042 * ss(.36, .60, y) + .032 * ss(.62, .90, y)
    t = -.012 + (thick + .012) * ss(-.030, .125, s) ** .8
    lump = .010 * wave(p, 34) + .005 * wave(p, 75, 2)
    return np.maximum(skull(p) - t - lump * ss(0, .06, s) * ss(.36, .55, y), -.012 - s)

def folds(p):
    """Cloth creases: soft swells with sharper valleys, slanting down from the shoulder."""
    x = np.abs(p[..., 0])
    a = np.abs(wave(np.stack([p[..., 0] * .8, p[..., 1] - .8 * x, p[..., 2] * .8], -1), 11, 1))
    b = np.abs(wave(np.stack([p[..., 0] + .3, p[..., 1] * .9 + .5 * x, p[..., 2]], -1), 21, 3))
    arm = ss(.22, .36, x)
    return (.010 + .008 * arm) * (np.sqrt(a + .07) - .6) + (.003 + .005 * arm) * (np.sqrt(b + .08) - .6)

CREASES = [((.285, -.40), (.12, -.47)), ((.285, -.43), (.16, -.60)), ((.17, -.25), (.245, -.40)), ((.29, -.47), (.21, -.72)),
           ((.30, -.47), (.44, -.42)), ((.31, -.56), (.45, -.50)), ((.33, -.66), (.46, -.62)), ((.34, -.74), (.47, -.76))]

def creases(p):
    """Hand-placed drapery: rolls of cloth pulled from the armpits, a little different on each side."""
    x = np.abs(p[..., 0])
    q = np.stack([x, p[..., 1] + .025 * np.sign(p[..., 0]) * ss(.02, .1, x)], -1)
    d = 0
    for a, b in np.array(CREASES):
        h = np.clip((q - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
        r = np.linalg.norm(q - a - h[..., None] * (b - a), axis=-1)
        d = d + .013 * np.exp(-(r / (.014 + .016 * h)) ** 2) * (1 - h) ** .7        # fades as it leaves the armpit
    return d

def body(p):
    m = mirror(p)
    d = ell(p, (0, -.66, -.055), (.325, .50, .205))
    d = smin(d, cap(m, (0, -.205, -.080), (.290, -.330, -.080), .120, .100), .09)
    d = smin(d, cap(m, (.325, -.345, -.080), (.430, -1.05, -.02), .100, .100), .035)
    d = d + .7 * folds(p) * ss(-.16, -.32, p[..., 1]) - creases(p)
    d = d + .004 * np.exp(-((m[..., 0] - .275 - .10 * (p[..., 1] + .35) ** 2) / .004) ** 2)   # sleeve seam
    v = -.215 + 1.05 * m[..., 0]                                         # V neckline
    d = smax(d, -smax(v - p[..., 1], .02 - p[..., 2], .02), .01)
    return smax(d, -cap(p, (0, .3, -.060), (0, -.24, -.040), .124), .012)

def hood(p):
    m = mirror(p)
    x, y, z = m[..., 0], p[..., 1], p[..., 2]
    # outside: a slumped bag that narrows to a rounded point between the shoulder blades
    o = ell(p, (0, -.120, -.165), (.232, .125, .165))
    o = smin(o, ell(p, (0, -.255, -.240), (.150, .150, .075)), .08)
    o = smin(o, ell(p, (0, -.385, -.255), (.060, .075, .045)), .08)
    swag = y + .33 * np.sqrt(x ** 2 + .004) * -1 + .10                   # folds hang like a cowl from both sides
    o = o + .012 * (np.sqrt(np.abs(np.sin(swag * 27 + 1.3 * np.sin(swag * 13 + 5 * p[..., 0]) + .8 * np.sin(p[..., 0] * 11))) + .07) - .7) * ss(-.10, -.20, z) * ss(.215, .10, x)
    # inside: open towards the neck, so you can look into the pouch
    i = ell(p, (0, -.020, -.150), (.205, .150, .155))
    o = smin(o, smin(lapel(p, 1), lapel(p, -1), .003), .035)
    d = smax(o, -i, .012)
    rim = y + .020 + .16 * np.clip(-z - .1, 0, 1)                        # dips at the back
    d = smax(d, rim, .030) + .0030 * np.exp(-((rim + .034) / .0055) ** 2)   # hem stitching
    return smax(d, -cap(p, (0, .3, -.060), (0, -.24, -.040), .124), .016)

def lapel(p, s):
    """One side of the hood opening coming over the collarbone; the wearer's left crosses on top."""
    q = p * [s, 1, 1]
    out = .014 if s > 0 else 0
    a, b, c = (.172, -.105, -.140), (.140, -.135, .035), (-.024, -.300, .066 + out)
    return smin(cap(q, a, b, .070, .056), cap(q, b, c, .056, .026), .05)

def hoodie(p):
    p = p - np.array([0, LIFT, 0])
    return np.maximum(smin(body(p), hood(p), .010), -1.02 - p[..., 1])

# ---------- meshing ----------
def par(f, p, n=60000):
    with ThreadPoolExecutor() as ex:
        return np.concatenate(list(ex.map(f, [p[i:i + n] for i in range(0, len(p), n)])))

def normals(f, v, e):
    g = np.stack([par(f, v + e * a) - par(f, v - e * a) for a in np.eye(3)], -1)
    return g / np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-9)

def mesh(f, lo, hi, h, step=4):
    lo = np.array(lo)
    k = np.ceil((np.array(hi) - lo) / h / step).astype(int)
    coarse = np.stack(np.meshgrid(*[np.arange(i + 1) for i in k], indexing="ij"), -1).astype(np.float32)
    cv = par(f, lo + coarse.reshape(-1, 3) * h * step).reshape(k + 1).astype(np.float32)
    idx = np.stack(np.meshgrid(*[np.arange(i * step + 1) for i in k], indexing="ij"), 0).astype(np.float32)
    vol = map_coordinates(cv, idx / step, order=1, mode="nearest")
    near = np.abs(vol) < 7 * h                                          # exact values only near the surface
    vol[near] = par(f, lo + idx[:, near].T * h)
    v, t, _, _ = marching_cubes(vol, 0, spacing=(h,) * 3)
    v = v + lo
    # drop stray specks: keep only connected pieces of a meaningful size
    e = np.concatenate([t[:, :2], t[:, 1:]])
    _, lab = connected_components(coo_matrix((np.ones(len(e)), e.T), (len(v),) * 2), directed=False)
    v, t = compact(v, t[np.bincount(lab)[lab[t[:, 0]]] > 300])
    n = normals(f, v, h * .35)
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])     # winding must follow the outward normals
    return v, n, t[:, ::-1] if (fn * n[t[:, 0]]).sum() < 0 else t

def compact(v, t, *extra):
    used = np.unique(t)
    return (v[used], *[x[used] for x in extra], np.searchsorted(used, t))

def patch(a, b, lo, hi):
    """Mesh a with a finer mesh b inside the box lo..hi. They overlap by a cell, so no gap shows."""
    def inside(v, g): return ((v > np.array(lo) + g) & (v < np.array(hi) - g)).all(1)
    (v, n, t), (w, m, s) = a, b
    t = t[~inside(v, .008)[t].all(1)]
    v, n, t = compact(v, t, n)
    return np.concatenate([v, w]), np.concatenate([n, m]), np.concatenate([t, s + len(v)])

def front(f, xy, z0=.45, z1=0.0):
    """Points on the surface of f seen from the front at each x, y."""
    p = np.column_stack([xy, np.full(len(xy), z0)])
    for _ in range(90):
        p[:, 2] = np.maximum(p[:, 2] - .6 * np.clip(f(p), -.02, .03), z1)
    return p

def tubes(path, rad, sides=3):
    """path (N, K, 3), rad (K,) or (N, K): N tapered tubes, open ended."""
    N, K, _ = path.shape
    rad = np.broadcast_to(rad, (N, K))
    tan = np.gradient(path, axis=1); tan /= np.linalg.norm(tan, axis=-1, keepdims=True) + 1e-12
    ref = np.where(np.abs(tan[:, :1, 2:]) < .8, [[[0, 0, 1.]]], [[[1., 0, 0]]])
    a = np.cross(tan, ref); a /= np.linalg.norm(a, axis=-1, keepdims=True)
    b = np.cross(tan, a)
    th = np.arange(sides) / sides * 2 * np.pi
    n = a[:, :, None] * np.cos(th)[:, None] + b[:, :, None] * np.sin(th)[:, None]
    v = path[:, :, None] + n * rad[:, :, None, None]
    i, j = np.meshgrid(np.arange(K - 1), np.arange(sides), indexing="ij")
    q = [i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j]
    t = np.concatenate([np.stack([q[0], q[1], q[2]], -1).reshape(-1, 3), np.stack([q[0], q[2], q[3]], -1).reshape(-1, 3)])
    t = (t + np.arange(N)[:, None, None] * K * sides).reshape(-1, 3)
    v, n = v.reshape(-1, 3), n.reshape(-1, 3)
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    return v, n, t[:, ::-1] if (fn * n[t[:, 0]]).sum() < 0 else t


# ---------- hair, brows, lashes, cords ----------
def curls(v, n, t, count):
    """Tiny coils planted on the hair surface: positions, rotations (glTF quats), scales, tints."""
    area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1)
    pick = t[rng.choice(len(t), count, p=area / area.sum())]
    w = rng.dirichlet([1, 1, 1], count)[..., None]
    p, up = (v[pick] * w).sum(1), (n[pick] * w).sum(1)
    s = hair_edge(p)
    keep = (skull(p) > -.004) & (s > .001) & (hoodie(p) > .01)
    p, up, s = p[keep], up[keep], s[keep]
    up += rng.normal(0, .38, up.shape); up /= np.linalg.norm(up, axis=1, keepdims=True)
    spin = rng.uniform(0, 2 * np.pi, len(p))
    # rotation taking +y to `up`, after a random spin about y
    q = np.stack([up[:, 2], 0 * spin, -up[:, 0], 1 + up[:, 1]], -1); q /= np.linalg.norm(q, axis=1, keepdims=True) + 1e-9
    c, k = np.cos(spin / 2), np.sin(spin / 2)
    q = np.stack([q[:, 0] * c - q[:, 2] * k, q[:, 3] * k + q[:, 1] * c, q[:, 2] * c + q[:, 0] * k, q[:, 3] * c - q[:, 1] * k], -1)
    size = (.55 + .45 * ss(0, .06, s)) * rng.uniform(.75, 1.25, len(p))
    tint = np.clip(rng.normal(1, .22, len(p)), .5, 1.6)[:, None] * ao(p + up * .008, up, .6)
    return p, q, np.column_stack([size, size * rng.uniform(.8, 1.3, len(p)), size]), np.tile(tint, 3)

def curl():
    a = np.linspace(0, 2 * np.pi * .95, 5)
    r = .0056 * np.linspace(1, .75, 5)
    v, n, t = tubes(np.stack([r * np.cos(a), np.linspace(-.004, .015, 5), r * np.sin(a)], -1)[None], np.linspace(.0025, .0014, 5))
    n = n * .6 + [0, .55, 0]                                            # lean towards the scalp normal: softer light
    return v, n / np.linalg.norm(n, axis=1, keepdims=True), t

def brow_curve(u):
    """Spine and half height of the right brow, u from the nose out to the tail."""
    x = .044 + .126 * u
    y = .562 + .019 * np.sin(np.clip(u, 0, 1) * 2.35) ** 1.2 - .012 * u ** 2
    return x, y, .0150 * (ss(-.12, .22, u) * (1 - .80 * u ** 1.6))

def brows():
    N = 420
    out = []
    for s in (-1, 1):
        u = rng.uniform(0, 1, N) ** .9
        x, y, h = brow_curve(u)
        k = rng.uniform(-1, 1, N)
        lean = np.radians(72 - 75 * np.clip(u * 1.9, 0, 1) - 22 * u) - k * .35     # upright by the nose, swept at the tail
        L = .022 * (1 - .35 * u) * rng.uniform(.8, 1.15, N)
        a = np.column_stack([x - .3 * L * np.cos(lean), y + k * h * .85 - .3 * L * np.sin(lean)])
        d = np.column_stack([np.cos(lean), np.sin(lean)]) * L[:, None]
        pts = [front(skin, (a + d * f) * [s, 1]) for f in (0, .35, .7, 1)]
        lift = rng.uniform(.0005, .0035, N)
        out.append(np.stack([q + np.outer(lift, [0, 0, 1]) * g for q, g in zip(pts, (-.4, 1, 1, .5))], 1))
    return tubes(np.concatenate(out), np.array([.0014, .0019, .0015, .0004]))

def lashes():
    rows, rad = [], []
    for s in (-1, 1):
        x = np.linspace(-.056, .0575, 24)
        y = lid_line(x, True) + .0012
        r = EYE_R + LID * .75
        base = np.column_stack([x, y, np.sqrt(np.maximum(r * r - x * x - y * y, 0))])
        rows.append((base + EYE_C) * [s, 1, 1]); rad.append(.0026 * np.sin(np.linspace(.35, 2.75, 24)) ** .6)   # lash line
    line = tubes(np.array(rows), np.array(rad), 6)
    spikes = []
    for s in (-1, 1):
        x = np.linspace(.004, .056, 9)
        y = lid_line(x, True) + .0012
        r = EYE_R + LID * .8
        b = np.column_stack([x, y, np.sqrt(r * r - x * x - y * y)])
        out = b / r
        L = (.002 + .004 * ss(-.02, .05, x))[:, None]
        fan = np.column_stack([x * 16, 0 * x + .55, 0 * x])
        spikes.append(np.stack([(b + L * (f * out * .9 + f ** 1.6 * fan) + EYE_C) * [s, 1, 1] for f in (0, .4, .75, 1)], 1))
    return join(line, tubes(np.concatenate(spikes), np.array([.0013, .0011, .0007, .0002])))

def join(*ms):
    off = np.cumsum([0] + [len(m[0]) for m in ms])
    return np.concatenate([m[0] for m in ms]), np.concatenate([m[1] for m in ms]), np.concatenate([m[2] + o for m, o in zip(ms, off)])

def cords():
    out = []
    for s, drop in ((1, .27), (-1, .235)):
        t = np.linspace(0, 1, 26)
        xy = np.column_stack([s * (.062 + .010 * np.sin(t * 3.4 + s) - .004), LIFT - .200 - drop * t])
        p = front(hoodie, xy)
        for _ in range(12):                                             # drape: bridge hollows, bend smoothly
            z = np.convolve(np.pad(p[:, 2], 2, mode="edge"), np.ones(5) / 5, "valid")
            p[:, 2] = np.maximum(z, p[:, 2])
        p[:, 2] += .0055
        p[0, 2] -= .016                                                 # comes out of the eyelet
        r = np.full(26, .0068); r[-4:] = .0088; r[-1] = .006
        out.append(tubes(p[None], r, 8))
        a = np.linspace(0, 2 * np.pi, 15)                               # eyelet
        out.append(tubes((p[1] + np.column_stack([.0125 * np.cos(a), .0125 * np.sin(a) + .002, -.0025 - .006 * np.sin(a)]))[None], .0030, 6))
    return join(*out)


# ---------- colour ----------
def everything(p):
    return np.minimum(np.minimum(skin(p), hair(p)), hoodie(p))

def ao(v, n, strength=1.0):
    o = np.zeros(len(v))
    for i, d in enumerate((.012, .03, .06, .11)):
        o += (d - np.clip(par(everything, v + n * d), -d, d)) / d * .5 ** i
    return np.clip(1 - strength * .36 * o, .25, 1)[:, None]

def mix(a, b, t):
    return a + (b - a) * np.clip(t, 0, 1)[:, None]

def skin_colour(v, n):
    c = np.tile(rgb(SKIN), (len(v), 1))
    m = mirror(v)
    warm = .40 * blob(m, (.128, .375, .19), (.05, .04, .07)) + .5 * blob(v, (0, .355, .29), (.05, .03, .05)) + .6 * ss(.205, .235, m[:, 0]) * ss(.32, .37, v[:, 1])
    c = mix(c, rgb(SKIN_WARM), warm)
    u, w, up, lo = mouth(v)
    lip = (v[:, 2] > .14) * (np.abs(u) < 1)
    c = mix(c, rgb(LIP_UP), lip * (w > 0) * ss(1.08, .82, w / np.maximum(up, 1e-4)))
    c = mix(c, rgb(LIP_LOW), lip * (w <= 0) * ss(1.08, .75, -w / np.maximum(lo, 1e-4)))
    c = mix(c, rgb(SKIN_DEEP) * .5, .90 * np.exp(-(w / np.where(w > 0, .0035, .0085)) ** 2) * ss(1.10, .92, np.abs(u)) * (v[:, 2] > .14))
    # hair roots fade into the skin at the hairline, and under the brows
    s = hair_edge(v)
    c = mix(c, rgb(HAIR), ss(-.008, .012, s) * ss(.010, .001, skull(v)) * .92)
    t = (m[:, 0] - .044) / .126
    _, y, h = brow_curve(np.clip(t, 0, 1))
    c = mix(c, rgb(HAIR), .60 * ss(1.25, .5, np.abs(v[:, 1] - y) / np.maximum(h, 1e-4)) * (np.abs(t - .5) < .5) * (v[:, 2] > .08))
    c = mix(c, rgb(SKIN_DEEP) * .25, 1.8 * blob(m, (.023, .330, .240), (.013, .010, .024)))   # nostrils
    # wet pink rim inside the lids
    q = m - EYE_C
    r = np.linalg.norm(q, axis=1)
    return mix(c, rgb("#4a261d"), ss(EYE_R + .0055, EYE_R + .002, r) * (q[:, 2] > 0))

def eyeball():
    ang = np.radians([0, 4, 8, 11, 12, 12.8, 15, 18, 21, 24, 26, 27.5, 28.8, 30, 34, 40, 48, 58, 70, 84, 100, 118, 138, 158, 180])
    seg = 72
    v = [np.array([[0, 0, 1.]])]
    for a in ang[1:-1]:
        th = np.arange(seg) / seg * 2 * np.pi
        v.append(np.stack([np.sin(a) * np.cos(th), np.sin(a) * np.sin(th), np.full(seg, np.cos(a))], -1))
    v = np.concatenate(v + [np.array([[0, 0, -1.]])])
    deg = np.degrees(np.arccos(np.clip(v[:, 2], -1, 1)))
    th = np.arctan2(v[:, 1], v[:, 0])
    fibre = .85 + .15 * np.sin(th * 18) * np.sin(th * 7 + 1)
    iris = mix(np.tile(rgb("#643819"), (len(v), 1)), rgb("#3d1e0e"), ss(14, 24, deg)) * fibre[:, None]
    iris *= (1.25 - .75 * v[:, 1:2] / np.sin(np.radians(28)))           # brighter low in the iris, as if light passes through
    iris = mix(iris, rgb("#170b06"), ss(24.5, 28.5, deg))
    white = mix(np.tile(rgb("#ab9f95"), (len(v), 1)), rgb("#8f7567"), ss(40, 75, deg))
    c = np.where((deg < 12.5)[:, None], rgb("#050302"), np.where((deg < 29)[:, None], iris, white))
    k, R = seg, len(ang) - 2
    t = [[0, 1 + i, 1 + (i + 1) % k] for i in range(k)]
    for r in range(R - 1):
        a, b = 1 + r * k, 1 + (r + 1) * k
        for i in range(k):
            j = (i + 1) % k
            t += [[a + i, b + i, b + j], [a + i, b + j, a + j]]
    a, last = 1 + (R - 1) * k, len(v) - 1
    t += [[a + i, last, a + (i + 1) % k] for i in range(k)]
    return v * EYE_R, v, np.array(t), c

def glints():
    """Fixed catchlights just above each eyeball: they stay put while the eyes turn, as reflections do."""
    out = []
    for s in (-1, 1):
        for (x, y), r in (((.012, .010), .0044), ((-.012, -.012), .0020)):
            th = np.arange(16) / 16 * 2 * np.pi
            xy = np.vstack([[x, y], np.column_stack([x + r * np.cos(th), y + r * np.sin(th)])])
            n = np.column_stack([xy, np.sqrt((EYE_R + .0006) ** 2 - (xy ** 2).sum(1))])
            t = np.array([[0, 1 + i, 1 + (i + 1) % 16] for i in range(16)])
            out.append((n + EYE_C * [s, 1, 1], n / np.linalg.norm(n, axis=1, keepdims=True), t))
    return join(*out)


# ---------- stickers ----------
# name, atlas cell (4 x 3 grid in stickers.svg/png), x, y on the face, half size, tilt in degrees
STICKERS = [
    ("python", 0, (-.138, .340), .049, 10),     # Python
    ("typescript", 1, (.138, .335), .043, -9),      # TypeScript
    ("javascript", 2, (-.132, .612), .030, 10),     # JavaScript
    ("react", 3, (.084, .692), .034, -12),     # React
    ("rust", 4, (-.122, .200), .036, -14),    # Rust
    ("kotlin", 5, (.122, .200), .031, 12),      # Kotlin
    ("gosyn", 6, (0, .705), .032, 4),
    ("gosyn-teacher", 7, (-.084, .692), .031, 12),
    ("studyloop", 9, (-.044, .618), .030, -6),
    ("skim", 10, (0, .180), .030, -5),
    ("gosyn-admin", 8, (.132, .612), .030, -10),
    ("quiz", 11, (.044, .618), .030, 8),
]

def stickers(k=18):
    """Square patches laid on the skin, so each logo bends with the face."""
    a = np.linspace(-1, 1, k)
    gx, gy = [m.ravel() for m in np.meshgrid(a, a)]
    i = np.arange(k * k).reshape(k, k)
    q = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    for name, cell, xy, half, tilt in STICKERS:
        c = front(skin, np.array([xy]))
        n = normals(skin, c, .012)[0]
        right = np.cross([0, 1, 0], n); right /= np.linalg.norm(right)
        up = np.cross(n, right)
        w = np.radians(tilt)
        right, up = right * np.cos(w) + up * np.sin(w), up * np.cos(w) - right * np.sin(w)
        p = c + half * (gx[:, None] * right + gy[:, None] * up) + .05 * n
        for _ in range(60):
            p -= .7 * np.clip(skin(p), -.02, .03)[:, None] * n
        m = normals(skin, p, .004)
        uv = np.stack([(cell % 4 + (gx + 1) / 2) / 4, (cell // 4 + (1 - gy) / 2) / 3], -1)
        yield name, c[0], p + m * .0024, m, np.concatenate([q[:, [0, 1, 2]], q[:, [0, 2, 3]]]), uv


# ---------- animation ----------
def pose(focus, az, el, dist, sx=0.0, sy=0.0):
    """Camera orbiting `focus`; sx/sy push the subject right/up on screen (fractions of dist)."""
    az, el = np.radians([az, el])
    back = np.array([np.sin(az) * np.cos(el), np.sin(el), np.cos(az) * np.cos(el)])
    right = np.cross([0, 1, 0], back); right /= np.linalg.norm(right)
    up = np.cross(back, right)
    return np.array(focus) + back * dist - right * sx * dist - up * sy * dist, quat(np.stack([right, up, back], 1))

def quat(m):
    w = np.sqrt(max(0, 1 + m[0, 0] + m[1, 1] + m[2, 2])) / 2      # yaw stays well under 180deg
    return np.array([m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1], 4 * w * w]) / (4 * w)

FOCUS = {
    "focus-0": (0, .47, .23), "focus-1": (.10, .47, .23), "focus-2": (0, .235, .26),
    "focus-3": (-.235, .43, 0.0), "focus-4": (0, .42, .22), "focus-5": (0, .40, .25), "focus-works": (0, .37, .25),
}
# depth of field per stop, read by Scene.tsx: blur strength, sharp range (scene units)
DOF = {n: (7.4, .89) if n in ("focus-0", "focus-5", "focus-works") else (5.0, .20) for n in FOCUS}
DOF["focus-4"] = (3.0, .89)   # every sticker in focus
# frame: focus, azimuth, elevation, distance, screen shift x / y
KEYS = {
    0: ("focus-0", 0, -2, 3.75, 0, .062), 50: ("focus-1", 34, 4, 1.80, -.20, 0), 100: ("focus-2", 54, -3, 1.95, -.235, -.045),
    150: ("focus-3", -58, 6, 1.95, -.23, 0), 200: ("focus-4", -9, 0, 2.05, -.18, 0), 250: ("focus-5", 0, 2, 3.7, -.09, .03),
    300: ("focus-works", 0, 2, 4.4, -.09, .06), 350: ("focus-works", 0, 2, 4.4, -.80, .06),
}

def camera():
    ks = sorted(KEYS)
    par = np.array([[*FOCUS[KEYS[k][0]], *KEYS[k][1:]] for k in ks], float)
    pos, rot = [], []
    for f in range(ks[-1] + 1):
        i = min(np.searchsorted(ks, f, "right") - 1, len(ks) - 2)
        t = (f - ks[i]) / (ks[i + 1] - ks[i])
        a = par[i] + (par[i + 1] - par[i]) * t      # Scene.tsx already eases the scroll between stops
        p, q = pose(a[:3], *a[3:])
        pos.append(p); rot.append(q)
    return np.arange(ks[-1] + 1) / 24, np.array(pos), np.array(rot)


# ---------- glb ----------
class Glb:
    def __init__(s):
        s.bin = bytearray(); s.views = []; s.acc = []
        s.j = {"asset": {"version": "2.0", "generator": "build_me.py"}, "scene": 0, "extensionsUsed": ["KHR_mesh_quantization", "EXT_mesh_gpu_instancing"], "extensionsRequired": ["KHR_mesh_quantization", "EXT_mesh_gpu_instancing"], "nodes": [], "meshes": [], "materials": [], "animations": []}

    def add(s, a, typ, target=None, norm=False, minmax=False, stride=None):
        a = np.ascontiguousarray(a)
        s.bin += b"\0" * (-len(s.bin) % 4)
        v = {"buffer": 0, "byteOffset": len(s.bin), "byteLength": a.nbytes}
        if target: v["target"] = target
        if stride: v["byteStride"] = stride
        s.bin += a.tobytes(); s.views.append(v)
        ct = {"float32": 5126, "uint32": 5125, "uint16": 5123, "int16": 5122, "int8": 5120}[a.dtype.name]
        d = {"bufferView": len(s.views) - 1, "componentType": ct, "count": len(a), "type": typ}
        if norm: d["normalized"] = True
        if minmax:
            b = a.reshape(len(a), -1); d["min"], d["max"] = b.min(0)[:minmax].tolist(), b.max(0)[:minmax].tolist()
        s.acc.append(d)
        return len(s.acc) - 1

    def mesh(s, name, v, n, t, c, rough, pack=True, glow=0):
        pos = s.add((np.pad(v, ((0, 0), (0, 1))) / BOX * 32767).round().astype(np.int16), "VEC3", 34962, norm=True, minmax=3, stride=8) if pack else s.add(v.astype(np.float32), "VEC3", 34962, minmax=3)
        # pack=False for the eyes: Scene.tsx runs computeVertexNormals() on them, which rounds to zero in int8 -> NaN -> black screen
        normal = s.add((np.pad(n, ((0, 0), (0, 1))) * 127).round().astype(np.int8), "VEC3", 34962, norm=True, stride=4) if pack else s.add(n.astype(np.float32), "VEC3", 34962)
        s.j["materials"].append({"name": name, "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": rough}, "emissiveFactor": [glow] * 3})
        rgba = np.concatenate([np.clip(c, 0, 1), np.ones((len(c), 1))], 1)
        s.j["meshes"].append({"name": name, "primitives": [{"material": len(s.j["materials"]) - 1, "indices": s.add(t.astype(np.uint16 if len(v) < 65536 else np.uint32).ravel(), "SCALAR", 34963),
            "attributes": {"POSITION": pos, "NORMAL": normal,
                           "COLOR_0": s.add((rgba * 65535).round().astype(np.uint16), "VEC4", 34962, norm=True)}}]})
        print(f"{name:8s} {len(v):7d} verts {len(t):7d} tris")
        return len(s.j["meshes"]) - 1

    def image(s, png):
        s.bin += b"\0" * (-len(s.bin) % 4)
        s.views.append({"buffer": 0, "byteOffset": len(s.bin), "byteLength": len(png)}); s.bin += png
        s.j |= {"images": [{"bufferView": len(s.views) - 1, "mimeType": "image/png"}], "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
                "textures": [{"source": 0, "sampler": 0}]}

    def textured(s, mesh, uv):
        prim = s.j["meshes"][mesh]["primitives"][0]
        prim["attributes"]["TEXCOORD_0"] = s.add(uv.astype(np.float32), "VEC2", 34962)
        m = s.j["materials"][prim["material"]]
        m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": 0}
        m |= {"alphaMode": "MASK", "alphaCutoff": .5}

    def node(s, **k):
        s.j["nodes"].append(k)
        return len(s.j["nodes"]) - 1

    def anim(s, name, node, times, **paths):
        ti = s.add(times.astype(np.float32), "SCALAR", minmax=1)
        smp, ch = [], []
        for path, val in paths.items():
            smp.append({"input": ti, "output": s.add(val.astype(np.float32), "VEC4" if path == "rotation" else "VEC3"), "interpolation": "LINEAR"})
            ch.append({"sampler": len(smp) - 1, "target": {"node": node, "path": path}})
        s.j["animations"].append({"name": name, "samplers": smp, "channels": ch})

    def save(s, path):
        s.bin += b"\0" * (-len(s.bin) % 4)
        s.j |= {"buffers": [{"byteLength": len(s.bin)}], "bufferViews": s.views, "accessors": s.acc}
        js = json.dumps(s.j, separators=(",", ":")).encode()
        js += b" " * (-len(js) % 4)
        path.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(s.bin)) + struct.pack("<II", len(js), 0x4E4F534A) + js
                         + struct.pack("<II", len(s.bin), 0x004E4942) + bytes(s.bin))
        print(path, f"{path.stat().st_size / 1e6:.2f} MB")


def main():
    g, kids = Glb(), []
    flat = lambda v, h: np.tile(rgb(h), (len(v), 1))
    def part(name, v, n, t, c, rough, **k):
        kids.append(g.node(name=name, mesh=g.mesh(name, v, n, t, c, rough, **k), scale=[BOX] * 3))

    face = (-.215, .165, .06), (.215, .60, .36)
    v, n, t = mesh(skin, (-.32, -.24, -.32), (.32, .90, .36), .0100)
    for lo, hi, h in ((*face, .0066), ((-.105, .195, .13), (.105, .315, .30), .0023), ((-.195, .405, .10), (-.03, .535, .24), .0027), ((.03, .405, .10), (.195, .535, .24), .0027),
                      ((-.30, .35, -.12), (-.18, .54, .035), .0040), ((.18, .35, -.12), (.30, .54, .035), .0040)):
        v, n, t = patch((v, n, t), mesh(skin, lo, hi, h), lo, hi)
    hidden = (hair(v) < -.02) | (hoodie(v) < -.02)                      # drop skin nobody can see
    v, n, t = compact(v, t[~hidden[t].all(1)], n)
    part("head", v, n, t, skin_colour(v, n) * ao(v, n, .65), .70)

    v, n, t = mesh(hair, (-.36, .12, -.40), (.36, 1.0, .32), .0115)
    p, q, s, tint = curls(v, n, t, 19000)
    part("hair", v, n, t, flat(v, HAIR) * .9 * ao(v, n, .7), .95)
    cv, cn, ct = curl()
    kids.append(g.node(name="curls", mesh=g.mesh("curls", cv, cn, ct, flat(cv, "#2a1f1a"), .8, pack=False), extensions={"EXT_mesh_gpu_instancing": {"attributes": {
        "TRANSLATION": g.add(p.astype(np.float32), "VEC3"), "ROTATION": g.add((q * 32767).round().astype(np.int16), "VEC4", norm=True),
        "SCALE": g.add(s.astype(np.float32), "VEC3"), "_COLOR_0": g.add(tint.astype(np.float32), "VEC3")}}}))

    top = (-.29, -.40, -.42), (.29, .12, .24)
    v, n, t = patch(mesh(hoodie, (-.60, -.98, -.42), (.60, .12, .30), .0125), mesh(hoodie, *top, .0070), *top)
    part("hoodie", v, n, t, flat(v, HOODIE) * ao(v, n), .92)
    v, n, t = brows(); part("brows", v, n, t, flat(v, HAIR), .85)
    v, n, t = lashes(); part("lashes", v, n, t, flat(v, HAIR) * .4, .7)
    g.image(Path(__file__).with_name("stickers.png").read_bytes())
    for name, c, v, n, t, uv in stickers():                     # one object each, pivot at its centre, so Scene.tsx can bounce them
        m = g.mesh(f"sticker-{name}", v - c, n, t, flat(v, "#c4c4c4") * ao(v, n, .4), 1, pack=False)   # matte and a bit dark: the lights wash out white tiles on the forehead
        g.textured(m, uv)
        kids.append(g.node(name=f"sticker-{name}", mesh=m, translation=c.tolist()))
    v, n, t = cords(); part("cords", v, n, t, flat(v, CORD) * ao(v, n, .5), .8)
    v, n, t = glints(); part("glints", v, n, t, flat(v, "#000000"), 1, glow=.62)   # unlit and under the bloom threshold

    v, n, t, c = eyeball()
    eye = g.mesh("eyeball", v, n, t, c, .38, pack=False)
    for name, s in (("eye1", -1), ("eye2", 1)):                 # Scene.tsx finds these by the word "eye"
        kids.append(g.node(name=name, mesh=eye, translation=(EYE_C * [s, 1, 1]).tolist()))
    for name, p in FOCUS.items():
        kids.append(g.node(name=name, translation=list(p), extras={"dofBokeh": DOF[name][0], "dofFocusRange": DOF[name][1]}))
    man = g.node(name="man", children=kids)

    times, pos, rot = camera()
    g.j["cameras"] = [{"type": "perspective", "perspective": {"yfov": .4, "aspectRatio": 16 / 9, "znear": .1, "zfar": 100}}]
    cam = g.node(name="Camera", camera=0, translation=pos[0].tolist(), rotation=rot[0].tolist())
    g.j["scenes"] = [{"name": "Scene", "nodes": [cam, man]}]
    g.anim("CameraAction", cam, times, translation=pos, rotation=rot)
    k = np.linspace(0, 1, 41); yaw = 2 * np.pi * k * k * (3 - 2 * k)   # one full turn before the projects; the camera path then slides the character out
    g.anim("manAction", man, np.linspace(250, 300, len(yaw)) / 24, rotation=np.stack([0 * yaw, np.sin(yaw / 2), 0 * yaw, np.cos(yaw / 2)], 1))
    # what Scene.tsx looks up by name; a stray "eye" would be spun by the cursor
    names = [n["name"] for n in g.j["nodes"]]
    assert [n for n in names if "eye" in n.lower()] == ["eye1", "eye2"] and {"Camera", *FOCUS} <= set(names)
    assert len(times) == 351 and all(np.isfinite(x).all() for x in (pos, rot))
    g.save(OUT)


main()
