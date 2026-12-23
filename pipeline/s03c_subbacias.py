"""Etapa 3c — base para cenários de água: demanda outorgada por sub-bacia (sub-UGRHI) em toda a
sua extensão e disponibilidade de referência (Q95) implícita no indicador oficial.

Q95 implícita = vazão média outorgada no CNARH ÷ (percentual oficial outorgado/Q95).
É uma estimativa de consistência entre duas fontes de datas diferentes; deve ser substituída
pelo Q95 do Plano de Bacia quando disponível (campo q95_oficial_m3s)."""
import json, urllib.parse
import geopandas as gpd, pandas as pd
from shapely.geometry import Point, box
from common import *

f = facility(); out = out_dir(f)
AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
sub = gpd.read_file(out / "balanco_hidrico.geojson")
sub["num"] = sub["Num_SUBUGRHI"].str.strip(); sub["nome"] = sub["Nome_SUBUGRHI"].str.strip()
sub["pct"] = pd.to_numeric(sub["Porcentagem_Balanco_Q95"], errors="coerce")
perto = sub[sub["dist_km"] <= 30].copy()
bb = perto.total_bounds
P1 = "https://portal1.snirh.gov.br"


def por_bbox(url, bb, page=1000):
    feats, off = [], 0
    while True:
        q = {"where": "1=1", "geometry": ",".join(f"{v:.5f}" for v in bb), "geometryType": "esriGeometryEnvelope", "inSR": 4326, "outSR": 4326,
             "spatialRel": "esriSpatialRelIntersects", "f": "geojson", "resultOffset": off, "resultRecordCount": page,
             "outFields": "*"}
        fc = fetch_json(url + "/query?" + urllib.parse.urlencode(q), timeout=300, tries=4)
        fs = fc.get("features", []); feats += fs
        print(f"   +{len(fs)}", flush=True)
        if len(fs) < page:
            break
        off += page
    return gpd.GeoDataFrame.from_features(feats, crs=4326) if feats else gpd.GeoDataFrame(geometry=[], crs=4326)


def num(v):
    try:
        x = float(v); return x if x == x else None
    except Exception:  # noqa: BLE001
        return None


gs = []
for url, origem in ((f"{P1}/arcgis/rest/services/DADOSABERTOS/outorgas_estaduais_superficial/MapServer/0", "superficial"),
                    (f"{P1}/server/rest/services/Hosted/outorgas_estaduais_subterraneas/FeatureServer/0", "subterranea")):
    g = por_bbox(url, bb)
    g["origem"] = origem
    gs.append(g)
g = pd.concat(gs, ignore_index=True)
g = g[(g["tin_ds"].fillna("Captação") == "Captação") & g["tsp_ds"].isin(["Outorgado", "Autorizado", "Uso Insignificante"])].copy()
tch = g["tch_ds"] if "tch_ds" in g.columns else pd.Series([None] * len(g), index=g.index)
g["fonte"] = [("subterranea" if o == "subterranea" or t == "Poço" else "superficial") for o, t in zip(g["origem"], tch)]


def vol(r):
    v = num(r.get("int_qt_volumeanual"))
    if v is None:
        q = num(r.get("int_qt_vazaomedia")) or num(r.get("out_dad_qt_vazaodia")) or num(r.get("int_qt_vazaomaxima"))
        h, d = num(r.get("out_dad_qt_horas")), num(r.get("out_dad_qt_dia"))
        v = q * h * d * 12 if q and h and d else None
    return v
g["vol"] = g.apply(vol, axis=1)
g = g[g["vol"].notna()].drop_duplicates(subset=["int_cd", "origem"])
j = gpd.sjoin(g, perto[["num", "geometry"]], how="inner", predicate="within")
S_ANO = 365.25 * 24 * 3600
res = []
for _, r in perto.sort_values("dist_km").iterrows():
    t = j[j["num"] == r["num"]]
    sup = float(t[t.fonte == "superficial"]["vol"].sum()); subt = float(t[t.fonte == "subterranea"]["vol"].sum())
    dem = (sup + subt) / S_ANO
    q95 = dem / (r["pct"] / 100) if r["pct"] and r["pct"] > 0 else None
    c = r.geometry.representative_point()
    res.append({"num": r["num"], "nome": r["nome"], "dist_km": float(r["dist_km"]), "pct_outorgado_q95_2024": float(r["pct"]),
                "area_km2": round(float(gpd.GeoSeries([r.geometry], crs=4326).to_crs(AEQ).area.iloc[0] / 1e6), 1),
                "n_captacoes": int(len(t)), "vol_superficial_m3ano": round(sup), "vol_subterraneo_m3ano": round(subt),
                "demanda_outorgada_m3s": round(dem, 4), "q95_implicita_m3s": round(q95, 4) if q95 else None, "q95_oficial_m3s": None,
                "lat": round(c.y, 4), "lon": round(c.x, 4)})
(out / "subbacias.json").write_text(json.dumps({"gerado_em": HOJE, "subbacias": res,
    "metodo": "Demanda = soma dos volumes anuais das captações vigentes no CNARH em toda a sub-UGRHI ÷ segundos do ano. Q95 implícita = demanda ÷ percentual oficial (CRHi, 2024).",
    "limitacoes": "Fontes de datas diferentes (CNARH na data de acesso; indicador oficial de 2024). Substituir pela Q95 do Plano de Bacia. Não há propagação de montante para jusante."}, ensure_ascii=False, indent=1))
register(f, "subbacias", {"titulo": "Demanda outorgada e disponibilidade de referência por sub-bacia", "dimensao": "agua", "n_feicoes": len(res),
                          "fonte": "ANA — CNARH (outorgas) e CRHi/SEMIL-SP (percentual outorgado/Q95, 2024)", "url": "https://dadosabertos.ana.gov.br",
                          "metodo": "Q95 implícita = demanda outorgada ÷ percentual oficial.", "limitacoes": "Estimativa de triagem; substituir pela Q95 do Plano de Bacia."})
for r in res:
    print(r["num"], r["nome"][:34], "| pct", r["pct_outorgado_q95_2024"], "| dem m3/s", r["demanda_outorgada_m3s"], "| q95 impl", r["q95_implicita_m3s"], "| n", r["n_captacoes"])
