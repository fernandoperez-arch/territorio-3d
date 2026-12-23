"""Etapa 2 — camadas vetoriais oficiais recortadas ao entorno da unidade.
Fontes nacionais: IBGE BC250, FUNAI, ICMBio, ANEEL, ANM, ANA (ISH).
Fontes estaduais (SP): DataGEO/SEMIL, CETESB, DAEE. Falhas viram lacunas registradas."""
import json, urllib.parse
import geopandas as gpd, pandas as pd
from shapely.geometry import Point, box
from common import *

f = facility(); out = out_dir(f)
BB = bbox_of(f, max(f["raios_km"]) * 1.08)
BB_AMPLO = bbox_of(f, 110)
pt = Point(f["lon"], f["lat"])
AEQ = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
lacunas = []


def wfs(base, layer, bb=BB, version="2.0.0", extra=""):
    q = {"service": "WFS", "version": version, "request": "GetFeature", "typeNames": layer, "typeName": layer,
         "srsName": "EPSG:4326", "outputFormat": "application/json",
         "bbox": ",".join(f"{v:.5f}" for v in bb) + ",EPSG:4326"}
    url = base + "?" + urllib.parse.urlencode(q) + extra
    fc = fetch_json(url, timeout=240)
    if not fc.get("features"):
        return gpd.GeoDataFrame(geometry=[], crs=4326)
    g = gpd.GeoDataFrame.from_features(fc["features"], crs=4326)
    # alguns servidores devolvem lat/lon invertidos em 2.0.0: confere contra o bbox pedido
    c = g.geometry.iloc[0].representative_point()
    if not (bb[0] - 3 <= c.x <= bb[2] + 3 and bb[1] - 3 <= c.y <= bb[3] + 3):
        from shapely.ops import transform
        g["geometry"] = g.geometry.map(lambda geom: transform(lambda x, y, z=None: (y, x), geom))
    return g


def arcgis(url, bb=BB, where="1=1"):
    feats, off = [], 0
    while True:
        q = {"where": where, "geometry": ",".join(f"{v:.5f}" for v in bb), "geometryType": "esriGeometryEnvelope",
             "inSR": 4326, "outSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
             "f": "geojson", "resultOffset": off, "resultRecordCount": 1000}
        fc = fetch_json(url + "/query?" + urllib.parse.urlencode(q), timeout=240)
        fs = fc.get("features", [])
        feats += fs
        if len(fs) < 1000:
            break
        off += 1000
    if not feats:
        return gpd.GeoDataFrame(geometry=[], crs=4326)
    return gpd.GeoDataFrame.from_features(feats, crs=4326)


def dist(g):
    """distância (km) de cada feição ao centro da unidade, em projeção azimutal equidistante."""
    p = gpd.GeoSeries([pt], crs=4326).to_crs(AEQ).iloc[0]
    return (g.to_crs(AEQ).distance(p) / 1000).round(2)


def salvar(lid, g, meta, keep=None, simplify_m=None, clip=True):
    if g is None or len(g) == 0:
        lacunas.append({"camada": lid, "motivo": "sem feições no recorte", **{k: meta[k] for k in ("fonte", "url") if k in meta}})
        print(f"  [{lid}] vazio"); return None
    g = g[g.geometry.notna() & ~g.geometry.is_empty].copy()
    g["geometry"] = g.geometry.make_valid()
    if clip:
        g = gpd.clip(g, box(*BB))
    if simplify_m:
        g["geometry"] = g.to_crs(AEQ).simplify(simplify_m).to_crs(4326)
    if keep:
        g = g[[c for c in keep if c in g.columns] + ["geometry"]]
    g = g[~g.geometry.is_empty]
    g["dist_km"] = dist(g)
    for c in g.columns:
        if c != "geometry" and g[c].dtype == object:
            g[c] = g[c].map(lambda v: v if isinstance(v, (str, int, float, bool)) or v is None else str(v))
    n = write_geojson(out / f"{lid}.geojson", g.sort_values("dist_km"))
    register(f, lid, {**meta, "n_feicoes": n, "dist_min_km": float(g["dist_km"].min())})
    return g


def tenta(lid, fn, meta, **kw):
    try:
        return salvar(lid, fn(), meta, **kw)
    except Exception as e:  # noqa: BLE001
        lacunas.append({"camada": lid, "motivo": str(e)[:200], "fonte": meta.get("fonte"), "url": meta.get("url")})
        print(f"  [{lid}] FALHOU: {str(e)[:120]}")


IBGE = "https://geoservicos.ibge.gov.br/geoserver/CCAR/ows"
M_IBGE = {"fonte": "IBGE — Base Cartográfica Contínua do Brasil 1:250.000 (BC250), versão 2023",
          "url": "https://www.ibge.gov.br/geociencias/cartas-e-mapas/bases-cartograficas-continuas/15759-brasil.html",
          "escala": "1:250.000", "ano_referencia": 2023, "cobertura": "Brasil",
          "limitacoes": "Escala regional: omite cursos d'água e vias de menor ordem."}
bc = lambda n: (lambda: wfs(IBGE, f"CCAR:BC250_2023_{n}"))
tenta("hidrografia", bc("Trecho_Drenagem_L"), {**M_IBGE, "titulo": "Hidrografia (trechos de drenagem)", "dimensao": "agua"},
      keep=["nome", "regime", "navegabilidade", "tipotrechodrenagem"], simplify_m=20)
tenta("massas_dagua", bc("Massa_Dagua_A"), {**M_IBGE, "titulo": "Massas d'água e reservatórios", "dimensao": "agua"},
      keep=["nome", "tipomassadagua", "regime"], simplify_m=30)
tenta("rodovias", bc("Trecho_Rodoviario_L"), {**M_IBGE, "titulo": "Rodovias", "dimensao": "infraestrutura"},
      keep=["nome", "sigla", "jurisdicao", "administracao", "revestimento", "nrfaixas", "tipopavimentacao"], simplify_m=20)
tenta("ferrovias", bc("Trecho_Ferroviario_L"), {**M_IBGE, "titulo": "Ferrovias", "dimensao": "infraestrutura"},
      keep=["nome", "codtrechoferrov", "bitola", "operacional", "administracao"], simplify_m=20)
tenta("hidrovia", bc("Trecho_Hidroviario_L"), {**M_IBGE, "titulo": "Hidrovia", "dimensao": "infraestrutura"},
      keep=["nome", "regime", "situacaofisica"], simplify_m=20)
tenta("linhas_transmissao", bc("Trecho_Energia_L"), {**M_IBGE, "titulo": "Linhas de transmissão de energia", "dimensao": "infraestrutura"},
      keep=["nome", "tensaoeletrica", "operacional", "numcircuitos"], simplify_m=20)
tenta("dutos", bc("Trecho_Duto_L"), {**M_IBGE, "titulo": "Dutos", "dimensao": "infraestrutura"},
      keep=["nome", "tipotrechoduto", "mattransp", "situacaofisica"], simplify_m=20)
tenta("areas_urbanas", bc("Area_Densamente_Edificada_A"), {**M_IBGE, "titulo": "Áreas densamente edificadas", "dimensao": "social"},
      keep=["nome"], simplify_m=25)


def localidades():
    gs = []
    for n, t in (("Cidade_P", "cidade"), ("Vila_P", "vila"), ("Aglomerado_Rural_P", "aglomerado rural"),
                 ("Aglomerado_Rural_Isolado_P", "aglomerado rural isolado")):
        try:
            g = wfs(IBGE, f"CCAR:BC250_2023_{n}")
            if len(g):
                g["tipo"] = t; gs.append(g)
        except Exception as e:  # noqa: BLE001
            print("   ", n, str(e)[:80])
    return pd.concat(gs, ignore_index=True) if gs else None
tenta("localidades", localidades, {**M_IBGE, "titulo": "Cidades, vilas e aglomerados rurais", "dimensao": "social"}, keep=["nome", "tipo"])


def energia_pts():
    gs = []
    for n, t in (("Subest_Transm_Distrib_Energia_Eletrica_P", "subestação"), ("Termeletrica_P", "termelétrica"),
                 ("Hidreletrica_P", "hidrelétrica"), ("Est_Gerad_Energia_Eletrica_P", "estação geradora")):
        try:
            g = wfs(IBGE, f"CCAR:BC250_2023_{n}")
            if len(g):
                g["tipo"] = t; gs.append(g)
        except Exception as e:  # noqa: BLE001
            print("   ", n, str(e)[:80])
    return pd.concat(gs, ignore_index=True) if gs else None
tenta("energia_ibge", energia_pts, {**M_IBGE, "titulo": "Subestações e estações geradoras", "dimensao": "infraestrutura"},
      keep=["nome", "tipo", "operacional", "potenciaoutorgada", "combustivel"])

# Terras indígenas (FUNAI) — polígonos oficiais; recorte ampliado (110 km)
tenta("terras_indigenas", lambda: wfs("https://geoserver.funai.gov.br/geoserver/Funai/ows", "Funai:tis_poligonais", bb=BB_AMPLO),
      {"titulo": "Terras indígenas", "dimensao": "social", "fonte": "FUNAI — Terras Indígenas (polígonos)", "cobertura": "Brasil",
       "url": "https://www.gov.br/funai/pt-br/atuacao/terras-indigenas/geoprocessamento-e-mapas",
       "limitacoes": "Recorte ampliado a 110 km. Não são exibidas aldeias nem localizações mais precisas que as publicadas oficialmente."},
      keep=["terrai_nom", "etnia_nome", "municipio_", "uf_sigla", "superficie", "fase_ti", "modalidade"], clip=False, simplify_m=20)

# Unidades de conservação
tenta("ucs_federais", lambda: wfs("https://geoservicos.inde.gov.br/geoserver/ICMBio/ows", "ICMBio:limiteucsfederais_a", bb=BB_AMPLO),
      {"titulo": "Unidades de conservação federais", "dimensao": "biodiversidade", "fonte": "ICMBio — Limites das UCs federais", "cobertura": "Brasil",
       "url": "https://www.gov.br/icmbio/pt-br/assuntos/dados_geoespaciais"}, clip=False, simplify_m=30)
DG = "https://datageo.ambiente.sp.gov.br/geoserver/datageo/ows"
M_DG = {"url": "https://datageo.ambiente.sp.gov.br", "cobertura": "Estado de São Paulo"}


def ucs_sp():
    gs = []
    for n, t in (("Areas_Protegidas_PI_DG_UCs_Protecao_Integral", "Proteção integral"), ("Areas_Protegidas_US_DG_UCs_Uso_Sustentavel", "Uso sustentável")):
        g = wfs(DG, f"datageo:{n}", bb=BB_AMPLO)
        if len(g):
            g["grupo"] = t; gs.append(g)
    return pd.concat(gs, ignore_index=True) if gs else None
tenta("ucs_estaduais", ucs_sp, {**M_DG, "titulo": "Unidades de conservação estaduais (SP)", "dimensao": "biodiversidade",
      "fonte": "Fundação Florestal / SEMIL-SP — SIAP, via DataGEO"}, clip=False, simplify_m=30)

# Recursos hídricos — gestão (SP)
tenta("ugrhi", lambda: wfs(DG, "datageo:LimiteUgrhiDAEE", bb=BB_AMPLO),
      {**M_DG, "titulo": "Unidades de Gerenciamento de Recursos Hídricos (UGRHI)", "dimensao": "agua", "fonte": "DAEE/SP Águas — Limite de UGRHI 1:50.000, via DataGEO", "escala": "1:50.000"},
      clip=False, simplify_m=60)
tenta("balanco_hidrico", lambda: wfs(DG, "datageo:VWM_BALANCO_Q95_SUBUGRHI_CRHI_2024_POL", bb=BB_AMPLO),
      {**M_DG, "titulo": "Balanço vazão outorgada × disponibilidade (Q95) por sub-UGRHI, 2024", "dimensao": "agua", "ano_referencia": 2024,
       "fonte": "CRHi/SEMIL-SP — Relatório de Situação dos Recursos Hídricos, via DataGEO",
       "metodo": "Razão entre a vazão outorgada e a vazão Q95% por sub-UGRHI.",
       "limitacoes": "Considera apenas usos outorgados; não mede vazão efetivamente captada."}, clip=False, simplify_m=60)
tenta("areas_contaminadas", lambda: wfs(DG, "datageo:VWM_OUTRGA_RAIO_500_FILTRO_SEM_POSTOS_GEODADOS_CETESB_POL"),
      {**M_DG, "titulo": "Áreas contaminadas e reabilitadas (CETESB)", "dimensao": "conformidade",
       "fonte": "CETESB — Cadastro de Áreas Contaminadas e Reabilitadas, via DataGEO (camada 'Outorga – raio de 500 m')",
       "limitacoes": "A camada original é um raio de 500 m de restrição a outorgas em torno de cada área contaminada; o ponto exibido é o centro."}, clip=False)
tenta("aquiferos", lambda: wfs(DG, "datageo:UnidadesAquiferas"), {**M_DG, "titulo": "Unidades aquíferas", "dimensao": "agua", "fonte": "DAEE/IG/IPT/CPRM — Mapa de Águas Subterrâneas do Estado de SP, via DataGEO", "escala": "1:1.000.000"}, simplify_m=80)
tenta("estacoes_ar", lambda: pd.concat([wfs(DG, "datageo:VWM_ESTACAO_ATIVA_REDEAUTOMATICA_QUALAR_PTO", bb=BB_AMPLO), wfs(DG, "datageo:VWM_ESTACAO_ATIVA_REDEMANUAL_QUALAR_PTO", bb=BB_AMPLO)], ignore_index=True),
      {**M_DG, "titulo": "Estações de monitoramento da qualidade do ar (QUALAR)", "dimensao": "ar", "fonte": "CETESB — QUALAR, via DataGEO"}, clip=False)
tenta("aterros", lambda: wfs(DG, "datageo:VWM_IQR_CETESB_2025_POL", bb=BB),
      {**M_DG, "titulo": "Índice de Qualidade de Aterro de Resíduos (IQR) 2025", "dimensao": "conformidade", "ano_referencia": 2025, "fonte": "CETESB — Inventário Estadual de Resíduos Sólidos Urbanos, via DataGEO"}, simplify_m=40)

# Séries anuais (SP): qualidade da água (IQA), focos de queimada e emergências químicas
def serie(prefixo, anos, sufixo="_PTO"):
    gs = []
    for a in anos:
        try:
            g = wfs(DG, f"datageo:{prefixo}{a}{sufixo}")
            if len(g):
                g["ano"] = a; gs.append(g)
        except Exception as e:  # noqa: BLE001
            print("   ", prefixo, a, str(e)[:70])
    return pd.concat(gs, ignore_index=True) if gs else None
tenta("iqa", lambda: serie("VWM_IQA_CETESB_", range(2014, 2026)),
      {**M_DG, "titulo": "Índice de Qualidade das Águas (IQA), 2014–2025", "dimensao": "agua", "fonte": "CETESB — Rede de monitoramento de águas interiores, via DataGEO",
       "metodo": "IQA médio anual por ponto de amostragem."})
tenta("focos_queimadas", lambda: serie("VWM_FOCOS_QUEIMADAS_INPE_AQUA_M_T_", range(2015, 2027)),
      {**M_DG, "titulo": "Focos de queimada, satélite de referência AQUA (tarde), 2015–2026", "dimensao": "clima",
       "fonte": "INPE — Programa Queimadas (sensor MODIS/NASA, satélite AQUA_M-T), via DataGEO", "url": "https://terrabrasilis.dpi.inpe.br/queimadas",
       "limitacoes": "Foco ≠ área queimada; resolução nominal de 1 km. 2026 é parcial."})
tenta("emergencias_quimicas", lambda: serie("VWM_ACIDENTES_AMBIENTAIS_CETESB_", range(2014, 2027)),
      {**M_DG, "titulo": "Emergências químicas atendidas pela CETESB, 2014–2026", "dimensao": "conformidade", "fonte": "CETESB — SIEQ, via DataGEO"})

# ANEEL — usinas (SIGEL)
def aneel():
    base = "https://sigel.aneel.gov.br/arcgis/rest/services/PORTAL/WFS/MapServer"
    svc = fetch_json(base + "?f=json")
    alvo = {"Usina Termelétrica": "UTE", "Central Geradora Solar Fotovoltaica": "UFV", "Pequena Central Hidrelétrica": "PCH",
            "Usina Hidrelétrica": "UHE", "Central Geradora Hidrelétrica": "CGH", "Central Geradora Eólica": "EOL"}
    gs = []
    for l in svc["layers"]:
        if l["name"] in alvo:
            g = arcgis(f"{base}/{l['id']}")
            if len(g):
                g["tipo"] = alvo[l["name"]]; gs.append(g)
    return pd.concat(gs, ignore_index=True) if gs else None
tenta("usinas_aneel", aneel, {"titulo": "Usinas de geração de energia (ANEEL)", "dimensao": "economico", "fonte": "ANEEL — SIGEL/SIGA", "cobertura": "Brasil",
      "url": "https://sigel.aneel.gov.br", "limitacoes": "Termelétricas a biomassa localizam as usinas sucroenergéticas e de celulose com cogeração."})

# ANM — processos minerários (SIGMINE)
tenta("mineracao_anm", lambda: arcgis("https://geo.anm.gov.br/arcgis/rest/services/SIGMINE/dados_anm/MapServer/0"),
      {"titulo": "Processos minerários (ANM)", "dimensao": "economico", "fonte": "ANM — SIGMINE", "cobertura": "Brasil", "url": "https://geo.anm.gov.br",
       "limitacoes": "Processo minerário não equivale a lavra em operação; ver campo FASE."},
      keep=["PROCESSO", "FASE", "NOME", "SUBS", "USO", "AREA_HA", "ANO", "ULT_EVENTO"], simplify_m=25)

# ANA — Índice de Segurança Hídrica (arquivo local do pesquisador)
def ish():
    p = f"{EXT}/[REDWOOD] Estratégia & Impacto/02. [PRODUTOS]/Dupla Materialidade Climática/ISH_ANA/ISH_Brasil.shp"
    return gpd.read_file(p, bbox=BB).to_crs(4326)
tenta("ish_ana", ish, {"titulo": "Índice de Segurança Hídrica (ISH) por ottobacia", "dimensao": "agua", "fonte": "ANA — Plano Nacional de Segurança Hídrica (PNSH), ISH 2017 e 2035",
      "cobertura": "Brasil", "url": "https://pnsh.ana.gov.br", "limitacoes": "Índice composto nacional; cenário 2035 é projeção do PNSH."}, simplify_m=40)

(out / "lacunas_camadas.json").write_text(json.dumps(lacunas, ensure_ascii=False, indent=1))
print("LACUNAS:", len(lacunas)); [print("  -", l["camada"], "|", l["motivo"][:100]) for l in lacunas]
