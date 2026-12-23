"""s09b — Vulnerabilidade social intraurbana por setor censitário ("quem mais sofre com os impactos").

Gera public/data/<unidade>/setores_censitarios.geojson para os municípios do núcleo
(dist_km <= RAIO_NUCLEO_KM em municipios.json), com:
  - malha de setores do Censo 2022 (IBGE) e grupo do IPVS 2022 — shapefile da Fundação SEADE;
  - Censo 2022, Agregados por Setores Censitários (IBGE): população, domicílios, moradores por
    domicílio, cor ou raça, alfabetização, água, esgoto e lixo;
  - renda: o IBGE ainda não publicou rendimento por setor do Censo 2022; usa-se o rendimento
    médio do responsável do Censo 2010 (base do IPVS 2010/SEADE), trazido para a malha de 2022
    por sobreposição de área com a malha de 2010 (camada datageo:IPVS2010, DataGEO/SP);
  - grupo do IPVS 2010 (mesma sobreposição), para comparação com a edição 2022.

Sigilo estatístico: células suprimidas pelo IBGE ("X") ficam nulas, assim como qualquer
percentual que dependa delas; nada é reconstituído.

Uso (a partir de pipeline/):  python3 s09b_setores.py [id_da_unidade]
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

from common import HOJE, RAW, dist_km, facility, fetch, out_dir, register, write_geojson
from s09_social import baixa, lacuna, log, num, seade, slug, LACUNAS  # noqa: F401  (reusa utilidades; não roda o s09)

csv.field_size_limit(10 ** 9)

RAIO_NUCLEO_KM = 25
F = facility()
OUT = out_dir(F)
MUN = json.loads((OUT / "municipios.json").read_text())
NUCLEO = [m for m in MUN if m.get("dist_km") is not None and m["dist_km"] <= RAIO_NUCLEO_KM]
COD = [m["codigo_ibge"] for m in NUCLEO]
NOME = {m["codigo_ibge"]: m["nome"] for m in NUCLEO}
SOCIAL = RAW / "social"
UTM = 31982          # SIRGAS 2000 / UTM 22S (metros) — áreas, centroides e simplificação
SM_2010 = 510.0      # salário mínimo de 2010 (referência do Censo 2010)

IBGE_AGR = "https://ftp.ibge.gov.br/Censos/Censo_Demografico_2022/Agregados_por_Setores_Censitarios/Agregados_por_Setor_csv/"
DATAGEO = "https://datageo.ambiente.sp.gov.br/geoserver/datageo/ows"
IPVS2010_NOMES = {1: "Baixíssima vulnerabilidade", 2: "Vulnerabilidade muito baixa", 3: "Vulnerabilidade baixa",
                  4: "Vulnerabilidade média", 5: "Vulnerabilidade alta (urbanos)",
                  6: "Vulnerabilidade muito alta (aglomerados subnormais urbanos)", 7: "Vulnerabilidade alta (rurais)"}


# --------------------------------------------------------------------------
# Censo 2022 — Agregados por Setores Censitários
# --------------------------------------------------------------------------
def agregado(padrao: str, colunas: list[str]) -> dict:
    """Lê um tema dos agregados por setor (CSV nacional dentro do zip), só os setores do núcleo.

    Devolve {cd_setor: {coluna: texto}}; 'X' (sigilo) e '.' são preservados como texto para virar None depois.
    """
    lista = fetch(IBGE_AGR, timeout=120).decode("latin1")
    nome = sorted(set(re.findall(rf'href="({padrao}[^"]*\.zip)"', lista)))[-1]   # versão mais recente do tema
    z = baixa(IBGE_AGR + nome, SOCIAL / "censo2022_setores" / nome)
    zf = zipfile.ZipFile(z)
    membro = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
    prefixos = set(COD)
    out = {}
    with zf.open(membro) as fh:
        rd = csv.reader(io.TextIOWrapper(fh, encoding="latin1"), delimiter=";")
        cab = [c.strip().strip('"') for c in next(rd)]
        up = [c.upper() for c in cab]
        idx = {c: up.index(c.upper()) for c in colunas if c.upper() in up}
        falta = [c for c in colunas if c not in idx]
        if falta:
            raise RuntimeError(f"{nome}: colunas ausentes {falta}")
        for r in rd:
            s = r[0].strip().strip('"')
            if s[:7] in prefixos:
                out[s[:15]] = {c: r[i].strip() for c, i in idx.items()}
    log(f"   {nome}: {len(out)} setores do núcleo")
    return out, nome


def v(d: dict | None, k: str):
    """Valor numérico ou None (suprimido/ausente)."""
    return num(d.get(k)) if d else None


def pct(numer, denom, complemento=False):
    if numer is None or denom is None or denom <= 0:
        return None
    p = 100.0 * numer / denom
    return round(max(0.0, 100.0 - p) if complemento else min(100.0, p), 1)   # temas têm universos ligeiramente diferentes


# --------------------------------------------------------------------------
# Malha 2022 + IPVS 2022 (SEADE)
# --------------------------------------------------------------------------
def malha_2022() -> gpd.GeoDataFrame:
    z = seade("seade-ipvs", "ipvs_2022.zip")
    pasta = z.parent / "ipvs_2022"
    if not (pasta / "IPVS_2022.shp").exists():
        pasta.mkdir(exist_ok=True)
        zipfile.ZipFile(z).extractall(pasta)
    lista = ",".join(f"'{c}'" for c in COD)
    g = gpd.read_file(pasta / "IPVS_2022.shp", where=f"CD_MUN IN ({lista})")
    g["CD_SETOR"] = g["CD_SETOR"].astype(str).str[:15]
    return g.drop_duplicates("CD_SETOR")


# --------------------------------------------------------------------------
# 2010: malha (DataGEO) + base do IPVS 2010 (SEADE) → sobreposição com 2022
# --------------------------------------------------------------------------
def malha_2010() -> gpd.GeoDataFrame:
    feats = []
    for c in COD:   # uma consulta por município (respostas menores e cacheáveis)
        url = (f"{DATAGEO}?service=WFS&version=1.0.0&request=GetFeature&typeName=datageo:IPVS2010"
               f"&outputFormat=application/json&srsName=EPSG:4326&cql_filter=Cod_mun%3D{c}")
        fc = json.loads(fetch(url, timeout=300))
        feats += fc["features"]
    g = gpd.GeoDataFrame.from_features(feats, crs=4326)
    g["Cod_setor"] = g["Cod_setor"].astype(str)
    base = {}
    with open(seade("ipvs2010-base-de-dados", "baseipvs2010.csv"), encoding="latin1") as f:
        for r in csv.DictReader(f, delimiter=";"):
            if r["v1"] in set(COD):
                base[r["v7"]] = r
    g["grupo10"] = [int(num(base[s]["v10"]) or 0) if s in base else 0 for s in g["Cod_setor"]]
    g["resp10"] = [num(base[s]["v17"]) if s in base else None for s in g["Cod_setor"]]
    g["renda_resp10"] = [num(base[s]["v28"]) if s in base else None for s in g["Cod_setor"]]
    log(f"   malha 2010 (DataGEO): {len(g)} setores; com renda do responsável: {int(g['renda_resp10'].notna().sum())}")
    return g


def compatibiliza(g22: gpd.GeoDataFrame, g10: gpd.GeoDataFrame) -> pd.DataFrame:
    """Leva renda do responsável e grupo do IPVS de 2010 para os setores de 2022 por sobreposição de área.

    Peso de cada pedaço = responsáveis de 2010 do setor de origem × fração da área do setor de 2010 que cai no
    setor de 2022 (hipótese de distribuição uniforme dentro do setor de 2010). Só entram setores de 2010 com
    valor publicado; exige que eles cubram ao menos metade da área do setor de 2022.
    """
    a = g22[["CD_SETOR", "geometry"]].to_crs(UTM)
    b = g10[["Cod_setor", "grupo10", "resp10", "renda_resp10", "geometry"]].to_crs(UTM)
    a["geometry"], b["geometry"] = a.geometry.buffer(0), b.geometry.buffer(0)
    a["area22"], b["area10"] = a.geometry.area, b.geometry.area
    inter = gpd.overlay(a, b, how="intersection", keep_geom_type=True)
    inter["ai"] = inter.geometry.area
    inter = inter[inter["ai"] > 1.0]
    inter["peso"] = inter["resp10"].fillna(0) * inter["ai"] / inter["area10"]
    linhas = []
    for s, gr in inter.groupby("CD_SETOR"):
        area22 = gr["area22"].iloc[0]
        r = gr[gr["renda_resp10"].notna() & (gr["peso"] > 0)]
        renda = None
        if len(r) and r["ai"].sum() >= 0.5 * area22:
            renda = float((r["renda_resp10"] * r["peso"]).sum() / r["peso"].sum())
        c = gr[gr["grupo10"] > 0]
        grupo = None
        if len(c) and c["ai"].sum() >= 0.5 * area22:
            pesos = c.assign(w=c["peso"].where(c["peso"] > 0, c["ai"] * 1e-9)).groupby("grupo10")["w"].sum()
            grupo = int(pesos.idxmax())
        linhas.append({"CD_SETOR": s, "renda_resp_media": renda, "ipvs2010_grupo": grupo,
                       "cob2010": float(gr["ai"].sum() / area22)})
    return pd.DataFrame(linhas)


# --------------------------------------------------------------------------
def main():
    log(f"Unidade: {F['id']} — núcleo (≤ {RAIO_NUCLEO_KM} km): {', '.join(NOME.values())}")
    g = malha_2022()
    log(f"   malha 2022 (SEADE/IBGE): {len(g)} setores")

    bas, n_bas = agregado("Agregados_por_setores_basico_BR", ["CD_SIT", "SITUACAO", "NM_DIST", "NM_BAIRRO", "AREA_KM2",
                                                           "v0001", "v0002", "v0005", "v0007"])
    d1, n_d1 = agregado("Agregados_por_setores_caracteristicas_domicilio1_BR", ["V00001"])
    d2, n_d2 = agregado("Agregados_por_setores_caracteristicas_domicilio2_BR", ["V00111", "V00309", "V00310", "V00397", "V00398"])
    cor, n_cor = agregado("Agregados_por_setores_cor_ou_raca_BR", ["V01317", "V01318", "V01319", "V01320", "V01321"])
    alf, n_alf = agregado("Agregados_por_setores_alfabetizacao_BR", ["V00900", "V00901"])

    g10 = malha_2010()
    comp = compatibiliza(g, g10).set_index("CD_SETOR")

    gu = g.to_crs(UTM)
    cent = gu.geometry.representative_point().to_crs(4326)
    area = gu.geometry.area / 1e6
    try:   # simplificação topológica (não abre frestas entre setores vizinhos)
        simp = gpd.GeoSeries(shapely.coverage_simplify(gu.geometry.values, 15.0), crs=UTM, index=gu.index)
    except Exception:
        simp = gu.geometry.simplify(15.0, preserve_topology=True)
    g = g.assign(geometry=simp.to_crs(4326))

    feats = []
    for i, r in g.iterrows():
        s = r["CD_SETOR"]
        b = bas.get(s)
        pop, dom, dpo = v(b, "v0001"), v(b, "v0002"), v(b, "v0007")
        dppo = v(d1.get(s), "V00001")
        x2, xc, xa = d2.get(s), cor.get(s), alf.get(s)
        preta, parda = v(xc, "V01318"), v(xc, "V01320")
        esg_rede = v(x2, "V00309")
        esg_fossa_rede = v(x2, "V00310")
        lixo_a, lixo_b = v(x2, "V00397"), v(x2, "V00398")
        alfa_s, alfa_n = v(xa, "V00900"), v(xa, "V00901")
        gi = r["C_IPVS"]
        gi = int(gi) if gi is not None and not pd.isna(gi) else None
        c = comp.loc[s] if s in comp.index else None
        renda = None if c is None or pd.isna(c["renda_resp_media"]) else round(float(c["renda_resp_media"]), 0)
        g10_ = None if c is None or pd.isna(c["ipvs2010_grupo"]) else int(c["ipvs2010_grupo"])
        sit = (b or {}).get("SITUACAO") or r.get("SITUACAO") or ""
        feats.append({
            "cd_setor": s, "cd_mun": s[:7], "municipio": NOME.get(s[:7], r.get("NM_MUN")),
            "distrito": (b or {}).get("NM_DIST") or r.get("NM_DIST") or None,
            "bairro": ((b or {}).get("NM_BAIRRO") or "").strip() or None,
            "situacao": "urbano" if slug(sit).startswith("urban") else ("rural" if slug(sit).startswith("rural") else None),
            "area_km2": round(float(area.loc[i]), 3),
            "pop_2022": None if pop is None else int(pop),
            "domicilios_2022": None if dom is None else int(dom),
            "domicilios_ocupados_2022": None if dpo is None else int(dpo),
            "moradores_por_domicilio": v(b, "v0005"),
            "pct_pretos_pardos": pct(None if preta is None or parda is None else preta + parda, pop),
            "pct_sem_rede_agua": pct(v(x2, "V00111"), dppo, complemento=True),
            "pct_sem_rede_esgoto": pct(None if esg_rede is None or esg_fossa_rede is None else esg_rede + esg_fossa_rede,
                                       dppo, complemento=True),
            "pct_sem_coleta_lixo": pct(None if lixo_a is None or lixo_b is None else lixo_a + lixo_b, dppo, complemento=True),
            "pct_nao_alfabetizados_15mais": pct(alfa_n, None if alfa_s is None or alfa_n is None else alfa_s + alfa_n),
            "renda_resp_media": renda, "renda_ano": 2010 if renda is not None else None,
            "renda_resp_sm": None if renda is None else round(renda / SM_2010, 2),
            "ipvs_grupo": gi, "ipvs_nome": r["N_IPVS"] if gi is not None else "Não classificado", "ipvs_ano": 2022,
            "ipvs2010_grupo": g10_, "ipvs2010_nome": IPVS2010_NOMES.get(g10_),
            "dist_km": round(dist_km(F["lat"], F["lon"], cent.loc[i].y, cent.loc[i].x), 2),
        })
    props = pd.DataFrame(feats)
    limpo = pd.DataFrame(feats, dtype=object)   # inteiros continuam inteiros; ausente (None) vira null no GeoJSON
    saida = gpd.GeoDataFrame(limpo, geometry=g.geometry.values, crs=4326)
    saida = saida.iloc[props.sort_values(["dist_km", "cd_setor"]).index]
    caminho = OUT / "setores_censitarios.geojson"
    n = write_geojson(caminho, saida, precision=5)
    json.loads(caminho.read_text())   # valida
    mb = caminho.stat().st_size / 1e6
    log(f"\n{caminho} — {n} setores, {mb:.2f} MB")

    register(F, "setores_censitarios", {
        "arquivo": "setores_censitarios.geojson", "n_feicoes": n, "dimensao": "social", "ano": 2022,
        "fonte": "IBGE — Censo Demográfico 2022, Agregados por Setores Censitários e malha de setores; Fundação SEADE — IPVS 2022 "
                 "(shapefile por setor) e base do IPVS 2010; DataGEO/SP — camada datageo:IPVS2010 (malha de setores de 2010)",
        "url": "https://www.ibge.gov.br/estatisticas/sociais/populacao/22827-censo-demografico-2022.html?edicao=41852",
        "descricao": f"Setores censitários de 2022 dos municípios a até {RAIO_NUCLEO_KM} km da unidade ({', '.join(NOME.values())}), "
                     "com população, domicílios, cor ou raça, alfabetização, saneamento, grupo do IPVS e distância à fábrica.",
        "metodo": "Geometria e grupo do IPVS 2022 do shapefile da Fundação SEADE (malha IBGE 2022), simplificada com tolerância de 15 m "
                  "(coverage_simplify, UTM 22S) e 5 casas decimais; atributos de 2022 dos Agregados por Setores do IBGE "
                  f"({n_bas}; {n_d1}; {n_d2}; {n_cor}; {n_alf}) unidos por CD_SETOR. Percentuais: pretos+pardos ÷ total de pessoas; "
                  "sem rede de água = 1 − V00111 ÷ DPPO; sem rede de esgoto = 1 − (V00309 rede geral ou pluvial + V00310 fossa ligada à rede) ÷ DPPO; "
                  "sem coleta de lixo = 1 − (V00397 + V00398) ÷ DPPO; não alfabetizados = V00901 ÷ (V00900 + V00901). "
                  "renda_resp_media = rendimento nominal médio do responsável pelo domicílio do Censo 2010 (variável v28 da base do IPVS 2010/SEADE, "
                  "R$ de 2010), trazido para a malha de 2022 por sobreposição de área com a malha de 2010 (DataGEO): média ponderada pelo "
                  "número de responsáveis de 2010 × fração da área do setor de 2010 contida no setor de 2022; ipvs2010_grupo = grupo de maior peso "
                  "pelo mesmo critério; ambos só quando os setores de 2010 com dado cobrem ≥ 50% da área do setor de 2022. dist_km = distância "
                  "geodésica de um ponto interno do setor à unidade.",
        "limitacoes": "O IBGE ainda não publicou rendimento por setor do Censo 2022: a renda é de 2010 (renda_ano) e não reflete a chegada "
                      "da fábrica nem loteamentos novos — setores urbanizados depois de 2010 herdam a renda do setor rural/periurbano de origem "
                      "ou ficam nulos. As malhas de 2010 e 2022 não coincidem; a sobreposição supõe população uniforme dentro do setor de 2010. "
                      "IPVS 2022 (ipvs_grupo, 1–6) e IPVS 2010 (ipvs2010_grupo, 1–7) têm metodologias diferentes e não formam série. "
                      "Células suprimidas pelo IBGE por sigilo ('X') e percentuais que dependem delas ficam nulos; setores sem população ou "
                      "com poucos domicílios não são classificados no IPVS. Não existe IDH intraurbano (UDH) para estes municípios.",
        "campos": {"renda_resp_media": "R$ de 2010 (Censo 2010)", "renda_resp_sm": "em salários mínimos de 2010 (R$ 510)",
                   "ipvs_grupo": "IPVS 2022: 1 baixíssima … 6 muito alta", "ipvs2010_grupo": "IPVS 2010: 1 baixíssima … 7 alta (rurais)"},
        "script": "pipeline/s09b_setores.py",
    })
    resumo(props)


def faixa_renda(sm):
    if sm is None or pd.isna(sm):
        return "sem dado"
    return "até 1,5 SM" if sm <= 1.5 else "1,5 a 2,5 SM" if sm <= 2.5 else "2,5 a 4 SM" if sm <= 4 else "mais de 4 SM"


def resumo(p: pd.DataFrame):
    p = p.copy()
    p["faixa"] = p["renda_resp_sm"].map(faixa_renda)
    p["pop"] = p["pop_2022"].fillna(0)
    log(f"\nSetores: {len(p)}; população 2022: {int(p['pop'].sum()):,}".replace(",", "."))
    log("Nulos por campo:", {k: int(p[k].isna().sum()) for k in ("pop_2022", "pct_pretos_pardos", "pct_sem_rede_agua",
                                                                  "pct_sem_rede_esgoto", "renda_resp_media", "ipvs_grupo", "ipvs2010_grupo")})
    for raio in (5, 10):
        q = p[p["dist_km"] <= raio]
        log(f"\n— até {raio} km da fábrica: {len(q)} setores, {int(q['pop'].sum()):,} pessoas".replace(",", "."))
        log("  por município:", {m: int(x) for m, x in q.groupby("municipio")["pop"].sum().items()})
        t = q.groupby("ipvs_nome", dropna=False).agg(setores=("cd_setor", "size"), pessoas=("pop", "sum"))
        log("  por grupo do IPVS 2022:")
        for k, r in t.sort_values("pessoas", ascending=False).iterrows():
            log(f"    {str(k):32s} {int(r['setores']):4d} setores {int(r['pessoas']):7d} pessoas")
        t = q.groupby("faixa").agg(setores=("cd_setor", "size"), pessoas=("pop", "sum"))
        log("  por faixa de renda do responsável (Censo 2010, salários mínimos de 2010):")
        for k, r in t.iterrows():
            log(f"    {str(k):32s} {int(r['setores']):4d} setores {int(r['pessoas']):7d} pessoas")
    q = p[(p["dist_km"] <= 15) & (p["ipvs_grupo"] >= 4) & (p["pop"] > 0)].sort_values(["dist_km"])
    log("\nSetores de vulnerabilidade média, alta ou muito alta (IPVS 2022 ≥ 4) a até 15 km, por proximidade:")
    for _, r in q.head(40).iterrows():
        log(f"  {r['cd_setor']} {r['municipio'][:16]:16s} {str(r['bairro'] or r['distrito'])[:22]:22s} {r['situacao']:6s} "
            f"{r['dist_km']:5.1f} km  pop {int(r['pop']):5d}  IPVS {int(r['ipvs_grupo'])} ({r['ipvs_nome'][:11]})  "
            f"renda2010 {'' if pd.isna(r['renda_resp_media']) else int(r['renda_resp_media'])}  pp {r['pct_pretos_pardos']}%  "
            f"s/esg {r['pct_sem_rede_esgoto']}%")


if __name__ == "__main__":
    main()
