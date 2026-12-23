"""Etapa 12 — relevo e sítio industrial em OGC 3D Tiles 1.1, lidos na plataforma pelo 3DTilesRendererJS (NASA-AMMOS).

O mesmo formato é gerado pelo OpenDroneMap (--3d-tiles): um levantamento por drone entra na mesma vista (etapa 13).
  tiles3d/terreno  relevo de ~20 km de lado, quadtree de 4 níveis (320 m → 40 m por célula), com saias contra frestas
  tiles3d/sitio    edificações e elementos do sítio, um nó glTF por construção (clicável), miudezas só de perto
Coordenadas: ECEF (EPSG:4978) por matriz ENU em cada azulejo. As cotas do Terrarium são ortométricas e entram como altura
elipsoidal, igual ao globo: a posição vertical ABSOLUTA tem a ondulação do geoide como erro; a relativa, não."""
import io, json, math, struct, shutil, sys
import numpy as np
import shapely
from shapely.geometry import shape
from shapely.ops import transform
from pyproj import Transformer
from PIL import Image
from common import *

f = facility(); out = out_dir(f); T3 = out / "tiles3d"
MEIO = 10250.0; NIVEIS = 4; N = 64; Z = 12
ecef = Transformer.from_crs(4979, 4978, always_xy=True)
AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
to_ll = Transformer.from_crs(AEQ, 4326, always_xy=True); to_m = Transformer.from_crs(4326, AEQ, always_xy=True)


def mosaico_terrarium():
    """Mosaico de alturas (m) em pixels globais Web Mercator, zoom Z, cobrindo a área + folga."""
    lon, lat = to_ll.transform([-MEIO * 1.05, MEIO * 1.05], [-MEIO * 1.05, MEIO * 1.05])
    px = lambda lo: (lo + 180) / 360 * 2 ** Z
    py = lambda la: (1 - math.asinh(math.tan(math.radians(la))) / math.pi) / 2 * 2 ** Z
    x0, x1, y0, y1 = int(px(lon[0])), int(px(lon[1])), int(py(lat[1])), int(py(lat[0]))
    M = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256), np.float64)
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            a = np.asarray(Image.open(io.BytesIO(fetch(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{Z}/{x}/{y}.png"))).convert("RGB")).astype(np.float64)
            M[(y - y0) * 256:(y - y0 + 1) * 256, (x - x0) * 256:(x - x0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    return M, x0 * 256, y0 * 256


MOS, OX, OY = mosaico_terrarium()


def altura(lon, lat):
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    u = (lon + 180) / 360 * 2 ** Z * 256 - OX - 0.5
    v = (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * 2 ** Z * 256 - OY - 0.5
    x = np.clip(np.floor(u).astype(int), 0, MOS.shape[1] - 2); y = np.clip(np.floor(v).astype(int), 0, MOS.shape[0] - 2)
    a, b = u - x, v - y
    return (MOS[y, x] * (1 - a) + MOS[y, x + 1] * a) * (1 - b) + (MOS[y + 1, x] * (1 - a) + MOS[y + 1, x + 1] * a) * b


def enu(lon, lat, h):
    """Matriz ENU→ECEF (3×3 com colunas leste, norte, cima) e origem."""
    lo, la = math.radians(lon), math.radians(lat)
    E = np.array([[-math.sin(lo), -math.sin(la) * math.cos(lo), math.cos(la) * math.cos(lo)],
                  [math.cos(lo), -math.sin(la) * math.sin(lo), math.cos(la) * math.sin(lo)], [0, math.cos(la), math.sin(la)]])
    return E, np.array(ecef.transform(lon, lat, h))


def matriz(E, o):  # coluna a coluna, como pede o 3D Tiles
    return [*E[:, 0].tolist(), 0, *E[:, 1].tolist(), 0, *E[:, 2].tolist(), 0, *o.tolist(), 1]


def glb(malhas, materiais):
    """malhas: [(nome, extras, material, posições, normais int8|None, índices)] em eixos glTF (X leste, Y cima, −Z norte)."""
    buf = bytearray(); views, accs, meshes, nodes = [], [], [], []
    def guarda(arr, alvo, **k):
        while len(buf) % 4: buf.append(0)
        v = {"buffer": 0, "byteOffset": len(buf), "byteLength": arr.nbytes, "target": alvo}
        if k.pop("stride", None): v["byteStride"] = 4
        views.append(v); buf.extend(arr.tobytes()); accs.append({"bufferView": len(views) - 1, **k}); return len(accs) - 1
    quant = False
    for nome, extras, mat, P, NO, I in malhas:
        P = np.asarray(P, np.float32); I = np.asarray(I, np.uint32); I = I.astype(np.uint16) if len(P) < 65536 else I
        at = {"POSITION": guarda(P, 34962, componentType=5126, count=len(P), type="VEC3", min=P.min(0).tolist(), max=P.max(0).tolist())}
        if NO is not None:
            q = np.zeros((len(NO), 4), np.int8); q[:, :3] = np.round(np.clip(NO, -1, 1) * 127); quant = True
            at["NORMAL"] = guarda(q, 34962, componentType=5120, normalized=True, count=len(P), type="VEC3", stride=True)
        meshes.append({"primitives": [{"attributes": at, "indices": guarda(I, 34963, componentType=5123 if I.dtype == np.uint16 else 5125, count=len(I), type="SCALAR"), "material": mat, "mode": 4}]})
        nodes.append({"mesh": len(meshes) - 1, "name": nome, **({"extras": extras} if extras else {})})
    g = {"asset": {"version": "2.0", "generator": "territorio-3d pipeline s12"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
         "materials": materiais, "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(buf)}]}
    if quant: g["extensionsUsed"] = g["extensionsRequired"] = ["KHR_mesh_quantization"]
    js = json.dumps(g, separators=(",", ":"), ensure_ascii=False).encode(); js += b" " * (-len(js) % 4); buf += b"\0" * (-len(buf) % 4)
    return struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(buf)) + struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(buf), b"BIN\0") + bytes(buf)


# ——————————————————————————— relevo
def azulejo(nv, ix, iy, dest):
    lado = 2 * MEIO / 2 ** nv; x0, y0 = -MEIO + ix * lado, -MEIO + iy * lado
    g = np.arange(-1, N + 2) / N * lado                     # uma célula de folga para normais contínuas entre azulejos
    X, Y = np.meshgrid(x0 + g, y0 + g)
    lon, lat = to_ll.transform(X, Y); H = altura(lon, lat)
    cel = lado / N
    nx, ny = -np.gradient(H, cel, axis=1), -np.gradient(H, cel, axis=0)
    c = (slice(1, -1), slice(1, -1)); lon, lat, H, nx, ny = lon[c], lat[c], H[c], nx[c], ny[c]
    clon, clat = to_ll.transform(x0 + lado / 2, y0 + lado / 2); E, o = enu(clon, clat, 0.0)
    P = (np.stack(ecef.transform(lon.ravel(), lat.ravel(), H.ravel()), 1) - o) @ E      # leste, norte, cima
    nn = np.stack([nx.ravel(), ny.ravel(), np.ones(H.size)], 1); nn /= np.linalg.norm(nn, axis=1, keepdims=True)
    k = np.arange((N + 1) ** 2).reshape(N + 1, N + 1)
    a, b, c1, d = k[:-1, :-1].ravel(), k[:-1, 1:].ravel(), k[1:, 1:].ravel(), k[1:, :-1].ravel()
    I = [np.stack([a, b, c1, a, c1, d], 1).ravel()]
    saia = cel * 0.6; Ps, Ns, n = [P], [nn], len(P)
    for borda in (k[0, :], k[:, -1], k[-1, ::-1], k[::-1, 0]):   # anti-horário visto de cima
        Ps.append(P[borda] - [0, 0, saia]); Ns.append(nn[borda]); s = n + np.arange(len(borda)); n += len(borda)
        I.append(np.stack([borda[:-1], s[:-1], s[1:], borda[:-1], s[1:], borda[1:]], 1).ravel())
    P, nn = np.concatenate(Ps), np.concatenate(Ns)
    yup = lambda v: np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1)
    nome = f"{nv}_{ix}_{iy}.glb"
    (dest / nome).write_bytes(glb([("relevo", None, 0, yup(P), yup(nn), np.concatenate(I))], [{"name": "relevo", "pbrMetallicRoughness": {"baseColorFactor": [0.42, 0.45, 0.38, 1], "metallicFactor": 0, "roughnessFactor": 1}}]))
    lo, hi = P.min(0), P.max(0); ce, me = (lo + hi) / 2, (hi - lo) / 2
    return {"E": E, "o": o, "caixa": [*ce, me[0], 0, 0, 0, me[1], 0, 0, 0, me[2]], "uri": nome}


ERRO = [90.0, 36.0, 14.0, 0.0]     # erro geométrico (m) por nível: metade da célula, reduzido porque o relevo é suave


def arvore(nv, ix, iy, dest, pai=None):
    t = azulejo(nv, ix, iy, dest); M4 = np.eye(4); M4[:3, :3] = t["E"]; M4[:3, 3] = t["o"]
    rel = M4 if pai is None else np.linalg.inv(pai) @ M4
    n = {"transform": rel.T.ravel().round(12).tolist(), "boundingVolume": {"box": [round(float(v), 3) for v in t["caixa"]]}, "geometricError": ERRO[nv], "refine": "REPLACE", "content": {"uri": t["uri"]}}
    if nv + 1 < NIVEIS:
        n["children"] = [arvore(nv + 1, 2 * ix + i, 2 * iy + j, dest, M4) for i in (0, 1) for j in (0, 1)]
    return n


def grava(dest, raiz, erro, extras):
    (dest / "tileset.json").write_text(json.dumps({"asset": {"version": "1.1", "extras": extras}, "geometricError": erro, "root": raiz}, separators=(",", ":"), ensure_ascii=False))


dt_ = T3 / "terreno"; shutil.rmtree(dt_, ignore_errors=True); dt_.mkdir(parents=True)
grava(dt_, arvore(0, 0, 0, dt_), 300.0, {"fonte": "Terrain Tiles (Mapzen/AWS Open Data) — SRTM, NASA/USGS"})

# ——————————————————————————— sítio
eds = json.loads((out / "edificios.geojson").read_text())["features"]
els = json.loads((out / "sitio_elementos.geojson").read_text())["features"]
h0 = float(altura(f["lon"], f["lat"])); ES, oS = enu(f["lon"], f["lat"], h0)
hexa = lambda c: [round((int(c.lstrip("#")[i:i + 2], 16) / 255) ** 2.2, 4) for i in (0, 2, 4)] + [1.0]
cores = sorted({e["properties"]["cor"] for e in eds} | {"#ef4444", "#38bdf8"}); mats = [{"name": c, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": hexa(c), "metallicFactor": 0, "roughnessFactor": 0.85}} for c in cores]
solo = lambda g: altura(*np.array(g.exterior.coords if g.geom_type == "Polygon" else g.coords).T[:2]) - h0


def prisma(g, base, topo):
    """Prisma com normais por face (arestas vivas)."""
    g = shapely.geometry.polygon.orient(g, 1.0); P, Nn, I = [], [], []
    def face(vs, n):
        i0 = len(P); P.extend(vs); Nn.extend([n] * len(vs)); I.extend(i0 + j for t in range(len(vs) - 2) for j in (0, t + 1, t + 2))
    for tri in shapely.get_parts(shapely.constrained_delaunay_triangles(g)):
        c = list(shapely.geometry.polygon.orient(tri, 1.0).exterior.coords)[:3]; face([(x, topo, -y) for x, y in c], (0, 1, 0))
    if topo > base:
        for r in [g.exterior, *g.interiors]:
            cs = list(r.coords)
            for (x1, y1), (x2, y2) in zip(cs[:-1], cs[1:]):
                L = math.hypot(x2 - x1, y2 - y1)
                if L > 1e-6: face([(x1, base, -y1), (x2, base, -y2), (x2, topo, -y2), (x1, topo, -y1)], ((y2 - y1) / L, 0, (x2 - x1) / L))
    return np.array(P), np.array(Nn, float), np.array(I)


itens = []   # (relevância, centro x, y, malha)
for i, e in enumerate(eds):
    p = e["properties"]; g = shape(e["geometry"]); partes = shapely.get_parts(g)
    for parte in partes:
        gm = transform(to_m.transform, parte).buffer(0)
        if gm.is_empty or gm.geom_type != "Polygon": continue
        s = solo(parte); P, NN, I = prisma(gm, float(s.min()) - 3, float(np.median(s)) + p["altura_m"])
        ex = {"id": f"ed-{i}", "nome": p["nome"], "categoria": p["categoria_nome"], "altura_m": p["altura_m"], "altura_origem": p["altura_origem"], "area_m2": p["area_m2"], "fonte": p["fonte"]}
        itens.append((p["area_m2"] >= 1000 or p["altura_m"] >= 20, gm.centroid.x, gm.centroid.y, (p["nome"], ex, cores.index(p["cor"]), P, NN, I)))
for i, e in enumerate(els):
    p = e["properties"]; g = shape(e["geometry"])
    if p["tipo"] == "chaminé":
        gm = transform(to_m.transform, g); s = float(altura(g.x, g.y)) - h0; P, NN, I = prisma(gm.buffer(3.5, quad_segs=6), s - 3, s + p["altura_m"]); cor = "#ef4444"
        ex = {"id": f"el-{i}", "nome": p["nome"], "categoria": "Chaminé", "altura_m": p["altura_m"], "altura_origem": p["altura_origem"], "fonte": p["fonte"]}
    elif p["tipo"] == "lagoa" and g.geom_type == "Polygon":
        gm = transform(to_m.transform, g).buffer(0); s = float(np.max(solo(g))) + 0.6; P, NN, I = prisma(gm, s, s); cor = "#38bdf8"
        ex = {"id": f"el-{i}", "nome": p["nome"], "categoria": "Lagoa ou reservatório", "area_m2": round(gm.area), "fonte": p["fonte"]}
    else: continue
    if len(P): itens.append((True, gm.centroid.x, gm.centroid.y, (p["nome"], ex, cores.index(cor), P, NN, I)))


def caixa(ms):
    A = np.concatenate([m[3] for m in ms]); lo, hi = A.min(0), A.max(0); c, me = (lo + hi) / 2, (hi - lo) / 2 + 0.1   # Y cima → Z cima
    return [round(float(v), 2) for v in (c[0], -c[2], c[1], me[0], 0, 0, 0, me[2], 0, 0, 0, me[1])]


ds = T3 / "sitio"; shutil.rmtree(ds, ignore_errors=True); ds.mkdir(parents=True)
grandes = [m for g, _, _, m in itens if g]; (ds / "principal.glb").write_bytes(glb(grandes, mats)); filhos = []
for q in range(4):
    ms = [m for g, x, y, m in itens if not g and (x >= 0) + 2 * (y >= 0) == q]
    if ms: (ds / f"detalhe_{q}.glb").write_bytes(glb(ms, mats)); filhos.append({"boundingVolume": {"box": caixa(ms)}, "geometricError": 0, "refine": "ADD", "content": {"uri": f"detalhe_{q}.glb"}})
grava(ds, {"transform": matriz(ES, oS), "boundingVolume": {"box": caixa([m for *_, m in itens])}, "geometricError": 12.0, "refine": "ADD", "content": {"uri": "principal.glb"}, "children": filhos}, 60.0, {"alturas": "estimadas, salvo quando altura_origem indicar medição"})

# ——————————————————————————— manifesto (o que a vista pode abrir) e catálogo
mp = T3 / "manifesto.json"; man = json.loads(mp.read_text()) if mp.exists() else {"modelos": []}
medidas = sum("medida" in e["properties"]["altura_origem"] for e in eds)
sitio = {"id": "sitio", "titulo": "Modelo do sítio (pegadas de satélite)", "tipo": "modelo", "url": "sitio/tileset.json", "fonte": "Microsoft Global ML Building Footprints e OpenStreetMap", "gerado_em": HOJE,
         "n_edificacoes": len(eds), "n_alturas_medidas": medidas, "limitacoes": "Alturas ESTIMADAS por tipologia, exceto onde a ficha disser que foram medidas. Uso ilustrativo."}
man = {"terreno": {"url": "terreno/tileset.json", "altura_solo_m": round(h0, 1), "fonte": "Terrain Tiles (Mapzen/AWS) — SRTM, NASA/USGS"}, "modelos": [sitio] + [m for m in man["modelos"] if m["id"] != "sitio"]}
mp.write_text(json.dumps(man, ensure_ascii=False, indent=1))
nt = len(list(dt_.glob("*.glb"))); mb = sum(p.stat().st_size for p in T3.rglob("*")) / 1e6
register(f, "tiles3d", {"titulo": "Relevo e sítio industrial em OGC 3D Tiles", "dimensao": "economico", "n_feicoes": len(itens), "fonte": "SRTM (NASA/USGS) via Terrain Tiles; Microsoft Building Footprints; OpenStreetMap",
    "escala": "relevo ~35 m por pixel", "metodo": "Quadtree de 4 níveis para o relevo e um nó glTF por construção, em ECEF; lido pelo 3DTilesRendererJS (NASA-AMMOS, Apache-2.0).",
    "limitacoes": "Alturas das edificações estimadas; cota absoluta sem correção de ondulação do geoide.", "script": "pipeline/s12_tiles3d.py"})
print(f"relevo: {nt} azulejos | sítio: {len(grandes)} principais + {len(itens) - len(grandes)} de detalhe | solo {h0:.1f} m | {mb:.1f} MB")
