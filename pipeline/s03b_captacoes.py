"""Etapa 3b — normaliza as outorgas (ANA/CNARH) em um único cadastro de interferências
hídricas e calcula agregados por finalidade, município, sub-UGRHI e ano de vencimento.
Privacidade: usuários pessoa física (CPF) são anonimizados; só CNPJ é mantido."""
import json, re, datetime as dt
import geopandas as gpd, pandas as pd
from common import *

f = facility(); out = out_dir(f)


def iso(v):
    if v in (None, "", "None"):
        return None
    s = str(v)
    m = re.match(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m:
        return f"{m[3]}-{m[2]}-{m[1]}"
    try:
        return (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=float(s))).date().isoformat()
    except Exception:  # noqa: BLE001
        return None


def num(v):
    try:
        x = float(v)
        return x if x == x else None
    except Exception:  # noqa: BLE001
        return None


def usuario(nome, doc):
    d = re.sub(r"\D", "", str(doc or ""))
    if len(d) == 14:
        return (str(nome or "").strip().title() or "Pessoa jurídica"), f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return "Pessoa física (identidade omitida)", None


rows = []
for arq, origem in (("outorgas_superficiais", "superficial"), ("outorgas_subterraneas", "subterranea")):
    p = ROOT / "data" / "processed" / f["id"] / f"{arq}.geojson"   # brutos ficam fora de /public (contêm CPF)
    if not p.exists():
        continue
    g = gpd.read_file(p)
    for _, r in g.iterrows():
        nome, cnpj = usuario(r.get("emp_nm_empreendimento"), r.get("emp_nu_cpfcnpj"))
        tch = str(r.get("tch_ds") or "")
        fonte = "subterranea" if origem == "subterranea" or tch == "Poço" else "superficial"
        tipo = str(r.get("tin_ds") or "Captação")
        q = num(r.get("int_qt_vazaomedia")) or num(r.get("out_dad_qt_vazaodia")) or num(r.get("int_qt_vazaomaxima"))
        h = num(r.get("out_dad_qt_horas")); dias = num(r.get("out_dad_qt_dia"))
        vol = num(r.get("int_qt_volumeanual"))
        if vol is None and q and h and dias:
            vol = q * h * dias * 12
        rows.append({"id": str(r.get("int_cd")), "tipo": tipo, "fonte": fonte, "usuario": nome, "cnpj": cnpj,
                     "finalidade": str(r.get("tfn_ds") or "Não informada"), "corpo_hidrico": r.get("int_nm_corpohidrico"),
                     "aquifero": r.get("tap_ds"), "municipio": str(r.get("ing_nm_municipio") or "").title(),
                     "comite": r.get("ing_nm_comiteestadual"), "ottobacia": r.get("ing_cd_ottobacia_trecho"),
                     "vazao_m3h": round(q, 2) if q else None, "horas_dia": h, "dias_mes": dias,
                     "volume_anual_m3": round(vol) if vol else None, "situacao": r.get("tsp_ds"), "fase": r.get("tsf_ds"),
                     "ato": r.get("out_nu_ato"), "inicio": iso(r.get("out_dt_outorgainicial")), "validade": iso(r.get("out_dt_outorgafinal")),
                     "profundidade_m": num(r.get("asb_nu_profundidadefinal")), "orgao": r.get("org_nm"),
                     "dist_km": r["dist_km"], "geometry": r.geometry})
g = gpd.GeoDataFrame(rows, crs=4326).drop_duplicates(subset=["id", "fonte"])
VIG = {"Outorgado", "Autorizado", "Uso Insignificante"}
g["vigente_cadastro"] = g["situacao"].isin(VIG)

# sub-UGRHI de cada ponto (quando a camada estadual existe)
if (out / "balanco_hidrico.geojson").exists():
    sub = gpd.read_file(out / "balanco_hidrico.geojson")[["Num_SUBUGRHI", "Nome_SUBUGRHI", "geometry"]]
    sub["Num_SUBUGRHI"] = sub["Num_SUBUGRHI"].str.strip(); sub["Nome_SUBUGRHI"] = sub["Nome_SUBUGRHI"].str.strip()
    g = gpd.sjoin(g, sub, how="left", predicate="within").drop(columns="index_right").rename(columns={"Num_SUBUGRHI": "sub_ugrhi", "Nome_SUBUGRHI": "sub_ugrhi_nome"})
n = write_geojson(out / "captacoes.geojson", g.sort_values("dist_km"), precision=5)
register(f, "captacoes", {"titulo": "Pontos de captação, lançamento e barramento outorgados", "dimensao": "agua", "n_feicoes": n, "cobertura": "Brasil",
                          "fonte": "ANA — CNARH/Dados Abertos: outorgas estaduais superficiais e subterrâneas (órgão emissor em SP: SP Águas/DAEE)",
                          "url": "https://dadosabertos.ana.gov.br", "unidade": "vazão em m³/h; volume em m³/ano",
                          "metodo": "União das bases superficial e subterrânea; volume anual = vazão × horas/dia × dias/mês × 12 quando não informado.",
                          "limitacoes": "Vazão outorgada é o teto autorizado, não o consumo medido. Registros de pessoa física tiveram nome e CPF omitidos. Situação e validade conforme o cadastro na data de acesso."})

cap = g[(g.tipo == "Captação") & g.vigente_cadastro & g.volume_anual_m3.notna()].copy()
cap["ano_validade"] = cap["validade"].str[:4]


def agg(col):
    t = cap.groupby([col, "fonte"], dropna=False).agg(n=("id", "count"), vazao_m3h=("vazao_m3h", "sum"), volume_anual_m3=("volume_anual_m3", "sum")).reset_index()
    return json.loads(t.round(1).to_json(orient="records", force_ascii=False))


top = cap[cap.cnpj.notna()].groupby("cnpj").agg(usuario=("usuario", lambda s: s.mode().iat[0]), n=("id", "count"), vazao_m3h=("vazao_m3h", "sum"), volume_anual_m3=("volume_anual_m3", "sum"),
                                                         dist_km=("dist_km", "min")).reset_index().sort_values("volume_anual_m3", ascending=False).head(40)
res = {"gerado_em": HOJE, "n_interferencias": int(len(g)), "n_captacoes_vigentes_com_volume": int(len(cap)),
       "por_tipo": g.groupby(["tipo", "fonte"]).size().reset_index(name="n").to_dict("records"),
       "por_finalidade": agg("finalidade"), "por_municipio": agg("municipio"),
       "por_sub_ugrhi": agg("sub_ugrhi") if "sub_ugrhi" in cap else [], "por_ano_validade": agg("ano_validade"),
       "maiores_usuarios_pj": json.loads(top.round(1).to_json(orient="records", force_ascii=False)),
       "por_raio": [{"raio_km": k, "n": int((cap.dist_km <= k).sum()), "vazao_m3h": round(float(cap[cap.dist_km <= k].vazao_m3h.sum()), 1),
                     "volume_anual_m3": round(float(cap[cap.dist_km <= k].volume_anual_m3.sum()))} for k in f["raios_km"]]}
(out / "agua_resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
print("interferências:", len(g), "| captações vigentes c/ volume:", len(cap))
print("por raio:", res["por_raio"])
print("finalidades:", sorted([(r["finalidade"], r["fonte"], round(r["volume_anual_m3"] / 1e6, 2)) for r in res["por_finalidade"]], key=lambda x: -x[2])[:10])
print("top PJ:", [(r["usuario"][:28], round(r["volume_anual_m3"] / 1e6, 2), r["dist_km"]) for r in res["maiores_usuarios_pj"][:10]])
print("sub-UGRHI:", sorted([(r["sub_ugrhi"], r["fonte"], round(r["volume_anual_m3"] / 1e6, 1)) for r in res["por_sub_ugrhi"]], key=lambda x: -x[2])[:8])
