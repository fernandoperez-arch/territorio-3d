"""Etapa 3c (rápida) — mesma saída de s03c_subbacias.py, mas usando só as captações já baixadas
no recorte da unidade. Registra a fração de cada sub-bacia coberta pelo recorte."""
import json
import geopandas as gpd, pandas as pd
from shapely.geometry import box
from common import *

f = facility(); out = out_dir(f)
if (out / "subbacias.json").exists() and "cobertura" not in (out / "subbacias.json").read_text():
    raise SystemExit("subbacias.json completo já existe")
AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
BB = box(*bbox_of(f, max(f["raios_km"]) * 1.08))
sub = gpd.read_file(out / "balanco_hidrico.geojson")
sub["num"] = sub["Num_SUBUGRHI"].str.strip(); sub["nome"] = sub["Nome_SUBUGRHI"].str.strip()
sub["pct"] = pd.to_numeric(sub["Porcentagem_Balanco_Q95"], errors="coerce")
perto = sub[sub["dist_km"] <= 30]
cap = gpd.read_file(out / "captacoes.geojson")
cap = cap[(cap.tipo == "Captação") & (cap.vigente_cadastro) & cap.volume_anual_m3.notna()]
S_ANO = 365.25 * 24 * 3600
res = []
for _, r in perto.sort_values("dist_km").iterrows():
    t = cap[cap["sub_ugrhi"] == r["num"]]
    sup = float(t[t.fonte == "superficial"].volume_anual_m3.sum()); subt = float(t[t.fonte == "subterranea"].volume_anual_m3.sum())
    area = gpd.GeoSeries([r.geometry], crs=4326).to_crs(AEQ).area.iloc[0]
    cob = gpd.GeoSeries([r.geometry.intersection(BB)], crs=4326).to_crs(AEQ).area.iloc[0] / area
    dem = (sup + subt) / S_ANO
    q95 = dem / (r["pct"] / 100) if r["pct"] > 0 and cob > 0.9 else None
    c = r.geometry.representative_point()
    res.append({"num": r["num"], "nome": r["nome"], "dist_km": float(r["dist_km"]), "pct_outorgado_q95_2024": float(r["pct"]), "area_km2": round(area / 1e6, 1),
                "n_captacoes": int(len(t)), "vol_superficial_m3ano": round(sup), "vol_subterraneo_m3ano": round(subt), "demanda_outorgada_m3s": round(dem, 4),
                "q95_implicita_m3s": round(q95, 4) if q95 else None, "q95_oficial_m3s": None, "cobertura": round(float(cob), 3), "lat": round(c.y, 4), "lon": round(c.x, 4)})
(out / "subbacias.json").write_text(json.dumps({"gerado_em": HOJE, "subbacias": res,
    "metodo": "Demanda = soma dos volumes anuais das captações vigentes no CNARH dentro da sub-UGRHI ÷ segundos do ano. Q95 implícita = demanda ÷ percentual oficial (CRHi, 2024).",
    "limitacoes": "Fontes de datas diferentes (CNARH na data de acesso; indicador oficial de 2024): a Q95 implícita é estimativa de triagem e deve ser substituída pela Q95 do Plano de Bacia. Sub-bacias com menos de 90 % da área dentro do recorte baixado ficam sem Q95."}, ensure_ascii=False, indent=1))
register(f, "subbacias", {"titulo": "Demanda outorgada e disponibilidade de referência por sub-bacia", "dimensao": "agua", "n_feicoes": len(res),
                          "fonte": "ANA — CNARH (outorgas) e CRHi/SEMIL-SP (percentual outorgado/Q95, 2024)", "url": "https://dadosabertos.ana.gov.br",
                          "metodo": "Q95 implícita = demanda outorgada ÷ percentual oficial.", "limitacoes": "Estimativa de triagem; substituir pela Q95 do Plano de Bacia."})
for r in res:
    print(r["num"], r["nome"][:30], "| pct", r["pct_outorgado_q95_2024"], "| dem", r["demanda_outorgada_m3s"], "| q95", r["q95_implicita_m3s"], "| n", r["n_captacoes"], "| cob", r["cobertura"])
