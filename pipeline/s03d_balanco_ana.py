"""Etapa 3d — resumo do balanço hídrico oficial da ANA (2020, 2040, 2040 com mudança do clima)
na microbacia do sítio, no tronco do rio principal e por raio de análise."""
import json
import geopandas as gpd
from shapely.geometry import Point
from common import *

f = facility(); out = out_dir(f); pt = Point(f["lon"], f["lat"])
cen = [("2020", "balanco_ana_2020", "DEM_RET20", "Situação 2020"), ("2040", "balanco_ana_2040", "DEM_RET40", "Projeção 2040"),
       ("2040_mc", "balanco_ana_2040_mc", "DEM_RET40MC", "Projeção 2040 com mudança do clima")]
res = {"gerado_em": HOJE, "cenarios": [], "fonte": "ANA — balanço hídrico quantitativo por microbacia (Conjuntura / PNRH 2022–2040)",
       "nota": "BAL_PERC = demanda de retirada acumulada ÷ disponibilidade Q95 da microbacia. No tronco de rios regularizados a Q95 inclui a vazão que vem de montante."}
for cid, arq, dem, rot in cen:
    p = out / f"{arq}.geojson"
    if not p.exists():
        continue
    g = gpd.read_file(p)
    linha = {"id": cid, "rotulo": rot}
    s = g[g.contains(pt)]
    if len(s):
        r = s.iloc[0]
        linha["sitio"] = {"cobacia": r["COBACIA"], "rio": r["NORIOCOMP"] or None, "q95_m3s": round(float(r["DISP_Q95"]), 4), "demanda_m3s": round(float(r[dem]), 4),
                          "demanda_acumulada_m3s": round(float(r["DEM_ACM"]), 4), "bal_perc": round(float(r["BAL_PERC"]), 1), "classe": r["CLASSE"]}
    t = g[g["DISP_Q95"] >= g["DISP_Q95"].max() * 0.5].sort_values("dist_km").head(1)  # trecho mais próximo do rio principal
    if len(t):
        r = t.iloc[0]
        linha["tronco"] = {"rio": (r["NORIOCOMP"] or "").replace("Tiet2", "Tietê").replace("Tiet", "Tietê").replace("Tietêê", "Tietê") or None, "dist_km": float(r["dist_km"]),
                           "q95_m3s": round(float(r["DISP_Q95"]), 1), "demanda_acumulada_m3s": round(float(r["DEM_ACM"]), 2), "bal_perc": round(float(r["BAL_PERC"]), 1), "classe": r["CLASSE"]}
    linha["por_raio"] = [{"raio_km": k, **{c: int(((g["dist_km"] <= k) & (g["CLASSE"] == c)).sum()) for c in ["baixo", "mediano", "alto", "muito alto", "crítico"]},
                          "demanda_m3s": round(float(g[g["dist_km"] <= k][dem].sum()), 3)} for k in f["raios_km"]]
    res["cenarios"].append(linha)
(out / "balanco_ana_resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
for c in res["cenarios"]:
    print(c["id"], "| sítio", c.get("sitio", {}).get("bal_perc"), c.get("sitio", {}).get("classe"), "| tronco", c.get("tronco"))
