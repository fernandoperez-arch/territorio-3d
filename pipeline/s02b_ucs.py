"""Etapa 2b — unidades de conservação de todas as esferas (CNUC/MMA), cobertura nacional."""
import json, urllib.parse
import geopandas as gpd
from shapely.geometry import Point
from common import *

f = facility(); out = out_dir(f)
bb = bbox_of(f, 110); AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
g = None
for layer in ("MMA:cnuc_26_07_31", "MMA:cnuc_2026_03_atualizado", "MMA:cnuc_2025_08"):
    q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer, "srsName": "EPSG:4326", "outputFormat": "application/json",
         "bbox": ",".join(f"{v:.5f}" for v in bb) + ",EPSG:4326"}
    try:
        fc = fetch_json("https://geoservicos.inde.gov.br/geoserver/MMA/ows?" + urllib.parse.urlencode(q), timeout=240)
        if fc.get("features"):
            g = gpd.GeoDataFrame.from_features(fc["features"], crs=4326); usado = layer; break
    except Exception as e:  # noqa: BLE001
        print("  falhou", layer, str(e)[:100])
if g is None:
    raise SystemExit("CNUC indisponível")
c = g.geometry.iloc[0].representative_point()
if not (bb[0] - 3 <= c.x <= bb[2] + 3):
    from shapely.ops import transform
    g["geometry"] = g.geometry.map(lambda geom: transform(lambda x, y, z=None: (y, x), geom))
print(usado, len(g), list(g.columns)[:30])
g["geometry"] = g.geometry.make_valid()
p = gpd.GeoSeries([Point(f["lon"], f["lat"])], crs=4326).to_crs(AEQ).iloc[0]
g["dist_km"] = (g.to_crs(AEQ).distance(p) / 1000).round(2)
g["geometry"] = g.to_crs(AEQ).simplify(30).to_crs(4326)
keep = [c for c in g.columns if c.lower() in ("nome_uc", "nome", "categoria", "grupo", "esfera", "ano_cria", "ano_criacao", "area_ha", "uf", "municipio", "municipios", "bioma", "plano_manejo", "plano_mane", "cd_cnuc", "codigo_uc", "gid7", "categoria_iucn", "situacao", "org_gestor", "orgao_gestor", "ato_legal", "ato_lega_1", "quali_pol")]
g = g[keep + ["dist_km", "geometry"]].sort_values("dist_km")
n = write_geojson(out / "ucs.geojson", g)
register(f, "ucs", {"titulo": "Unidades de conservação (federais, estaduais, municipais e RPPN)", "dimensao": "biodiversidade", "n_feicoes": n, "cobertura": "Brasil",
                    "fonte": f"MMA — Cadastro Nacional de Unidades de Conservação (CNUC), camada {usado.split(':')[1]}", "url": "https://cnuc.mma.gov.br",
                    "dist_min_km": float(g["dist_km"].min()), "limitacoes": "Recorte ampliado a 110 km. Zonas de amortecimento não fazem parte desta camada."})
print(g.drop(columns="geometry").head(8).to_string())
