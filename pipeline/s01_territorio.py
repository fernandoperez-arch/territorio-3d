"""Etapa 1 — recorte territorial: raios de análise e municípios interceptados.
Fonte: IBGE, API de malhas territoriais v3 e API de localidades."""
import json
import geopandas as gpd
from shapely.geometry import Point, shape, mapping
from common import *

f = facility()
out = out_dir(f)
pt = Point(f["lon"], f["lat"])

# Raios de análise
feats = []
for km in f["raios_km"]:
    poly = geodesic_buffer(f["lat"], f["lon"], km)
    feats.append({"type": "Feature", "properties": {"raio_km": km}, "geometry": mapping(poly)})
write_geojson(out / "raios.geojson", {"type": "FeatureCollection", "features": feats})
register(f, "raios", {"titulo": "Raios de análise", "fonte": "Elaboração própria — círculos geodésicos WGS84",
                      "metodo": "Buffer geodésico a partir do centroide do polígono industrial",
                      "n_feicoes": len(feats), "limitacoes": "Raio é proxy de triagem; não equivale a área de influência de um impacto."})

# Malha municipal do Brasil (qualidade mínima) para descobrir os municípios interceptados
br = fetch_json("https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR?intrarregiao=municipio"
                "&qualidade=minima&formato=application/vnd.geo%2Bjson", timeout=300)
g = gpd.GeoDataFrame.from_features(br["features"], crs=4674).to_crs(4326)
rmax = geodesic_buffer(f["lat"], f["lon"], max(f["raios_km"]))
sel = g[g.intersects(rmax)].copy()
nomes = {str(m["id"]): m for m in fetch_json("https://servicodados.ibge.gov.br/api/v1/localidades/municipios")}

rows = []
for cod in sel["codarea"]:
    gj = fetch_json(f"https://servicodados.ibge.gov.br/api/v3/malhas/municipios/{cod}"
                    "?qualidade=maxima&formato=application/vnd.geo%2Bjson")
    geom = shape(gj["features"][0]["geometry"])
    m = nomes[cod]
    uf = m["microrregiao"]["mesorregiao"]["UF"]["sigla"] if m.get("microrregiao") else m["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]
    c = geom.representative_point()
    d = 0.0 if geom.contains(pt) else None
    if d is None:
        from shapely.ops import nearest_points
        p2 = nearest_points(geom, pt)[0]
        d = dist_km(f["lat"], f["lon"], p2.y, p2.x)
    rows.append({"codigo_ibge": cod, "nome": m["nome"], "uf": uf, "dist_km": round(d, 1),
                 "menor_raio_km": next(k for k in f["raios_km"] if d <= k),
                 "sede_do_caso": cod == f["codigo_ibge"], "lat_ref": round(c.y, 5), "lon_ref": round(c.x, 5),
                 "geometry": geom})
mun = gpd.GeoDataFrame(rows, crs=4326).sort_values("dist_km")
aeq = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
mun["area_km2"] = (mun.to_crs(aeq).area / 1e6).round(1)
n = write_geojson(out / "municipios.geojson", mun)
register(f, "municipios", {"titulo": "Municípios interceptados pelo maior raio", "fonte": "IBGE — Malhas territoriais (API v3), qualidade máxima",
                           "url": "https://servicodados.ibge.gov.br/api/docs/malhas?versao=3", "ano_referencia": 2022,
                           "escala": "1:250.000 (malha municipal)", "datum_origem": "SIRGAS 2000", "n_feicoes": n})
(out / "municipios.json").write_text(json.dumps(mun.drop(columns="geometry").to_dict("records"), ensure_ascii=False, indent=1))

# Contexto estadual simplificado (todos os municípios das UFs tocadas)
ufs = sorted(set(mun["uf"]))
ctx = g[g["codarea"].str[:2].isin({c[:2] for c in mun["codigo_ibge"]})].copy()
ctx["nome"] = ctx["codarea"].map(lambda c: nomes[c]["nome"])
ctx = ctx.rename(columns={"codarea": "codigo_ibge"})
n = write_geojson(out / "contexto_uf.geojson", ctx, precision=3)
register(f, "contexto_uf", {"titulo": f"Municípios de {', '.join(ufs)} (contexto)", "fonte": "IBGE — Malhas territoriais (API v3), qualidade mínima",
                            "url": "https://servicodados.ibge.gov.br/api/docs/malhas?versao=3", "n_feicoes": n})
print(mun[["codigo_ibge", "nome", "uf", "dist_km", "menor_raio_km", "area_km2"]].to_string(index=False))
