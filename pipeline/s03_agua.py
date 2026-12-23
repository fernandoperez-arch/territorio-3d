"""Etapa 3 — água: pontos de captação/lançamento outorgados, balanço hídrico e usos consuntivos.
Fonte: ANA/SNIRH (Dados Abertos) — cobertura nacional."""
import json, urllib.parse, sys
import geopandas as gpd, pandas as pd
from shapely.geometry import Point, box
from common import *

f = facility(); out = out_dir(f)
BB = bbox_of(f, max(f["raios_km"]) * 1.08)
pt = Point(f["lon"], f["lat"])
AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
muns = json.loads((out / "municipios.json").read_text())
lac = []


def q(url, params, timeout=300):
    return fetch_json(url + "/query?" + urllib.parse.urlencode(params), timeout=timeout, tries=4)


def por_bbox(url, bb=BB, page=1000):
    feats, off = [], 0
    while True:
        fc = q(url, {"where": "1=1", "geometry": ",".join(f"{v:.5f}" for v in bb), "geometryType": "esriGeometryEnvelope", "inSR": 4326,
                     "outSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "f": "geojson",
                     "resultOffset": off, "resultRecordCount": page})
        fs = fc.get("features", []); feats += fs
        print(f"   {url.split('/')[-3]}: +{len(fs)}", flush=True)
        if len(fs) < page:
            break
        off += page
    return gpd.GeoDataFrame.from_features(feats, crs=4326) if feats else gpd.GeoDataFrame(geometry=[], crs=4326)


def grava(lid, g, meta):
    g = g[g.geometry.notna() & ~g.geometry.is_empty].copy()
    p = gpd.GeoSeries([pt], crs=4326).to_crs(AEQ).iloc[0]
    g["dist_km"] = (g.to_crs(AEQ).distance(p) / 1000).round(2)
    for c in g.columns:
        if c != "geometry" and g[c].dtype == object:
            g[c] = g[c].map(lambda v: v.strip() if isinstance(v, str) else v)
    # cadastros brutos de outorga trazem nome e CPF de pessoas físicas: ficam fora de /public
    bruto = lid.startswith("outorgas_")
    destino = (ROOT / "data" / "processed" / f["id"]) if bruto else out
    destino.mkdir(parents=True, exist_ok=True)
    n = write_geojson(destino / f"{lid}.geojson", g.sort_values("dist_km"))
    if not bruto:
        register(f, lid, {**meta, "n_feicoes": n})
    return g


P1 = "https://portal1.snirh.gov.br"
M = {"cobertura": "Brasil", "dimensao": "agua", "url": "https://dadosabertos.ana.gov.br"}
for lid, url, tit in (
    ("outorgas_superficiais", f"{P1}/arcgis/rest/services/DADOSABERTOS/outorgas_estaduais_superficial/MapServer/0", "Outorgas estaduais — interferências superficiais"),
    ("outorgas_subterraneas", f"{P1}/server/rest/services/Hosted/outorgas_estaduais_subterraneas/FeatureServer/0", "Outorgas estaduais — poços (subterrâneas)"),
    ("outorgas_federais", f"{P1}/arcgis/rest/services/DADOSABERTOS/outorgas_federais_superficial/MapServer/4", "Outorgas federais — superficiais"),
):
    try:
        g = por_bbox(url)
        if len(g):
            g = gpd.clip(g, box(*BB))
            grava(lid, g, {**M, "titulo": tit, "fonte": "ANA — CNARH/Dados Abertos (outorgas emitidas pelos órgãos gestores estaduais e pela ANA)",
                          "limitacoes": "Vazão outorgada é o teto autorizado, não a vazão efetivamente captada. Cadastro depende do envio dos órgãos estaduais."})
            print(lid, "colunas:", [c for c in g.columns if c != "geometry"][:40])
        else:
            lac.append({"camada": lid, "motivo": "sem feições no recorte", "url": url})
    except Exception as e:  # noqa: BLE001
        lac.append({"camada": lid, "motivo": str(e)[:200], "url": url}); print("  FALHOU", lid, str(e)[:150])

# Balanço hídrico quantitativo por microbacia (ANA) — 2020, 2040 e 2040 com mudança do clima
for host in ("https://www.snirh.gov.br", P1):
    ok = 0
    for lid, svc, tit in (("balanco_ana_2020", "Balanco_Hidrico_Quantitativo_Microbacia_2020", "Balanço hídrico por microbacia — 2020"),
                          ("balanco_ana_2040", "Balanco_Hidrico_Quantitativo_Microbacia_2040", "Balanço hídrico por microbacia — cenário 2040"),
                          ("balanco_ana_2040_mc", "Balanco_Hidrico_Quantitativo_Microbacia_2040_mc", "Balanço hídrico por microbacia — 2040 com mudança do clima")):
        if (out / f"{lid}.geojson").exists():
            ok += 1; continue
        try:
            g = por_bbox(f"{host}/arcgis/rest/services/SPR/{svc}/FeatureServer/0", page=500)
            if len(g):
                g = gpd.clip(g, box(*BB)); g["geometry"] = g.to_crs(AEQ).simplify(40).to_crs(4326)
                grava(lid, g, {**M, "titulo": tit, "fonte": "ANA — Conjuntura dos Recursos Hídricos / Plano Nacional de Recursos Hídricos 2022-2040",
                              "metodo": "Razão entre demanda consuntiva e disponibilidade hídrica por microbacia (ottobacia).",
                              "limitacoes": "Cenários 2040 são projeções da ANA; não incluem empreendimentos específicos ainda não licenciados."})
                print(lid, "colunas:", [c for c in g.columns if c != "geometry"][:30]); ok += 1
        except Exception as e:  # noqa: BLE001
            print("  FALHOU", lid, host, str(e)[:120])
    if ok == 3:
        break

# Usos consuntivos por município (ANA, base 2022): retirada por setor, 1931–2040
try:
    svc = None
    for host in ("https://www.snirh.gov.br", P1):
        try:
            svc = fetch_json(f"{host}/arcgis/rest/services/SPR/Usos_Consuntivos_da_Agua_2022/FeatureServer?f=json", timeout=200, tries=2)
            base = f"{host}/arcgis/rest/services/SPR/Usos_Consuntivos_da_Agua_2022/FeatureServer"; break
        except Exception as e:  # noqa: BLE001
            print("  usos:", host, str(e)[:100])
    cods = ",".join(m["codigo_ibge"] for m in muns)
    linhas = []
    camadas = [(l["id"], l["name"]) for l in svc.get("layers", []) + svc.get("tables", [])]
    (out / "_usos_camadas.json").write_text(json.dumps(camadas, ensure_ascii=False, indent=1))
    campo = None
    for lid_, nome in camadas:
        if "Munic" not in nome:
            continue
        info = fetch_json(f"{base}/{lid_}?f=json", timeout=200)
        cs = [c["name"] for c in info["fields"]]
        cod = next((c for c in cs if c.lower() in ("cd_mun", "cdmun", "cod_mun", "geocodigo", "cd_geocmu", "codmun", "cd_ibge", "cod_ibge")), None)
        if cod is None:
            print("   sem campo de código:", nome, cs[:12]); continue
        tipo = next(c["type"] for c in info["fields"] if c["name"] == cod)
        lista = cods if "String" not in tipo else ",".join(f"'{m['codigo_ibge']}'" for m in muns)
        r = q(f"{base}/{lid_}", {"where": f"{cod} IN ({lista})", "outFields": "*", "returnGeometry": "false", "f": "json"})
        for ft in r.get("features", []):
            linhas.append({"camada": nome, **ft["attributes"]})
        print(f"   {nome}: {len(r.get('features', []))}", flush=True)
    (out / "usos_consuntivos_bruto.json").write_text(json.dumps(linhas, ensure_ascii=False))
    register(f, "usos_consuntivos", {**M, "titulo": "Usos consuntivos da água por município (retirada por setor)", "n_feicoes": len(linhas),
                                     "fonte": "ANA — Manual de Usos Consuntivos da Água no Brasil (base 2022)", "url": "https://www.snirh.gov.br/usos-da-agua/",
                                     "metodo": "Estimativa por coeficientes técnicos setoriais; série histórica e projeção até 2040.",
                                     "limitacoes": "Estimativa, não medição. Projeção não considera empreendimentos específicos."})
except Exception as e:  # noqa: BLE001
    lac.append({"camada": "usos_consuntivos", "motivo": str(e)[:200]}); print("  FALHOU usos consuntivos", str(e)[:200])

(out / "lacunas_agua.json").write_text(json.dumps(lac, ensure_ascii=False, indent=1))
print("FIM agua; lacunas:", lac)
