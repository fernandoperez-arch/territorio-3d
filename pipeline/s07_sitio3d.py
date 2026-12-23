"""Etapa 7 — modelo 3D do sítio industrial.

Pegadas: Microsoft Global ML Building Footprints (derivadas de imagem de satélite, ODbL) +
OpenStreetMap (edifícios nomeados, chaminés, lagoas, subestações, vias internas).
ALTURAS SÃO ESTIMADAS por tipologia e área — nenhuma das fontes traz altura medida para este sítio.
Saídas: edificios.geojson, sitio_elementos.geojson e modelo.glb (convenção Blender: X leste, Y cima, −Z norte)."""
import gzip, json, math, struct
import numpy as np
import shapely
from shapely.geometry import shape, box, Point, Polygon, mapping
from shapely.ops import transform
from pyproj import Transformer
from common import *

f = facility(); out = out_dir(f)
site = shape(json.loads((out / "unidade.geojson").read_text())["features"][0]["geometry"])
area_sitio = site.buffer(0.0015)
AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
to_m = Transformer.from_crs(4326, AEQ, always_xy=True).transform
to_ll = Transformer.from_crs(AEQ, 4326, always_xy=True).transform
M = lambda g: transform(to_m, g)

# ——— OpenStreetMap (API 0.6, recorte do sítio)
b = site.buffer(0.004).bounds
osm_dir = RAW / "osm_sitio"; osm_dir.mkdir(parents=True, exist_ok=True)
osm_file = osm_dir / "map.json"
if not osm_file.exists():
    osm_file.write_bytes(fetch(f"https://api.openstreetmap.org/api/0.6/map.json?bbox={b[0]:.4f},{b[1]:.4f},{b[2]:.4f},{b[3]:.4f}", cache=False))
els = json.loads(osm_file.read_text())["elements"]
nodes = {e["id"]: (e["lon"], e["lat"]) for e in els if e["type"] == "node"}
osm_edif, elementos = [], []
for e in els:
    t = e.get("tags") or {}
    if e["type"] == "node" and t.get("man_made") == "chimney":
        elementos.append({"type": "Feature", "properties": {"tipo": "chaminé", "nome": t.get("name") or "Chaminé", "altura_m": float(t["height"]) if t.get("height") else 120.0,
                          "altura_origem": "OpenStreetMap" if t.get("height") else "estimada por tipologia", "fonte": "OpenStreetMap"}, "geometry": {"type": "Point", "coordinates": list(nodes[e["id"]])}})
    if e["type"] != "way":
        continue
    cs = [nodes[n] for n in e["nodes"] if n in nodes]
    fechado = len(cs) >= 4 and cs[0] == cs[-1]
    if "building" in t and fechado:
        osm_edif.append((Polygon(cs), t))
    elif fechado and (t.get("landuse") == "reservoir" or t.get("natural") == "water" or t.get("man_made") == "wastewater_plant"):
        elementos.append({"type": "Feature", "properties": {"tipo": "lagoa", "nome": t.get("name") or "Lagoa / reservatório", "fonte": "OpenStreetMap"}, "geometry": mapping(Polygon(cs))})
    elif fechado and t.get("power") in ("substation", "plant"):
        elementos.append({"type": "Feature", "properties": {"tipo": "subestação" if t["power"] == "substation" else "usina de energia", "nome": t.get("name") or t["power"], "fonte": "OpenStreetMap"}, "geometry": mapping(Polygon(cs))})
    elif t.get("highway") in ("service", "unclassified") and len(cs) >= 2 and shapely.LineString(cs).intersects(area_sitio):
        elementos.append({"type": "Feature", "properties": {"tipo": "via interna", "nome": t.get("name") or "Via interna", "fonte": "OpenStreetMap"}, "geometry": {"type": "LineString", "coordinates": [list(c) for c in cs]}})
    elif t.get("railway") and len(cs) >= 2:
        elementos.append({"type": "Feature", "properties": {"tipo": "ramal ferroviário", "nome": t.get("name") or "Ferrovia", "fonte": "OpenStreetMap"}, "geometry": {"type": "LineString", "coordinates": [list(c) for c in cs]}})

# ——— Microsoft Building Footprints (azulejo quadkey nível 9)
ms_dir = RAW / "ms_buildings"; ms_dir.mkdir(parents=True, exist_ok=True)
tile = ms_dir / "tile.csv.gz"
if not tile.exists():
    z = 9
    x = int((f["lon"] + 180) / 360 * 2 ** z)
    y = int((1 - math.log(math.tan(math.radians(f["lat"])) + 1 / math.cos(math.radians(f["lat"]))) / math.pi) / 2 * 2 ** z)
    qk = "".join(str((1 if x & (1 << (i - 1)) else 0) + (2 if y & (1 << (i - 1)) else 0)) for i in range(z, 0, -1))
    links = fetch("https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv", timeout=200).decode()
    url = next(l.split(",")[2] for l in links.splitlines() if l.split(",")[1] == qk and l.startswith("Brazil"))
    tile.write_bytes(fetch(url, timeout=600, cache=False))
ms = []
bb = box(*site.buffer(0.004).bounds)
with gzip.open(tile, "rt") as fh:
    for line in fh:
        if '"Polygon"' not in line:
            continue
        ft = json.loads(line); g = shape(ft["geometry"])
        if g.intersects(bb) and g.centroid.within(area_sitio):
            ms.append((g, ft.get("properties", {})))

# ——— tipologia e altura estimada
TIPOS = {  # categoria: (cor, rótulo)
    "caldeira": ("#f97316", "Caldeira de recuperação / energia"), "torre_resfriamento": ("#bae6fd", "Torres de resfriamento"), "tanque": ("#2dd4bf", "Tanque ou torre de processo"),
    "galpao_grande": ("#94a3b8", "Galpão de processo ou expedição"), "processo": ("#a8b5c8", "Edifício de processo"), "apoio": ("#e2d5b8", "Apoio e administração"), "pequeno": ("#cbd5e1", "Construção de pequeno porte"),
}


def classifica(gm, nome):
    a = gm.area; per = gm.length; comp = 4 * math.pi * a / (per * per) if per else 0
    n = (nome or "").lower()
    if "caldeira" in n:
        return "caldeira", 85.0
    if "resfriamento" in n:
        return "torre_resfriamento", 18.0
    if "sdcd" in n or "controle" in n:
        return "apoio", 8.0
    if comp > 0.86 and 60 <= a <= 6000:      # planta quase circular: tanque / torre
        d = 2 * math.sqrt(a / math.pi)
        return "tanque", round(min(45.0, max(10.0, 0.9 * d)), 1)
    if a >= 20000:
        return "galpao_grande", 26.0
    if a >= 5000:
        return "galpao_grande", 22.0
    if a >= 1000:
        return "processo", 16.0
    if a >= 150:
        return "apoio", 9.0
    return "pequeno", 5.0


feats = []
usados = []
for g, t in osm_edif:
    if not g.centroid.within(area_sitio):
        continue
    gm = M(g); cat, h = classifica(gm, t.get("name"))
    if t.get("height"):
        h = float(str(t["height"]).replace("m", "").strip()); orig = "OpenStreetMap"
    elif t.get("building:levels"):
        h = float(t["building:levels"]) * 3.5; orig = "OpenStreetMap (pavimentos × 3,5 m)"
    else:
        orig = "estimada por tipologia"
    usados.append(g)
    feats.append((g, {"nome": t.get("name") or TIPOS[cat][1], "categoria": cat, "categoria_nome": TIPOS[cat][1], "cor": TIPOS[cat][0], "altura_m": h, "altura_origem": orig,
                      "area_m2": round(gm.area), "fonte": "OpenStreetMap"}))
for g, p in ms:
    if any(g.intersection(u).area > 0.3 * g.area for u in usados):
        continue
    gm = M(g)
    if gm.area < 25:
        continue
    cat, h = classifica(gm, None)
    feats.append((g, {"nome": TIPOS[cat][1], "categoria": cat, "categoria_nome": TIPOS[cat][1], "cor": TIPOS[cat][0], "altura_m": h, "altura_origem": "estimada por área e forma da pegada",
                      "area_m2": round(gm.area), "confianca_deteccao": round(float(p.get("confidence", -1)), 2), "fonte": "Microsoft Global ML Building Footprints"}))
for g, p in feats:
    c = g.centroid; p["dist_km"] = round(dist_km(f["lat"], f["lon"], c.y, c.x), 2)
fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": p, "geometry": mapping(shapely.set_precision(g, 1e-6))} for g, p in feats]}
(out / "edificios.geojson").write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")))
(out / "sitio_elementos.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": elementos}, ensure_ascii=False, separators=(",", ":")))
LIM = "Alturas ESTIMADAS por tipologia, área e forma da pegada: nenhuma fonte traz altura medida para este sítio. Pegadas detectadas por aprendizado de máquina podem fundir ou omitir construções. Uso ilustrativo; não serve para estudo de dispersão, sombra ou visibilidade."
register(f, "edificios", {"titulo": "Edificações da unidade (modelo 3D)", "dimensao": "economico", "n_feicoes": len(feats), "cobertura": "Global",
                          "fonte": "Microsoft Global ML Building Footprints (versão 2026-02-03) e OpenStreetMap", "url": "https://github.com/microsoft/GlobalMLBuildingFootprints",
                          "metodo": "Pegadas dentro do polígono industrial; edifícios nomeados no OpenStreetMap substituem a pegada automática sobreposta; altura atribuída por classe.", "limitacoes": LIM})
register(f, "sitio_elementos", {"titulo": "Lagoas, subestações, chaminés e vias internas", "dimensao": "economico", "n_feicoes": len(elementos), "fonte": "OpenStreetMap (API 0.6)",
                                "url": "https://www.openstreetmap.org", "limitacoes": "Mapeamento colaborativo incompleto; altura das chaminés estimada (120 m) quando não informada."})

# ——— GLB para Blender: X = leste, Y = cima, −Z = norte; metros a partir do centroide da unidade; terreno plano
mats = {k: i for i, k in enumerate(list(TIPOS) + ["chamine", "lagoa", "terreno"])}
cores = {**{k: v[0] for k, v in TIPOS.items()}, "chamine": "#ef4444", "lagoa": "#38bdf8", "terreno": "#3f4a3c"}
prims = {k: ([], []) for k in mats}   # posições, índices


def add_prisma(cat, poly_m, h, base=0.0):
    pos, idx = prims[cat]
    poly_m = shapely.geometry.polygon.orient(poly_m, 1.0)
    for tri in shapely.get_parts(shapely.constrained_delaunay_triangles(poly_m)):
        c = list(tri.exterior.coords)[:3]
        if shapely.geometry.Polygon(c).exterior.is_ccw is False:
            c = c[::-1]
        i0 = len(pos)
        pos += [(x, base + h, -y) for x, y in c]; idx += [i0, i0 + 1, i0 + 2]
    if h <= 0:
        return
    for ring in [poly_m.exterior] + list(poly_m.interiors):
        cs = list(ring.coords)
        for (x1, y1), (x2, y2) in zip(cs[:-1], cs[1:]):
            i0 = len(pos)
            pos += [(x1, base, -y1), (x2, base, -y2), (x2, base + h, -y2), (x1, base + h, -y1)]
            idx += [i0, i0 + 1, i0 + 2, i0, i0 + 2, i0 + 3]


add_prisma("terreno", M(site), 0.0, base=-0.05)
for g, p in feats:
    gm = M(g)
    for part in (gm.geoms if gm.geom_type == "MultiPolygon" else [gm]):
        add_prisma(p["categoria"], part.buffer(0), p["altura_m"])
for e in elementos:
    g = shape(e["geometry"])
    if e["properties"]["tipo"] == "chaminé":
        add_prisma("chamine", M(g).buffer(3.5, quad_segs=6), e["properties"]["altura_m"])
    elif e["properties"]["tipo"] == "lagoa":
        add_prisma("lagoa", M(g).buffer(0), 0.0, base=0.1)

buf = bytearray(); views, accs, mesh_prims, materials = [], [], [], []
for cat, (pos, idx) in prims.items():
    if not idx:
        continue
    P = np.asarray(pos, dtype=np.float32); I = np.asarray(idx, dtype=np.uint32)
    for arr, target in ((P, 34962), (I, 34963)):
        while len(buf) % 4:
            buf.append(0)
        views.append({"buffer": 0, "byteOffset": len(buf), "byteLength": arr.nbytes, "target": target}); buf += arr.tobytes()
    accs.append({"bufferView": len(views) - 2, "componentType": 5126, "count": len(P), "type": "VEC3", "min": P.min(0).tolist(), "max": P.max(0).tolist()})
    accs.append({"bufferView": len(views) - 1, "componentType": 5125, "count": len(I), "type": "SCALAR"})
    c = cores[cat].lstrip("#"); rgb = [round((int(c[i:i + 2], 16) / 255) ** 2.2, 4) for i in (0, 2, 4)]
    materials.append({"name": cat, "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": rgb + [1.0], "metallicFactor": 0.0, "roughnessFactor": 0.85}})
    mesh_prims.append({"attributes": {"POSITION": len(accs) - 2}, "indices": len(accs) - 1, "material": len(materials) - 1, "mode": 4})
gltf = {"asset": {"version": "2.0", "generator": "territorio-3d pipeline s07", "copyright": "Pegadas: Microsoft Global ML Building Footprints (ODbL) e colaboradores do OpenStreetMap (ODbL). Alturas estimadas."},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": f["id"]}], "meshes": [{"name": "sitio_industrial", "primitives": mesh_prims}],
        "materials": materials, "accessors": accs, "bufferViews": views, "buffers": [{"byteLength": len(buf)}],
        "extras": {"origem_lat": f["lat"], "origem_lon": f["lon"], "eixos": "X leste, Y cima, -Z norte; metros", "alturas": "estimadas por tipologia"}}
js = json.dumps(gltf, separators=(",", ":")).encode()
js += b" " * (-len(js) % 4); buf += b"\0" * (-len(buf) % 4)
glb = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(js) + 8 + len(buf)) + struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(buf), b"BIN\0") + bytes(buf)
modelos = ROOT / "data" / "modelos"; modelos.mkdir(parents=True, exist_ok=True)
(modelos / f"{f['id']}.glb").write_bytes(glb)
(out / "modelo_sitio.glb").write_bytes(glb)   # cópia para download na plataforma (não é carregada na cena: lá os edifícios são extrudados e clicáveis)

import collections
print(len(feats), "edificações |", dict(collections.Counter(p["categoria"] for _, p in feats)), "|", len(elementos), "elementos:", dict(collections.Counter(e["properties"]["tipo"] for e in elementos)))
print("área construída total (ha):", round(sum(p["area_m2"] for _, p in feats) / 1e4, 1), "| maior pegada (m²):", max(p["area_m2"] for _, p in feats))
print("GLB:", round(len(glb) / 1e3), "kB |", sum(len(i) // 3 for _, i in prims.values()), "triângulos")
