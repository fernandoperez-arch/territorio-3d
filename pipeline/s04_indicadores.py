"""s04 — Indicadores municipais em série histórica (o "filme" do diagnóstico de AIC).

Gera public/data/<unidade>/indicadores.json com séries municipais em formato
longo para todos os municípios listados em municipios.json (saída do s01).
Nenhum código de município é fixo: a lista vem do JSON da unidade.

Fontes, na ordem de prioridade:
  1. arquivos locais do pesquisador (MapBiomas Col. 11, AdaptaBrasil, HidroWeb,
     SNIS, ISH/ANA, derivados MapBiomas de risco climático, microdados DATASUS);
  2. API SIDRA/IBGE (censos, estimativas, PIB, CEMPRE, PAM, PEVS, PPM).

Regras: nada é inventado — o que falha ou não existe vai para `lacunas`;
microdados de saúde só saem como contagens agregadas município/ano.

Uso (a partir de pipeline/):  python3 s04_indicadores.py [id_da_unidade]
Os caminhos das fontes locais podem ser trocados pela variável TESG_DADOS_EXT.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import time
import traceback
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from common import CACHE, HOJE, facility, fetch_json, out_dir, register

csv.field_size_limit(10 ** 9)

# --------------------------------------------------------------------------
# Configuração
# --------------------------------------------------------------------------
PASTA_A = EXT / "[REDWOOD] Estratégia & Impacto/02. [PRODUTOS]/Dupla Materialidade Climática/Dados Secundários"
PASTA_B = EXT / "[2026] DOUTORADO/01. DADOS SECUNDÁRIOS/04. CLIMA"
ZIP_SAUDE = EXT / "[2026] DOUTORADO/01. DADOS SECUNDÁRIOS/02. SAÚDE/microdados_saude_brasil_2020_2026.zip"

MB_XLSX = PASTA_A / "MapaBiomas/MAPBIOMAS_BRAZIL-COL.11-BIOME_STATE_MUNICIPALITY.xlsx"
MB_LEGENDA = PASTA_A / "MapaBiomas/legend_code_mapbiomas_brazil_collection_11.csv"
MB_IRRIG = PASTA_A / "MapaBiomas/MAPBIOMAS-BRAZIL-IRRIGATION-SYSTEMS-MUNICIPALITY-COLLECTION_11.xlsx"
ADAPTA = PASTA_A / "Adapta Clima/AdaptaBrasil-versao-01-2025"
HIDROWEB = PASTA_A / "Hidroweb"
SNIS = PASTA_A / "Desagregado-20260806155236.csv"
ANA_ISH = PASTA_A / "ANA"
MB_RISCO = PASTA_B / "mapbiomas_risco_climatico_inundacao/mapbiomas_risco_climatico_completo_municipios_1985_2025.csv"
MB_CHUVA = PASTA_B / "mapbiomas_atmosfera_chuva_persistente/mapbiomas_chuva_persistente_anual_municipios_1985_2024.csv"
MB_ISH = PASTA_B / "mapbiomas_seguranca_hidrica_ISH/mapbiomas_indice_seguranca_hidrica_ISH_municipios.csv"
MB_10M = PASTA_B / "mapbiomas_lulc_10m_colecao4/mapbiomas_10m_collection4_municipios_2017_2025.csv"

F = facility()
OUT = out_dir(F)
MUN = json.loads((OUT / "municipios.json").read_text())
CODES = [str(m["codigo_ibge"]) for m in MUN]
SET7 = set(CODES)
SET6 = {c[:6] for c in CODES}
DE6 = {c[:6]: c for c in CODES}
NOME = {str(m["codigo_ibge"]): m["nome"] for m in MUN}
AREA_KM2 = {str(m["codigo_ibge"]): m.get("area_km2") for m in MUN}
SEDE = str(F.get("codigo_ibge", CODES[0]))
# municípios de foco do resumo: os que contêm/tangenciam a unidade (menor raio)
RAIO_MIN = min(m.get("menor_raio_km", 9e9) for m in MUN)
FOCO = [str(m["codigo_ibge"]) for m in MUN if m.get("menor_raio_km") == RAIO_MIN] or [SEDE]
CHAVE_MUN = hashlib.sha1(",".join(sorted(CODES)).encode()).hexdigest()[:10]

INDICADORES: list[dict] = []
LACUNAS: list[dict] = []
IDS: set[str] = set()


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def log(*a):
    print(*a, flush=True)


def lacuna(item: str, motivo: str, como_obter: str, tipo: str = "lacuna"):
    LACUNAS.append({"item": item, "motivo": motivo, "como_obter": como_obter, "tipo": tipo})
    log(f"  ! {tipo}: {item} — {motivo[:110]}")


def num(v):
    """Converte texto numérico (pt-BR ou en) em float; None se vazio/inválido."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else float(v)
    s = str(v).strip().replace("\x00", "")
    if not s or s in ("-", "...", "..", "X", "nan", "None"):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def num_br(v):
    """Número em formato brasileiro estrito: ponto é sempre milhar, vírgula é decimal ('65.696' = 65696)."""
    if v is None:
        return None
    s = str(v).strip().replace("\x00", "")
    if not s or not re.fullmatch(r"-?[\d.]+(,\d+)?", s):
        return None
    return float(s.replace(".", "").replace(",", "."))


def arred(v, nd: int | None = None):
    if v is None:
        return None
    v = float(v)
    if math.isnan(v) or math.isinf(v):
        return None
    if nd is None:
        a = abs(v)
        nd = 0 if a >= 10000 else 1 if a >= 100 else 2 if a >= 1 else 4
    v = round(v, nd)
    return int(v) if v == int(v) else v


def serie(d: dict, nd: int | None = None) -> list:
    """{ano: valor} -> [[ano, valor], ...] ordenado, sem nulos."""
    out = []
    for a in sorted(d):
        v = arred(d[a], nd)
        if v is not None:
            out.append([int(a), v])
    return out


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def ind(id: str, nome: str, vec: str, dimensao: str, unidade: str, fonte: str, url: str,
        tabela: str | None, metodo: str, limitacoes: str, series: dict, *,
        resolucao: str = "municipal", arquivo: Path | str | None = None,
        cenarios: dict | None = None, nd: int | None = None, **extra) -> bool:
    """Registra um indicador. `series` = {chave: {ano: valor}}."""
    s = {str(k): serie(v, nd) for k, v in series.items()}
    s = {k: v for k, v in s.items() if v}
    cen = {str(k): {c: arred(x, nd) for c, x in v.items() if x is not None}
           for k, v in (cenarios or {}).items()}
    cen = {k: v for k, v in cen.items() if v}
    if not s and not cen:
        return False
    assert id not in IDS, f"id duplicado: {id}"
    IDS.add(id)
    INDICADORES.append({
        "id": id, "nome": nome, "vec": vec, "dimensao": dimensao, "unidade": unidade,
        "fonte": fonte, "url": url, "tabela": tabela, "metodo": metodo,
        "limitacoes": limitacoes, "resolucao": resolucao,
        "arquivo_origem": str(arquivo) if arquivo else None,
        "series": s, "cenarios": cen, **extra,
    })
    return True


def cache_local(nome: str, fontes: list[Path], fn):
    """Cache em disco (JSON) para extrações pesadas de arquivos locais.

    A chave inclui a lista de municípios e tamanho/mtime das fontes, de modo que
    trocar a unidade ou atualizar o arquivo de origem invalida o cache.
    """
    CACHE.mkdir(parents=True, exist_ok=True)
    assin = CHAVE_MUN + "|" + "|".join(
        f"{p.name}:{p.stat().st_size}:{int(p.stat().st_mtime)}" for p in fontes if p.exists())
    p = CACHE / f"s04_{nome}_{hashlib.sha1(assin.encode()).hexdigest()[:12]}.json"
    if p.exists():
        return json.loads(p.read_text())
    t = time.time()
    r = fn()
    p.write_text(json.dumps(r, ensure_ascii=False))
    log(f"  (extraído em {time.time() - t:.0f}s; cache: {p.name})")
    return r


def etapa(nome: str, fn, como_obter: str = "Verificar o arquivo/serviço de origem e rodar novamente."):
    log(f"\n== {nome}")
    n0 = len(INDICADORES)
    try:
        fn()
    except FileNotFoundError as e:
        lacuna(nome, f"arquivo de origem não encontrado: {e}", como_obter)
    except Exception as e:  # uma etapa nunca derruba as demais
        traceback.print_exc()
        lacuna(nome, f"falha na etapa: {type(e).__name__}: {str(e)[:200]}", como_obter)
    log(f"   -> {len(INDICADORES) - n0} indicadores")


def get(id: str) -> dict | None:
    return next((i for i in INDICADORES if i["id"] == id), None)


def val(id: str, chave: str, ano: int):
    i = get(id)
    if not i:
        return None
    return dict(map(tuple, i["series"].get(str(chave), []))).get(ano)


# --------------------------------------------------------------------------
# 1. MapBiomas Coleção 11 — cobertura e uso da terra (estatística oficial)
# --------------------------------------------------------------------------
MB_URL = "https://brasil.mapbiomas.org/estatisticas/"
MB_FONTE = "MapBiomas — Coleção 11 de Cobertura e Uso da Terra do Brasil (1985–2025), estatísticas por município"
# classes da legenda (Col. 11) que compõem cada macroclasse
NATIVA = [3, 4, 5, 6, 49, 11, 12, 32, 50, 7, 77, 84]
MACRO = {
    "vegetacao_nativa": ("Vegetação nativa (floresta + savana + campo + áreas úmidas naturais)", NATIVA, "biodiversidade", "#1f8d49"),
    "silvicultura": ("Silvicultura (floresta plantada)", [9], "uso_do_solo", "#7a5900"),
    "cana": ("Cana-de-açúcar", [20], "uso_do_solo", "#db7093"),
    "pastagem": ("Pastagem", [15], "uso_do_solo", "#edde8e"),
    "outras_lavouras": ("Outras lavouras (temporárias e perenes, exceto cana)", [39, 40, 62, 41, 46, 47, 35, 48], "uso_do_solo", "#f54ca9"),
    "mosaico_usos": ("Mosaico de usos (agropecuária não discriminada)", [21], "uso_do_solo", "#ffefc3"),
    "area_urbanizada": ("Área urbanizada", [24], "uso_do_solo", "#d4271e"),
    "mineracao": ("Mineração", [30], "uso_do_solo", "#9c0027"),
    "agua": ("Água (rio, lago, reservatório e aquicultura)", [33, 31], "agua_superficial", "#2532e4"),
}


def _extrai_mapbiomas() -> dict:
    import openpyxl
    wb = openpyxl.load_workbook(MB_XLSX, read_only=True)
    ws = next(w for w in wb.worksheets if w.title.upper().startswith("COVERAGE"))
    it = ws.iter_rows(values_only=True)
    cab = [str(c) if c is not None else "" for c in next(it)]
    ig, ic = cab.index("geocode"), cab.index("class")
    cols = [(i, int(c[1:])) for i, c in enumerate(cab) if re.fullmatch(r"y\d{4}", c)]
    dados: dict = {}
    for row in it:
        g = str(row[ig]).strip() if row[ig] is not None else ""
        if g not in SET7:
            continue
        d = dados.setdefault(g, {}).setdefault(str(int(row[ic])), {})
        for i, a in cols:  # soma entre biomas (município em mais de um bioma tem mais de uma linha)
            v = num(row[i])
            if v:
                d[str(a)] = d.get(str(a), 0.0) + v
    return {"anos": [a for _, a in cols], "dados": dados, "aba": ws.title}


def mapbiomas_cobertura():
    leg = {}
    with open(MB_LEGENDA, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            leg[int(r["class_id"])] = (r["class_name_pt_br"], r["hex_code"])
    mb = cache_local("mapbiomas_col11", [MB_XLSX], _extrai_mapbiomas)
    anos, dados = mb["anos"], mb["dados"]
    faltam = [NOME[c] for c in CODES if c not in dados]
    if faltam:
        lacuna("MapBiomas Col. 11 — municípios sem linha na planilha", ", ".join(faltam),
               "Conferir o geocódigo na aba COVERAGE da planilha oficial.")

    def area(c, classes, a):
        return sum(dados.get(c, {}).get(str(k), {}).get(str(a), 0.0) for k in classes)

    total = {c: {a: sum(v.get(str(a), 0.0) for v in dados.get(c, {}).values()) for a in anos} for c in dados}
    lim = ("Classificação automática de imagens Landsat (30 m); áreas pequenas e transições recentes "
           "(p.ex. silvicultura jovem × pastagem/cana) têm maior erro, e os últimos anos da série são revistos a cada coleção.")
    for k, (nome, classes, vec, cor) in MACRO.items():
        comp = " + ".join(f"{leg.get(x, (str(x),))[0]} ({x})" for x in classes)
        ha = {c: {a: area(c, classes, a) for a in anos} for c in dados}
        ind(f"mb_{k}_ha", f"{nome} — área", vec, "ambiental", "ha", MB_FONTE, MB_URL,
            f"MapBiomas Col. 11, aba {mb['aba']}",
            f"Soma da área anual das classes {comp} nas linhas do município (todos os biomas).", lim, ha,
            arquivo=MB_XLSX, nd=1, classes_mapbiomas=classes, cor=cor, grupo="macroclasse")
        pct = {c: {a: 100 * ha[c][a] / total[c][a] for a in anos if total[c][a]} for c in dados}
        ind(f"mb_{k}_pct", f"{nome} — % do município", vec, "ambiental", "% da área do município", MB_FONTE, MB_URL,
            f"MapBiomas Col. 11, aba {mb['aba']}",
            f"Área das classes {comp} dividida pela área total mapeada do município no mesmo ano.", lim, pct,
            arquivo=MB_XLSX, nd=2, classes_mapbiomas=classes, cor=cor, grupo="macroclasse")
    # classes detalhadas: as 12 de maior área no conjunto dos municípios que ainda não são macroclasse de classe única
    unicas = {v[1][0] for v in MACRO.values() if len(v[1]) == 1}
    pico = Counter()
    for c in dados:
        for k, v in dados[c].items():
            if int(k) not in unicas:
                pico[int(k)] += max(v.values() or [0])
    for k, _ in pico.most_common(12):
        nome, cor = leg.get(k, (f"Classe {k}", None))
        vec = "biodiversidade" if k in NATIVA else "agua_superficial" if k in (33, 31) else "uso_do_solo"
        ind(f"mb_classe_{k:02d}_ha", f"{nome} (classe {k}) — área", vec, "ambiental", "ha", MB_FONTE, MB_URL,
            f"MapBiomas Col. 11, aba {mb['aba']}", f"Área anual da classe {k} ({nome}) no município.", lim,
            {c: {a: area(c, [k], a) for a in anos} for c in dados},
            arquivo=MB_XLSX, nd=1, classes_mapbiomas=[k], cor=cor, grupo="classe_detalhada")
    fora = [f"{leg.get(k, (k,))[0]} ({k})" for k, _ in pico.most_common()[12:] if pico[k] > 0]
    if fora:
        lacuna("MapBiomas Col. 11 — classes detalhadas de menor área não exportadas",
               "Para manter o arquivo pequeno ficaram só as 12 classes de maior área + macroclasses; omitidas: " + ", ".join(fora),
               "Aumentar o limite em mapbiomas_cobertura() (most_common) e rodar de novo.")


def mapbiomas_irrigacao():
    import openpyxl

    def extrai():
        wb = openpyxl.load_workbook(MB_IRRIG, read_only=True)
        ws = wb["IRRIGATION_SYSTEMS"]
        it = ws.iter_rows(values_only=True)
        cab = [str(c) for c in next(it)]
        ig, ik = cab.index("MUNICIPALITY_GEOCODE"), cab.index("IRRIGATION_CLASS_NAME")
        cols = [(i, c[1:]) for i, c in enumerate(cab) if re.fullmatch(r"y\d{4}", c)]
        d: dict = {}
        for row in it:
            g = str(row[ig]).strip()
            if g not in SET7:
                continue
            for chave in ("total", str(row[ik])):
                x = d.setdefault(chave, {}).setdefault(g, {})
                for i, a in cols:
                    x[a] = x.get(a, 0.0) + (num(row[i]) or 0.0)
        return {"anos": [a for _, a in cols], "dados": d}

    r = cache_local("mapbiomas_irrigacao", [MB_IRRIG], extrai)
    tot = r["dados"].get("total", {})
    # município ausente da planilha = nenhum sistema mapeado em toda a série -> zero explícito
    s = {c: {int(a): tot.get(c, {}).get(a, 0.0) for a in r["anos"]} for c in CODES}
    ind("mb_irrigacao_total_ha", "Área com sistemas de irrigação mapeados (pivô central e outros)", "agua_superficial",
        "ambiental", "ha", "MapBiomas — Coleção 11, Sistemas de Irrigação por município", MB_URL,
        "MapBiomas Col. 11, aba IRRIGATION_SYSTEMS",
        "Soma da área de todas as classes de irrigação e culturas do município; municípios ausentes da planilha recebem zero.",
        "Mapeia sobretudo pivô central e arroz inundado; irrigação por aspersão/gotejamento e fertirrigação de cana com vinhaça não são detectadas.",
        s, arquivo=MB_IRRIG, nd=1,
        classes_irrigacao=sorted(k for k in r["dados"] if k != "total"))


# --------------------------------------------------------------------------
# 2. Derivados MapBiomas (clima) preparados pelo pesquisador — Pasta B
# --------------------------------------------------------------------------
def _csv_mun(path: Path, col="codigo_ibge") -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if r[col] in SET7]


def mapbiomas_clima():
    rows = cache_local("mb_risco", [MB_RISCO], lambda: _csv_mun(MB_RISCO))
    fonte = "MapBiomas — Risco Climático em Áreas Urbanas, Coleção 1 (1985–2025)"
    url = "https://brasil.mapbiomas.org/"
    lim = "Considera apenas a mancha urbanizada; a suscetibilidade vem de modelo de terreno, não de registro de eventos."
    campos = [
        ("inundacao_total_ha", "mbr_inundacao_total_ha", "Área urbanizada em risco de inundação (médio + alto + muito alto)", "ha"),
        ("inundacao_muito_alto_ha", "mbr_inundacao_muito_alto_ha", "Área urbanizada em risco muito alto de inundação", "ha"),
        ("deslizamento_total_ha", "mbr_deslizamento_total_ha", "Área urbanizada em risco de deslizamento (médio + alto + muito alto)", "ha"),
        ("area_urbanizada_total_ha", "mbr_area_urbanizada_ha", "Área urbanizada total (base do módulo de risco climático)", "ha"),
        ("vegetacao_intraurbana_ha", "mbr_vegetacao_intraurbana_ha", "Vegetação intraurbana", "ha"),
    ]
    for col, id_, nome, un in campos:
        s = defaultdict(dict)
        for r in rows:
            s[r["codigo_ibge"]][int(r["ano"])] = num(r[col])
        ind(id_, nome, "clima" if "urbanizada" not in col and "vegetacao" not in col else "uso_do_solo", "clima", un,
            fonte, url, "CSV municipal consolidado pelo pesquisador a partir da plataforma MapBiomas",
            f"Leitura direta da coluna {col} do CSV municipal (1985–2025).", lim, s, arquivo=MB_RISCO, nd=2)
    s = defaultdict(dict)
    for r in rows:
        u, i = num(r["area_urbanizada_total_ha"]), num(r["inundacao_total_ha"])
        if u:
            s[r["codigo_ibge"]][int(r["ano"])] = 100 * (i or 0) / u
    ind("mbr_inundacao_pct_urbano", "Parcela da área urbanizada em risco de inundação", "clima", "clima",
        "% da área urbanizada", fonte, url, "CSV municipal consolidado pelo pesquisador",
        "inundacao_total_ha ÷ area_urbanizada_total_ha × 100, por ano.", lim, s, arquivo=MB_RISCO, nd=2)

    rows = cache_local("mb_chuva", [MB_CHUVA], lambda: _csv_mun(MB_CHUVA))
    s = defaultdict(dict)
    for r in rows:
        s[r["codigo_ibge"]][int(r["ano"])] = num(r["dias_chuva_persistente"])
    ind("mb_chuva_persistente_dias", "Dias de chuva persistente por ano", "clima", "clima", "dias/ano",
        "MapBiomas — Atmosfera, Chuva Persistente anual, Coleção 1 (1985–2024)", url,
        "asset mapbiomas_brazil_collection1_persistent_rain_annual_v2 (estatística zonal do pesquisador)",
        "Média municipal dos pixels do raster anual de dias de chuva persistente.",
        "Raster de ~0,1° (≈11 km): municípios pequenos são representados por 1 a 3 pixels; serve como sinal regional, não local.",
        s, arquivo=MB_CHUVA, nd=1)

    rows = cache_local("mb_ish", [MB_ISH], lambda: _csv_mun(MB_ISH))
    s = {r["codigo_ibge"]: {2017: num(r["ish_medio_ponderado"])} for r in rows}
    ind("mb_ish_medio", "Índice de Segurança Hídrica (ISH) — média municipal (1 mínimo … 5 máximo)", "agua_superficial",
        "clima", "classe média (1–5)", "ANA/MapBiomas — Índice de Segurança Hídrica (water_security_index_v1)", url,
        "asset mapbiomas_brazil_collection1_water_security_index_v1 (estatística zonal do pesquisador)",
        "Média ponderada das classes do raster de 1 km dentro do município; ano atribuído = 2017, cenário-base do ISH do PNSH/ANA.",
        "O CSV não traz ano de referência (2017 é o ano-base do ISH/PNSH, assumido); é uma fotografia, sem série.",
        s, arquivo=MB_ISH, nd=2,
        classe_predominante={r["codigo_ibge"]: r["ish_classe_predominante"] for r in rows},
        pct_por_classe={r["codigo_ibge"]: {k[4:]: num(r[k]) for k in r if k.startswith("pct_")} for r in rows})

    lacuna("MapBiomas 10 m (Coleção 4) por município — NÃO utilizado",
           "O CSV mapbiomas_10m_collection4_municipios_2017_2025.csv foi calculado sobre raster reamostrado a ~2,8 km "
           "(poucas dezenas de pixels por município) e não serve como estatística municipal.",
           "Refazer a estatística zonal no Google Earth Engine sobre o asset original de 10 m, ou usar a Coleção 11 (30 m), já incluída.")


# --------------------------------------------------------------------------
# 3. AdaptaBrasil MCTI — índices municipais de risco climático
# --------------------------------------------------------------------------
AB_SETORES = {
    "biodiversidade": ("Biodiversidade", "biodiversidade"),
    "desastres_geo-hidrologicos": ("Desastres geo-hidrológicos", "clima"),
    "infraestrutura_ferroviaria": ("Infraestrutura ferroviária", "malha_viaria"),
    "infraestrutura_portuaria": ("Infraestrutura portuária", "malha_viaria"),
    "infraestrutura_rodoviaria": ("Infraestrutura rodoviária", "malha_viaria"),
    "saude": ("Saúde", "saude"),
    "seguranca_alimentar": ("Segurança alimentar", "comunidades"),
    "seguranca_energetica": ("Segurança energética", "servicos_publicos"),
    "seguranca_hidrica": ("Recursos hídricos / segurança hídrica", "agua_superficial"),
}
AB_CEN = {"otim": "otimista", "pess": "pessimista", "swl1": "swl1", "swl2": "swl2"}
AB_ACENTOS = {
    "ameaca": "ameaça", "climatica": "climática", "climatico": "climático", "exposicao": "exposição",
    "indice": "índice", "hidrico": "hídrico", "hidrica": "hídrica", "populacao": "população", "saude": "saúde",
    "seguranca": "segurança", "inundacoes": "inundações", "energetica": "energética", "agua": "água",
    "dagua": "d'água", "precipitacao": "precipitação", "producao": "produção", "gestao": "gestão",
    "ocupacao": "ocupação", "habitacao": "habitação", "economica": "econômica", "basico": "básico",
    "areas": "áreas", "area": "área", "mineracao": "mineração", "conservacao": "conservação",
    "agrotoxico": "agrotóxico", "resiliencia": "resiliência", "orientacao": "orientação", "tecnica": "técnica",
    "malaria": "malária", "incidencia": "incidência", "epidemiologico": "epidemiológico", "termica": "térmica",
    "maxima": "máxima", "minima": "mínima", "irrigacao": "irrigação", "agropecuaria": "agropecuária",
    "agropecuarias": "agropecuárias", "agropecuario": "agropecuário", "fundiaria": "fundiária",
    "biofisicos": "biofísicos", "distancia": "distância", "armazens": "armazéns", "familia": "família",
    "maes": "mães", "inseguranca": "insegurança", "aquisicao": "aquisição", "hidreletricas": "hidrelétricas",
    "rodoviaria": "rodoviária", "vegetacao": "vegetação", "formacao": "formação", "interrupcao": "interrupção",
    "geracao": "geração", "eolica": "eólica", "diversificacao": "diversificação", "industrias": "indústrias",
    "eletrico": "elétrico", "socioeconomica": "socioeconômica", "ineficiencia": "ineficiência",
    "balanco": "balanço", "usuarios": "usuários", "comites": "comitês", "nivel": "nível", "atuacao": "atuação",
    "salarios": "salários", "residuos": "resíduos", "instituicoes": "instituições", "governanca": "governança",
    "domicilios": "domicílios", "atencao": "atenção", "basica": "básica", "diagnostico": "diagnóstico",
    "pratica": "prática", "agricola": "agrícola", "sensibilidade": "sensibilidade", "avaliacao": "avaliação",
    "educacao": "educação", "informacao": "informação", "situacao": "situação", "renda": "renda",
    "media": "média", "medio": "médio", "rodovias": "rodovias", "urbanizacao": "urbanização",
    "municipio": "município", "tecnologico": "tecnológico", "acoes": "ações", "prevencao": "prevenção",
    "politicas": "políticas", "publicas": "públicas", "publica": "pública", "servicos": "serviços",
    "relacao": "relação", "variacao": "variação", "evapotr": "evapotr.", "suscetibilidade": "suscetibilidade",
    "estresse": "estresse", "escassez": "escassez", "sazonalidade": "sazonalidade", "numero": "número",
    "obitos": "óbitos", "vitimas": "vítimas", "historico": "histórico", "criticos": "críticos",
    "critico": "crítico", "geologico": "geológico", "hidrologico": "hidrológico", "ecologica": "ecológica",
}


def _ab_legivel(s: str) -> str:
    t = " ".join(AB_ACENTOS.get(w, w) for w in s.split("_"))
    return t[:1].upper() + t[1:]


def _ab_nivel(nome: str, risco: str | None) -> str:
    if risco and risco.startswith(nome) and len(nome) >= min(len(risco), 24):
        return "risco"
    for chave, niv in (("ameaca", "ameaça"), ("indice_de_ameaca", "ameaça"), ("vulnerabilidade", "vulnerabilidade"),
                       ("exposicao", "exposição"), ("sensibilidade", "sensibilidade"),
                       ("capacidade_adaptativa", "capacidade adaptativa")):
        if nome == chave or nome.startswith(chave + "_") or nome.startswith("indice_de_" + chave):
            return niv
    return "indicador (nível inferior da hierarquia)"


def _extrai_adapta() -> dict:
    pasta = ADAPTA / "CSV"
    arqs = sorted(pasta.glob("*.csv")) if pasta.exists() else sorted(ADAPTA.rglob("*.csv"))
    pat = re.compile(r"^(.*)_(\d+)_BR_([a-z]{2})_(\d{4})(?:_([a-z0-9]+))?\.csv$")
    res, outros = {}, Counter()
    for p in arqs:
        m = pat.match(p.name)
        if not m:
            outros["nome fora do padrão"] += 1
            continue
        pref, idx, resol, ano, cen = m.groups()
        if resol != "mu":
            outros[resol] += 1
            continue
        reg = res.setdefault(f"{pref}|{idx}", {"prefixo": pref, "id": idx, "arquivos": [], "valores": {}})
        reg["arquivos"].append(p.name)
        chave = ano if not cen else f"{ano}_{AB_CEN.get(cen, cen)}"
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f, delimiter=";"):
                if r.get("geocod_ibge") in SET7:
                    reg["valores"].setdefault(r["geocod_ibge"], {})[chave] = [num(r["valor"]), r.get("classe")]
    return {"indices": res, "nao_municipais": dict(outros), "n_arquivos": len(arqs)}


def adaptabrasil():
    if not ADAPTA.exists():
        raise FileNotFoundError(ADAPTA)
    r = cache_local("adaptabrasil", [ADAPTA / "LEIAME.txt", ADAPTA / "CSV"], _extrai_adapta)
    idx = r["indices"]
    # descobre os "riscos" de cada setor: o índice de risco repete o próprio nome (truncado em 30 caracteres)
    riscos = defaultdict(set)
    for reg in idx.values():
        setor = next((s for s in AB_SETORES if reg["prefixo"].startswith(s + "_")), None)
        if not setor:
            continue
        resto = reg["prefixo"][len(setor) + 1:]
        for m in re.finditer("_", resto):
            a, b = resto[:m.start()], resto[m.start() + 1:]
            if a.startswith(b) and len(b) >= min(len(a), 24):
                riscos[setor].add(a)
    # um risco verdadeiro é prefixo de muitos índices; descarta coincidências de nome
    for setor in list(riscos):
        riscos[setor] = {x for x in riscos[setor]
                         if sum(1 for reg in idx.values() if reg["prefixo"].startswith(f"{setor}_{x}_")) >= 5}
    fonte = "MCTI — AdaptaBrasil (versão 01/2025), índices e indicadores de risco de impacto da mudança do clima"
    url = "https://sistema.adaptabrasil.mcti.gov.br/"
    cont, vazios = Counter(), []
    for reg in sorted(idx.values(), key=lambda x: (x["prefixo"], int(x["id"]))):
        setor = next((s for s in AB_SETORES if reg["prefixo"].startswith(s + "_")), None)
        if not setor:
            continue
        if not reg["valores"]:
            vazios.append(f"{reg['prefixo']} (id {reg['id']})")
            continue
        resto = reg["prefixo"][len(setor) + 1:]
        risco = max((x for x in riscos[setor] if resto.startswith(x + "_")), key=len, default=None)
        nome = resto[len(risco) + 1:] if risco else resto
        nivel = _ab_nivel(nome, risco)
        setor_nome, vec = AB_SETORES[setor]
        if any(k in nome for k in ("rodovia", "rodoviaria")):
            vec = "malha_viaria"
        series, cen, classes = {}, {}, {}
        for c, vals in reg["valores"].items():
            for k, (v, cl) in vals.items():
                if "_" in k:
                    cen.setdefault(c, {})[k] = v
                else:
                    series.setdefault(c, {})[int(k)] = v
                if cl:
                    classes.setdefault(c, {})[k] = cl
        base = sorted({a for s in series.values() for a in s})
        ok = ind(f"ab_{slug(setor)}_{reg['id']}",
                 f"{setor_nome} — {_ab_legivel(risco) if risco else ''}{' — ' if risco else ''}{_ab_legivel(nome)}",
                 vec, "clima", "índice 0–1 (maior = pior, exceto capacidade adaptativa)", fonte, url,
                 f"AdaptaBrasil id {reg['id']}",
                 f"Valor e classe lidos dos CSV municipais do AdaptaBrasil (ano-base {', '.join(map(str, base)) or 's/d'}"
                 f"{'; cenários ' + ', '.join(sorted({k for v in cen.values() for k in v})) if cen else ''}).",
                 "Índice composto normalizado para comparação entre municípios do Brasil; nome truncado em 30 caracteres e sem acentos na origem; não é medição direta.",
                 series, cenarios=cen, arquivo=ADAPTA / "CSV", nd=3,
                 setor=setor_nome, risco=_ab_legivel(risco) if risco else None, nivel=nivel,
                 id_adaptabrasil=int(reg["id"]), classes=classes, arquivos=reg["arquivos"])
        if ok:
            cont[(setor_nome, "com cenários" if cen else "só ano-base")] += 1
        else:  # arquivo existe, mas todos os municípios vêm como "Dado indisponível"
            vazios.append(f"{_ab_legivel(nome)} (id {reg['id']}, {setor_nome})")
    log("   AdaptaBrasil por setor:", dict(cont))
    if vazios:
        lacuna("AdaptaBrasil — índices municipais sem valor para os municípios da lista",
               f"{len(vazios)} índices existem no pacote, mas vêm sem valor ('Dado indisponível') para todos os municípios: " + "; ".join(vazios),
               "Sem ação: o AdaptaBrasil só calcula esses índices para outras regiões (p.ex. programas do semiárido).")
    nm = r["nao_municipais"]
    if nm:
        lacuna("AdaptaBrasil — infraestrutura rodoviária, ferroviária e portuária",
               f"Os índices desses setores existem só por trecho de via ('tr': {nm.get('tr', 0)} arquivos) ou por porto "
               f"('po': {nm.get('po', 0)} arquivos), sem geocódigo municipal; não entram em série municipal.",
               "Cruzar espacialmente os shapefiles de trechos (pastas infraestrutura_*) com os raios da unidade no s02_camadas.py.")


# --------------------------------------------------------------------------
# 4. ANA — Índice de Segurança Hídrica (PNSH), dimensões humana e econômica
# --------------------------------------------------------------------------
def ana_ish():
    import openpyxl

    def le(arq: Path, chave: str) -> dict:
        wb = openpyxl.load_workbook(arq, read_only=True, data_only=True)
        ws = next(w for w in wb.worksheets if w.title.upper() != "DICIONARIO")
        it = ws.iter_rows(values_only=True)
        cab = [str(c).strip() for c in next(it)]
        ic = cab.index(chave)
        out = {}
        for row in it:
            g = str(row[ic]).strip() if row[ic] is not None else ""
            if g in SET7:
                out[g] = {cab[i]: row[i] for i in range(len(cab)) if isinstance(row[i], (int, float))}
        return out

    def extrai():
        d = {}
        for dim, chave in (("Humano", "ihu_mun_cd"), ("Economico", "ihe_mun_cd")):
            for ano in (2017, 2035):
                p = ANA_ISH / f"ISH_{dim}_{ano}_vF.xlsx"
                if p.exists():
                    d[f"{dim}_{ano}"] = le(p, chave)
        return d

    fontes = [ANA_ISH / f"ISH_{d}_{a}_vF.xlsx" for d in ("Humano", "Economico") for a in (2017, 2035)]
    d = cache_local("ana_ish", fontes, extrai)
    fonte = "ANA — Plano Nacional de Segurança Hídrica (PNSH), Índice de Segurança Hídrica"
    url = "https://pnsh.ana.gov.br/seguranca"
    campos = [
        ("Humano", "ihu_cs_ish", "ish_humano_classe", "ISH — dimensão humana (classe 1 mínima … 5 máxima)", "classe (1–5)", 1),
        ("Humano", "ihu_pc_risco", "ish_humano_pop_risco_pct", "População urbana em risco hídrico (ISH humano)", "% da população", 100),
        ("Economico", "ihe_cs_ishind", "ish_econ_industria_classe", "ISH — dimensão econômica, indústria (classe 1–5)", "classe (1–5)", 1),
        ("Economico", "ihe_pc_riscoind", "ish_econ_industria_risco_pct", "Valor adicionado da indústria em risco hídrico", "% do VAB industrial", 100),
        ("Economico", "ihe_cs_ishirrig", "ish_econ_irrigacao_classe", "ISH — dimensão econômica, irrigação (classe 1–5)", "classe (1–5)", 1),
        ("Economico", "ihe_pc_riscoirrig", "ish_econ_irrigacao_risco_pct", "Valor da produção irrigada em risco hídrico", "% do valor", 100),
        ("Economico", "ihe_cs_ishanim", "ish_econ_pecuaria_classe", "ISH — dimensão econômica, pecuária (classe 1–5)", "classe (1–5)", 1),
        ("Economico", "ihe_pc_riscoanim", "ish_econ_pecuaria_risco_pct", "Valor da produção pecuária em risco hídrico", "% do valor", 100),
    ]
    for dim, campo, id_, nome, un, fator in campos:
        base, fut = d.get(f"{dim}_2017", {}), d.get(f"{dim}_2035", {})
        s = {c: {2017: v[campo] * fator} for c, v in base.items() if campo in v}
        cen = {c: {"2035_pnsh": v[campo] * fator} for c, v in fut.items() if campo in v}
        ind(id_, nome, "agua_superficial", "clima", un, fonte, url, f"ISH_{dim}_2017_vF.xlsx / ISH_{dim}_2035_vF.xlsx ({campo})",
            f"Leitura do campo {campo} por município; 2017 = diagnóstico, 2035 = cenário do PNSH (em `cenarios`).",
            "Índice modelado pela ANA por ottobacia e agregado ao município; apenas dois pontos no tempo (2017 e 2035).",
            s, cenarios=cen, arquivo=ANA_ISH, nd=3)
    lacuna("ANA — ISH dimensões ecossistêmica e de resiliência",
           "As planilhas ISH_Ecossistemico_* e ISH_Resiliencia_* são indexadas por ottobacia (ivv_ach_cd), sem chave municipal.",
           "Cruzar as ottobacias (BHO 2013) com os municípios no s03_agua.py; a camada ish_ana.geojson já traz o ISH espacializado.")


# --------------------------------------------------------------------------
# 5. HidroWeb/ANA — chuva por estação e qualidade da água
# --------------------------------------------------------------------------
def _le_hidroweb(p: Path) -> list[dict]:
    txt = p.read_text(encoding="latin1")
    i = txt.find("EstacaoCodigo;")
    return list(csv.DictReader(io.StringIO(txt[i:]), delimiter=";"))


def hidroweb():
    pasta = next((d for d in sorted(HIDROWEB.iterdir()) if d.is_dir()), HIDROWEB)
    fonte = "ANA — HidroWeb, séries históricas de estações"
    url = "https://www.snirh.gov.br/hidroweb/serieshistoricas"
    tot, mx, dias, incompletos, est = {}, {}, {}, {}, {}
    for p in sorted(pasta.glob("*_Chuvas.csv")):
        cod = p.name.split("_")[0]
        meses: dict = {}
        for r in _le_hidroweb(p):
            try:
                _, mes, ano = r["Data"].split("/")
            except ValueError:
                continue
            k = (int(ano), int(mes))
            niv = int(r["NivelConsistencia"] or 0)
            if num(r["Total"]) is None:
                continue
            if k not in meses or niv > meses[k][0]:  # prefere dado consistido (2) ao bruto (1)
                meses[k] = (niv, num(r["Total"]), num(r["Maxima"]), num(r["NumDiasDeChuva"]))
        anos = sorted({a for a, _ in meses})
        tot[cod], mx[cod], dias[cod], incompletos[cod] = {}, {}, {}, []
        for a in anos:
            ms = [meses[(a, m)] for m in range(1, 13) if (a, m) in meses]
            if len(ms) < 12:
                incompletos[cod].append(a)
                continue
            tot[cod][a] = sum(x[1] for x in ms)
            if all(x[2] is not None for x in ms):
                mx[cod][a] = max(x[2] for x in ms)
            if all(x[3] is not None for x in ms):
                dias[cod][a] = sum(x[3] for x in ms)
        est[cod] = {"codigo": cod, "nome": None, "lat": None, "lon": None, "municipio": None,
                    "periodo": [anos[0], anos[-1]] if anos else None, "anos_completos": len(tot[cod]),
                    "anos_incompletos_descartados": incompletos[cod]}
    lim = ("O CSV da estação não traz nome nem coordenadas (ficam nulos); anos com menos de 12 meses válidos foram descartados, "
           "o que abre falhas na série.")
    met = "Soma dos totais mensais (campo Total) do ano; em mês com dado bruto e consistido usa-se o consistido; só anos com 12 meses."
    ind("hw_chuva_anual_mm", "Precipitação total anual por estação pluviométrica", "clima", "clima", "mm/ano", fonte, url,
        "HidroWeb — Chuvas", met, lim, tot, resolucao="estação", arquivo=pasta, nd=1,
        chave_series="codigo_estacao_ana", estacoes=est)
    ind("hw_chuva_max_diaria_mm", "Maior chuva diária do ano por estação", "clima", "clima", "mm/dia", fonte, url,
        "HidroWeb — Chuvas", "Máximo anual do campo Maxima (maior total diário do mês), em anos com 12 meses válidos.", lim, mx,
        resolucao="estação", arquivo=pasta, nd=1, chave_series="codigo_estacao_ana", estacoes=est)
    ind("hw_dias_chuva", "Número de dias de chuva no ano por estação", "clima", "clima", "dias/ano", fonte, url,
        "HidroWeb — Chuvas", "Soma anual do campo NumDiasDeChuva, em anos com 12 meses válidos.", lim, dias,
        resolucao="estação", arquivo=pasta, nd=0, chave_series="codigo_estacao_ana", estacoes=est)
    lacuna("HidroWeb — coordenadas e nomes das estações pluviométricas e de qualidade",
           "Os CSV de série histórica trazem só o código da estação; latitude/longitude e nome não constam do arquivo.",
           "Baixar o Inventário de Estações do HidroWeb/SNIRH (ANA) e juntar pelo código; estações: " + ", ".join(sorted(est)))

    vazios = sorted(p.name.split("_")[0] for p in pasta.glob("*_csv.zip") if p.stat().st_size < 100)
    if vazios:
        lacuna("HidroWeb — estações baixadas sem dados (vazão e qualidade)",
               f"Os arquivos das estações {', '.join(vazios)} vieram vazios do HidroWeb (zip de {min(p.stat().st_size for p in pasta.glob('*_csv.zip'))} bytes); "
               "não há série de vazão (fluviométrica) na pasta local.",
               "Baixar de novo no HidroWeb/SNIRH escolhendo o tipo de dado (Vazões, Cotas, Qualidade) e conferir o inventário da estação.")
    # qualidade da água
    par = [("OD", "Oxigênio dissolvido", "mg/L"), ("DBO", "Demanda bioquímica de oxigênio (DBO)", "mg/L"),
           ("DQO", "Demanda química de oxigênio (DQO)", "mg/L"), ("pH", "pH", "pH"), ("Turbidez", "Turbidez", "UNT"),
           ("FosfatoTotal", "Fosfato total", "mg/L"), ("FosforoTotal", "Fósforo total", "mg/L"),
           ("NitrogenioTotal", "Nitrogênio total", "mg/L"), ("NitrogenioAmoniacal", "Nitrogênio amoniacal", "mg/L"),
           ("Nitratos", "Nitrato", "mg/L"), ("ColiformesFecais", "Coliformes fecais (termotolerantes)", "NMP/100 mL"),
           ("ColiformesTermotolerantes", "Coliformes termotolerantes", "NMP/100 mL"),
           ("SolTotais", "Sólidos totais", "mg/L"), ("CondutividadeEletrica", "Condutividade elétrica", "µS/cm"),
           ("TempAmostra", "Temperatura da água", "°C"), ("IQA", "Índice de Qualidade das Águas (IQA)", "0–100")]
    for p in sorted(pasta.glob("*_QualAgua.csv")):
        cod = p.name.split("_")[0]
        rows = _le_hidroweb(p)
        for campo, nome, un in par:
            pordata = defaultdict(list)
            for r in rows:
                v = num(r.get(campo))
                if v:  # zero no HidroWeb é campo não medido (status "branco"), não concentração nula
                    pordata[r["Data"]].append(v)
            porano = defaultdict(list)
            for data, vs in pordata.items():  # a mesma coleta aparece em mais de uma linha (NumMedicao)
                try:
                    porano[int(data.split("/")[2])].append(sum(vs) / len(vs))
                except (ValueError, IndexError):
                    continue
            if not porano:
                continue
            mediana = "Coliformes" in campo
            s = {a: (sorted(v)[len(v) // 2] if mediana else sum(v) / len(v)) for a, v in porano.items()}
            ind(f"hw_qualagua_{cod}_{slug(campo)}", f"Qualidade da água — {nome} (estação {cod})", "agua_superficial",
                "ambiental", un, fonte, url, "HidroWeb — Qualidade da água",
                f"{'Mediana' if mediana else 'Média'} anual das amostras do campo {campo}.",
                "Poucas campanhas por ano (ver n_amostras); valores repetidos (p.ex. DBO 2 ou 3, DQO 50) são limites de detecção; zeros foram tratados como não medido.",
                {cod: s}, resolucao="estação", arquivo=p, nd=3, chave_series="codigo_estacao_ana",
                n_amostras={cod: {str(a): len(v) for a, v in sorted(porano.items())}},
                estacoes={cod: {"codigo": cod, "nome": None, "lat": None, "lon": None}})


# --------------------------------------------------------------------------
# 6. SNIS — água e esgoto (série do prestador local)
# --------------------------------------------------------------------------
SNIS_CAMPOS = [
    ("AG006", "Volume de água produzido", "1.000 m³/ano", "agua_superficial"),
    ("AG010", "Volume de água consumido", "1.000 m³/ano", "agua_superficial"),
    ("AG011", "Volume de água faturado", "1.000 m³/ano", "servicos_publicos"),
    ("ES005", "Volume de esgoto coletado", "1.000 m³/ano", "servicos_publicos"),
    ("ES006", "Volume de esgoto tratado", "1.000 m³/ano", "agua_superficial"),
    ("AG001", "População total atendida com abastecimento de água", "habitantes", "servicos_publicos"),
    ("ES001", "População total atendida com esgotamento sanitário", "habitantes", "servicos_publicos"),
    ("IN022", "Consumo médio per capita de água", "L/hab./dia", "servicos_publicos"),
    ("IN049", "Índice de perdas na distribuição", "%", "servicos_publicos"),
    ("IN051", "Índice de perdas por ligação", "L/dia/ligação", "servicos_publicos"),
    ("IN055", "Índice de atendimento total de água", "%", "servicos_publicos"),
    ("IN056", "Índice de atendimento total de esgoto", "%", "servicos_publicos"),
    ("IN016", "Índice de tratamento de esgoto", "%", "servicos_publicos"),
    ("IN046", "Índice de esgoto tratado referido à água consumida", "%", "agua_superficial"),
]


def snis():
    bruto = SNIS.read_bytes()
    txt = bruto.decode("utf-16") if bruto[:2] in (b"\xff\xfe", b"\xfe\xff") or bruto[1:2] == b"\x00" else bruto.decode("latin1")
    rd = csv.reader(io.StringIO(txt), delimiter=";")
    cab = [c.replace("\x00", "").strip() for c in next(rd)]
    ic = cab.index("Código do Município")
    ia = next(i for i, c in enumerate(cab) if c.lower().startswith("ano de refer"))
    linhas = [r for r in rd if len(r) > ia and r[ic].strip()[:6] in SET6 and r[ia].strip().isdigit()]
    presentes = {DE6[r[ic].strip()[:6]] for r in linhas}
    for cod, nome, un, vec in SNIS_CAMPOS:
        j = next((i for i, c in enumerate(cab) if c.startswith(cod + " ")), None)
        if j is None:
            continue
        s = defaultdict(dict)
        for r in linhas:
            v = num_br(r[j]) if j < len(r) else None
            if v is not None:
                s[DE6[r[ic].strip()[:6]]][int(r[ia])] = s[DE6[r[ic].strip()[:6]]].get(int(r[ia]), 0) + v if cod[:2] in ("AG", "ES") else v
        ind(f"snis_{cod.lower()}", f"{nome} (SNIS {cod})", vec, "social" if vec == "servicos_publicos" else "ambiental",
            un, "SNIS — Série Histórica, dados desagregados por prestador (Ministério das Cidades)",
            "http://app4.mdr.gov.br/serieHistorica/", f"SNIS {cod}",
            f"Leitura direta da coluna {cod} da exportação 'Desagregado' por município e ano de referência.",
            "Autodeclarado pelo prestador; o SNIS não separa manancial superficial de subterrâneo e o arquivo local cobre só "
            + ", ".join(sorted(NOME[c] for c in presentes)) + ".",
            s, arquivo=SNIS, nd=2)
    fora = [NOME[c] for c in CODES if c not in presentes]
    if fora:
        lacuna("SNIS — água e esgoto nos demais municípios",
               f"A exportação local do SNIS só contém {', '.join(sorted(NOME[c] for c in presentes))}; faltam {len(fora)} municípios.",
               "Exportar em app4.mdr.gov.br/serieHistorica (Água e Esgotos > Desagregado) para todos os municípios da lista, "
               "ou usar o SINISA (2023+), e salvar no mesmo formato.")


# --------------------------------------------------------------------------
# 7. SIDRA/IBGE
# --------------------------------------------------------------------------
def sidra(tabela: int, variaveis: str, classif: dict | None = None, periodos: str = "all",
          nivel: str = "n6", locais: str | None = None) -> list[dict]:
    """Consulta a API SIDRA e devolve registros {loc, var, ano, valor, cats}.

    '-' (zero absoluto do IBGE) vira 0; '...', '..' e 'X' (indisponível/sigilo) são descartados.
    """
    def uma(locs: str) -> list:
        url = f"https://apisidra.ibge.gov.br/values/t/{tabela}/{nivel}/{locs}/v/{variaveis}/p/{periodos}"
        for c, cats in (classif or {}).items():
            url += f"/c{c}/{cats}"
        return fetch_json(url, timeout=180)

    if locais is None and nivel == "n6":
        try:
            dados = uma(",".join(CODES))
        except Exception:  # consulta grande demais: divide em blocos
            dados = []
            for i in range(0, len(CODES), 7):
                parte = uma(",".join(CODES[i:i + 7]))
                dados += parte if not dados else parte[1:]
    else:
        dados = uma(locais or "all")
    if not dados or not isinstance(dados, list) or len(dados) < 2:
        return []
    cab = dados[0]
    dim = {v.replace(" (Código)", ""): k for k, v in cab.items() if re.fullmatch(r"D\d+C", k)}
    kloc = cab and "D1C"
    kvar = dim.get("Variável")
    ktmp = next(dim[n] for n in ("Ano", "Mês", "Trimestre", "Semestre") if n in dim)
    fixos = {kloc, kvar, ktmp}
    out = []
    for l in dados[1:]:
        v = l.get("V")
        if v in (None, "", "...", "..", "X"):
            continue
        valor = 0.0 if v == "-" else num(v)
        if valor is None:
            continue
        out.append({"loc": l[kloc], "var": l[kvar], "ano": int(str(l[ktmp])[:4]), "periodo": str(l[ktmp]),
                    "valor": valor, "unidade": l.get("MN"),
                    "cats": {n: l[k] for n, k in dim.items() if k not in fixos}})
    return out


def por_mun(regs: list[dict], var: str | int | None = None, **filtros) -> dict:
    """Filtra registros e devolve {municipio: {ano: valor}}.

    Cada filtro é `trecho_do_nome_da_classificacao=codigo_da_categoria`
    (p.ex. situacao="1", lixo="2520"); o trecho é comparado sem acentos.
    """
    s = defaultdict(dict)
    for r in regs:
        if var is not None and r["var"] != str(var):
            continue
        ok = True
        for trecho, cod in filtros.items():
            achou = [v for n, v in r["cats"].items() if trecho in slug(n)]
            if not achou or any(v != str(cod) for v in achou):
                ok = False
                break
        if ok:
            s[r["loc"]][r["ano"]] = r["valor"]
    return s


def razao(a: dict, b: dict, fator: float = 100.0) -> dict:
    return {c: {ano: fator * a[c][ano] / b[c][ano] for ano in a[c] if b.get(c, {}).get(ano)} for c in a}


def junta(*ss: dict) -> dict:
    """Une séries {mun: {ano: v}}; as primeiras têm precedência no mesmo ano."""
    out = defaultdict(dict)
    for s in reversed(ss):
        for c, d in s.items():
            out[c].update(d)
    return out


IBGE = "https://sidra.ibge.gov.br/tabela/"
POP: dict = {}        # população combinada (censo + contagem + estimativa), usada em denominadores
AREA: dict = {}       # km² (Censo 2022, tabela 4714)


def tenta(nome: str, fn):
    """Cada tabela SIDRA é independente: se falhar, vira lacuna e o resto segue."""
    try:
        return fn()
    except Exception as e:
        lacuna(f"SIDRA — {nome}", f"consulta falhou: {type(e).__name__}: {str(e)[:160]}",
               "Rodar novamente (a API SIDRA oscila) ou baixar a tabela em sidra.ibge.gov.br.")
        return None


def sidra_demografia():
    global POP, AREA
    c202 = tenta("202 população por situação (censos 1970–2010)",
                 lambda: sidra(202, "93", {"2": "0", "1": "0,1,2"})) or []
    c22 = tenta("9923 população por situação (Censo 2022)",
                lambda: sidra(9923, "93", {"1": "6795,1,2"}, "2022")) or []
    c07 = tenta("793 Contagem da População 2007", lambda: sidra(793, "93", None, "2007")) or []
    est = tenta("6579 estimativas de população", lambda: sidra(6579, "9324")) or []
    a22 = tenta("4714 área e densidade (Censo 2022)", lambda: sidra(4714, "93,6318,614", None, "2022")) or []

    censo = junta(por_mun(c202, 93, situacao="0"), por_mun(c22, 93, situacao="6795"))
    urb = junta(por_mun(c202, 93, situacao="1"), por_mun(c22, 93, situacao="1"))
    rur = junta(por_mun(c202, 93, situacao="2"), por_mun(c22, 93, situacao="2"))
    cont, esti = por_mun(c07, 93), por_mun(est, 9324)
    POP = junta(censo, cont, esti)
    AREA = {c: d.get(2022) for c, d in por_mun(a22, 6318).items()}
    f = "IBGE — Censos Demográficos, Contagem da População e Estimativas de População"
    ind("pop_residente", "População residente (censos, contagem 2007 e estimativas anuais)", "demografia", "social",
        "pessoas", f, IBGE + "6579", "SIDRA 202, 9923, 793, 6579",
        "Censos 1970–2010 (t. 202) e 2022 (t. 9923), Contagem 2007 (t. 793) e estimativas anuais (t. 6579) nos demais anos; censo prevalece.",
        "Mistura contagens e estimativas: há degrau entre a estimativa de 2021 e o Censo 2022; não há valor para 2023.",
        POP, nd=0, anos_censo=sorted({a for d in censo.values() for a in d}))
    ind("pop_urbana", "População urbana (censos)", "demografia", "social", "pessoas", "IBGE — Censos Demográficos",
        IBGE + "202", "SIDRA 202, 9923", "População em situação de domicílio urbana nos censos de 1970 a 2022.",
        "Só anos censitários; a definição de urbano segue a lei municipal vigente em cada censo.", urb, nd=0)
    ind("pop_rural", "População rural (censos)", "demografia", "social", "pessoas", "IBGE — Censos Demográficos",
        IBGE + "202", "SIDRA 202, 9923", "População em situação de domicílio rural nos censos de 1970 a 2022.",
        "Só anos censitários; a definição de rural segue a lei municipal vigente em cada censo.", rur, nd=0)
    ind("taxa_urbanizacao", "Taxa de urbanização", "demografia", "social", "% da população", "IBGE — Censos Demográficos",
        IBGE + "202", "SIDRA 202, 9923", "População urbana ÷ população total × 100 em cada censo.",
        "Só anos censitários; perímetros urbanos mudam por lei municipal entre censos.", razao(urb, censo), nd=2)
    area = {c: (AREA.get(c) or AREA_KM2.get(c)) for c in CODES}
    dens = {c: {a: v / area[c] for a, v in d.items()} for c, d in POP.items() if area.get(c)}
    ind("densidade_demografica", "Densidade demográfica", "demografia", "social", "hab./km²",
        "IBGE — Censos Demográficos, Estimativas de População e Áreas Territoriais", IBGE + "4714", "SIDRA 4714, 202, 6579",
        "População (série combinada) ÷ área territorial do Censo 2022 (t. 4714), mantida fixa em toda a série.",
        "Área fixa de 2022: desmembramentos municipais anteriores distorcem os primeiros anos.", dens, nd=2,
        area_km2={c: arred(a, 2) for c, a in area.items() if a})
    if POP and esti:
        for c in FOCO:
            e21, c22v = esti.get(c, {}).get(2021), censo.get(c, {}).get(2022)
            if e21 and c22v and abs(e21 - c22v) / c22v > 0.03:
                lacuna(f"População — estimativa 2021 × Censo 2022 ({NOME[c]})",
                       f"Estimativa IBGE 2021 = {e21:,.0f} hab.; Censo 2022 = {c22v:,.0f} hab. (diferença de {100 * (e21 - c22v) / c22v:+.1f}%): "
                       "a série combinada tem degrau em 2022 e as estimativas de 2011–2021 superestimam a população.".replace(",", "."),
                       "Para taxas per capita de 2011–2021, preferir a retroprojeção do IBGE quando publicada.", "inconsistencia")


def sidra_economia():
    pib = tenta("5938 PIB dos municípios", lambda: sidra(5938, "37,498,513,517,6575,525,543")) or []
    f = "IBGE — Produto Interno Bruto dos Municípios"
    lim = "Valores a preços correntes (não comparáveis no tempo sem deflator); o VAB industrial fica no município da planta, não onde a renda circula."
    nomes = {"37": ("pib", "Produto Interno Bruto a preços correntes"), "498": ("vab_total", "Valor adicionado bruto total"),
             "513": ("vab_agropecuaria", "Valor adicionado bruto da agropecuária"),
             "517": ("vab_industria", "Valor adicionado bruto da indústria"),
             "6575": ("vab_servicos", "Valor adicionado bruto dos serviços (exceto administração pública)"),
             "525": ("vab_adm_publica", "Valor adicionado bruto da administração pública"),
             "543": ("impostos_produtos", "Impostos, líquidos de subsídios, sobre produtos")}
    s = {v: por_mun(pib, v) for v in nomes}
    for v, (id_, nome) in nomes.items():
        ind(id_, nome, "economia", "economico", "R$ mil correntes", f, IBGE + "5938", "SIDRA 5938",
            f"Variável {v} da tabela 5938 (referência 2010), série anual.", lim, s[v], nd=0)
    for v in ("513", "517", "6575", "525"):
        id_, nome = nomes[v]
        ind(id_ + "_pct", nome.replace("Valor adicionado bruto", "Participação") + " no VAB total", "economia", "economico",
            "% do VAB total", f, IBGE + "5938", "SIDRA 5938", f"Variável {v} ÷ variável 498 × 100.",
            "Participação relativa: cai mesmo quando o setor cresce, se outro cresce mais.", razao(s[v], s["498"]), nd=2)
    if not s["37"]:
        return
    up, uv = max(a for d in s["37"].values() for a in d), max((a for d in s["517"].values() for a in d), default=None)
    if uv and uv < up:
        lacuna(f"VAB por setor (agropecuária, indústria, serviços, administração pública) de {uv + 1} a {up}",
               f"Na tabela SIDRA 5938 o PIB total vai até {up}, mas o VAB por atividade e os impostos vêm como '...' (não disponível) depois de {uv}; "
               "os anos mais recentes ficam sem a composição setorial do valor adicionado.",
               "Baixar a base completa 'PIB dos Municípios' (xlsx) no portal do IBGE ou aguardar a carga da nova série no SIDRA.")
    ppc = {c: {a: 1000 * v / POP[c][a] for a, v in d.items() if POP.get(c, {}).get(a)} for c, d in s["37"].items()}
    ind("pib_per_capita", "PIB per capita a preços correntes", "economia", "economico", "R$ correntes/hab.",
        "IBGE — PIB dos Municípios e Estimativas de População", IBGE + "5938", "SIDRA 5938, 6579, 202, 9923, 793",
        "PIB (t. 5938) ÷ população do mesmo ano (censo, contagem ou estimativa).",
        "Sem valor nos anos sem população publicada (p.ex. 2023); as estimativas de 2011–2021 superestimam a população e rebaixam o per capita.",
        ppc, nd=0)
    ipca = tenta("1737 IPCA número-índice", lambda: sidra(1737, "2266", None, "all", "n1", "all")) or []
    if ipca:
        m = defaultdict(list)
        for r in ipca:
            m[r["ano"]].append(r["valor"])
        idx = {a: sum(v) / len(v) for a, v in m.items() if len(v) == 12}
        base = max(a for d in s["37"].values() for a in d if a in idx)
        defl = lambda d: {a: v * idx[base] / idx[a] for a, v in d.items() if a in idx}
        lim2 = "Deflacionado pelo IPCA (preços ao consumidor), não pelo deflator implícito do PIB: aproximação para comparar anos."
        ind("pib_real", f"PIB a preços de {base} (deflacionado pelo IPCA)", "economia", "economico", f"R$ mil de {base}",
            "IBGE — PIB dos Municípios e IPCA", IBGE + "5938", "SIDRA 5938, 1737",
            f"PIB corrente × (IPCA médio de {base} ÷ IPCA médio do ano), com número-índice mensal da t. 1737.", lim2,
            {c: defl(d) for c, d in s["37"].items()}, nd=0, ano_base=base)
        ind("vab_industria_real", f"VAB da indústria a preços de {base} (deflacionado pelo IPCA)", "economia", "economico",
            f"R$ mil de {base}", "IBGE — PIB dos Municípios e IPCA", IBGE + "5938", "SIDRA 5938, 1737",
            f"VAB industrial corrente × (IPCA médio de {base} ÷ IPCA médio do ano).", lim2,
            {c: defl(d) for c, d in s["517"].items()}, nd=0, ano_base=base)
        ind("pib_per_capita_real", f"PIB per capita a preços de {base} (deflacionado pelo IPCA)", "economia", "economico",
            f"R$ de {base}/hab.", "IBGE — PIB dos Municípios, IPCA e Estimativas de População", IBGE + "5938",
            "SIDRA 5938, 1737, 6579", f"PIB per capita corrente × (IPCA médio de {base} ÷ IPCA médio do ano).", lim2,
            {c: defl(d) for c, d in ppc.items()}, nd=0, ano_base=base)


def sidra_emprego():
    v = "706,707,708,662,1606,10143"
    a = tenta("1685 CEMPRE 2006–2021", lambda: sidra(1685, v)) or []
    b = tenta("9509 CEMPRE 2022+", lambda: sidra(9509, v)) or []
    f = "IBGE — Cadastro Central de Empresas (CEMPRE)"
    lim = ("Só emprego formal em organizações com CNPJ, registrado no município da unidade local; quebra de série em 2022 "
           "(t. 1685 encerrada em 2021; t. 9509 com novas fontes).")
    for var, id_, nome, un, vec in (
            ("706", "cempre_unidades_locais", "Unidades locais de empresas e outras organizações", "unidades", "emprego_renda"),
            ("707", "cempre_pessoal_ocupado", "Pessoal ocupado total", "pessoas", "emprego_renda"),
            ("708", "cempre_pessoal_assalariado", "Pessoal ocupado assalariado", "pessoas", "emprego_renda"),
            ("662", "cempre_salarios", "Salários e outras remunerações", "R$ mil correntes", "emprego_renda"),
            ("1606", "cempre_salario_medio_sm", "Salário médio mensal", "salários mínimos", "emprego_renda"),
            ("10143", "cempre_salario_medio_reais", "Salário médio mensal em reais", "R$ correntes", "emprego_renda")):
        ind(id_, nome, vec, "social", un, f, IBGE + "9509", "SIDRA 1685 (2006–2021) e 9509 (2022+)",
            f"Variável {var} das tabelas 1685 e 9509 encadeadas por ano.", lim, junta(por_mun(b, var), por_mun(a, var)), nd=2)
    po = junta(por_mun(b, 707), por_mun(a, 707))
    ind("cempre_ocupados_por_100hab", "Pessoal ocupado formal por 100 habitantes", "emprego_renda", "social",
        "ocupados por 100 hab.", "IBGE — CEMPRE e Estimativas de População", IBGE + "9509", "SIDRA 1685, 9509, 6579",
        "Pessoal ocupado total ÷ população do mesmo ano × 100.",
        "Ocupados são contados onde trabalham e a população onde mora: valores altos indicam polo de emprego, não pleno emprego.",
        {c: {a_: 100 * v_ / POP[c][a_] for a_, v_ in d.items() if POP.get(c, {}).get(a_)} for c, d in po.items()}, nd=2)
    r = tenta("10295 rendimento domiciliar per capita (Censo 2022)",
              lambda: sidra(10295, "13431,13534", {"2": "6794", "86": "95251", "58": "95253"}, "2022")) or []
    for var, id_, nome in (("13431", "renda_domiciliar_pc_media", "Rendimento domiciliar per capita médio mensal"),
                           ("13534", "renda_domiciliar_pc_mediana", "Rendimento domiciliar per capita mediano mensal")):
        ind(id_, nome, "emprego_renda", "social", "R$ de 2022", "IBGE — Censo Demográfico 2022", IBGE + "10295", "SIDRA 10295",
            f"Variável {var}, total de sexo, cor ou raça e idade.",
            "Fotografia de 2022 (questionário da amostra); sem ponto anterior comparável nesta extração.",
            por_mun(r, var), nd=0)


def sidra_habitacao():
    f22, f10, f00 = "IBGE — Censo Demográfico 2022", "IBGE — Censo Demográfico 2010", "IBGE — Censo Demográfico 2000"
    fs = "IBGE — Censos Demográficos 2000, 2010 e 2022"
    d22 = tenta("4712 domicílios (2022)", lambda: sidra(4712, "381,382,5930", None, "2022")) or []
    ag00 = tenta("1436 água (2000)", lambda: sidra(1436, "96,137", {"1": "0", "61": "0,92853"}, "2000")) or []
    es00 = tenta("1437 esgoto (2000)", lambda: sidra(1437, "96", {"1": "0", "11558": "0,92855,92856"}, "2000")) or []
    lx00 = tenta("1439 lixo (2000)", lambda: sidra(1439, "96", {"1": "0", "67": "0,2520"}, "2000")) or []
    ag10 = tenta("3217 água (2010)", lambda: sidra(3217, "96,137", {"1": "0", "61": "0,92853", "67": "0", "309": "0"}, "2010")) or []
    lx10 = tenta("3217 lixo (2010)", lambda: sidra(3217, "96", {"1": "0", "61": "0", "67": "0,2520", "309": "0"}, "2010")) or []
    es10 = tenta("3216 esgoto (2010)", lambda: sidra(3216, "96", {"1": "0", "125": "0", "63": "0", "299": "0,2945,2959,2946,2960", "300": "0"}, "2010")) or []
    ag22 = tenta("6803 água (2022)", lambda: sidra(6803, "381", {"1821": "72129,72144,72145,72153"}, "2022")) or []
    es22 = tenta("6805 esgoto (2022)", lambda: sidra(6805, "381", {"11558": "46292,46290,72112,72113"}, "2022")) or []
    lx22 = tenta("6892 lixo (2022)", lambda: sidra(6892, "381", {"67": "10972,2520"}, "2022")) or []
    limc = "Três pontos (2000, 2010, 2022) com mudanças de questionário: 2022 conta domicílios ocupados e reclassifica categorias."

    dom = junta(por_mun(ag00, 96, abastecimento="0"), por_mun(ag10, 96, abastecimento="0"), por_mun(d22, 381))
    mor = junta(por_mun(ag00, 137, abastecimento="0"), por_mun(ag10, 137, abastecimento="0"), por_mun(d22, 382))
    ind("domicilios", "Domicílios particulares permanentes (ocupados)", "habitacao", "social", "domicílios", fs, IBGE + "4712",
        "SIDRA 1436, 3217, 4712", "Total de domicílios particulares permanentes em 2000 e 2010 e ocupados em 2022.", limc, dom, nd=0)
    ind("moradores_por_domicilio", "Média de moradores por domicílio", "habitacao", "social", "moradores/domicílio", fs,
        IBGE + "4712", "SIDRA 1436, 3217, 4712", "Moradores em domicílios particulares permanentes ÷ domicílios, por censo.",
        limc, razao(mor, dom, 1.0), nd=2)
    if POP and dom:
        cres = {}
        for c, d in dom.items():
            anos = sorted(d)
            cres[c] = {}
            for i in range(1, len(anos)):
                a0, a1 = anos[i - 1], anos[i]
                p0, p1 = POP.get(c, {}).get(a0), POP.get(c, {}).get(a1)
                if p0 and p1 and d[a0]:
                    cres[c][a1] = (100 * ((d[a1] / d[a0]) ** (1 / (a1 - a0)) - 1)) - (100 * ((p1 / p0) ** (1 / (a1 - a0)) - 1))
        ind("domicilios_menos_populacao_tx", "Crescimento dos domicílios acima do da população (pressão por habitação)",
            "habitacao", "social", "pontos percentuais ao ano", fs, IBGE + "4712", "SIDRA 1436, 3217, 4712, 202, 9923",
            "Taxa geométrica anual dos domicílios menos a da população no período intercensitário que termina no ano indicado.",
            "Indicador indireto: não mede déficit habitacional, aluguel nem domicílios vagos.", cres, nd=2)

    agua = junta(razao(por_mun(ag00, 96, abastecimento="92853"), por_mun(ag00, 96, abastecimento="0")),
                 razao(por_mun(ag10, 96, abastecimento="92853"), por_mun(ag10, 96, abastecimento="0")),
                 razao(por_mun(ag22, 381, abastecimento="72144"), por_mun(ag22, 381, abastecimento="72129")))
    ind("agua_rede_geral_pct", "Domicílios abastecidos pela rede geral de água", "servicos_publicos", "social",
        "% dos domicílios", fs, IBGE + "6803", "SIDRA 1436, 3217, 6803",
        "Domicílios com rede geral como forma (principal) de abastecimento ÷ total; em 2022, categoria 'possui ligação e a utiliza como forma principal'.",
        limc, agua, nd=2)
    ind("agua_sem_rede_pct", "Domicílios sem ligação à rede geral de água (poço, nascente e outras formas)",
        "agua_subterranea", "social", "% dos domicílios", f22, IBGE + "6803", "SIDRA 6803",
        "Categoria 'não possui ligação com a rede geral' ÷ total de domicílios ocupados (2022).",
        "Fotografia de 2022; reúne poço profundo, poço raso, nascente e outras formas, sem medir volume captado.",
        razao(por_mun(ag22, 381, abastecimento="72153"), por_mun(ag22, 381, abastecimento="72129")), nd=2)
    e10 = defaultdict(dict)
    for cat in ("2945", "2959"):
        for c, d in por_mun(es10, 96, esgot=cat).items():
            for a, v in d.items():
                e10[c][a] = e10[c].get(a, 0) + v
    esg = junta(razao(por_mun(es00, 96, esgot="92855"), por_mun(es00, 96, esgot="0")),
                razao(e10, por_mun(es10, 96, esgot="0")),
                razao(por_mun(es22, 381, esgot="46290"), por_mun(es22, 381, esgot="46292")))
    ind("esgoto_rede_pct", "Domicílios ligados à rede geral de esgoto ou pluvial", "servicos_publicos", "social",
        "% dos domicílios", fs, IBGE + "6805", "SIDRA 1437, 3216, 6805",
        "Domicílios com esgotamento por rede geral ou pluvial ÷ total; em 2022 inclui fossa ligada à rede.",
        limc + " Coleta não significa tratamento.", esg, nd=2)
    ind("esgoto_fossa_rudimentar_pct", "Domicílios com fossa rudimentar ou buraco", "servicos_publicos", "social",
        "% dos domicílios", f22, IBGE + "6805", "SIDRA 6805", "Categoria 'fossa rudimentar ou buraco' ÷ total (2022).",
        "Fotografia de 2022.", razao(por_mun(es22, 381, esgot="72113"), por_mun(es22, 381, esgot="46292")), nd=2)
    lixo = junta(razao(por_mun(lx00, 96, lixo="2520"), por_mun(lx00, 96, lixo="0")),
                 razao(por_mun(lx10, 96, lixo="2520"), por_mun(lx10, 96, lixo="0")),
                 razao(por_mun(lx22, 381, lixo="2520"), por_mun(lx22, 381, lixo="10972")))
    ind("lixo_coletado_pct", "Domicílios com lixo coletado", "servicos_publicos", "social", "% dos domicílios", fs,
        IBGE + "6892", "SIDRA 1439, 3217, 6892", "Domicílios com lixo coletado (direto ou por caçamba) ÷ total, por censo.",
        limc + " Não informa a destinação final do resíduo.", lixo, nd=2)

    al10 = tenta("3149 alfabetização 15+ (2010)", lambda: sidra(3149, "950,2376", {"1": "0"}, "2010")) or []
    al22 = tenta("9543 alfabetização 15+ (2022)",
                 lambda: sidra(9543, "2513", {"2": "6794", "86": "95251", "287": "100362"}, "2022")) or []
    alf = junta(razao(por_mun(al10, 2376), por_mun(al10, 950)), por_mun(al22, 2513))
    ind("alfabetizacao_15mais_pct", "Taxa de alfabetização das pessoas de 15 anos ou mais", "servicos_publicos", "social",
        "% das pessoas de 15+", "IBGE — Censos Demográficos 2010 e 2022", IBGE + "9543", "SIDRA 3149, 9543",
        "2010: alfabetizadas ÷ pessoas de 15+ (t. 3149, resultados preliminares do universo); 2022: taxa publicada (t. 9543).",
        "Dois pontos no tempo; 2010 vem dos resultados preliminares do universo.", alf, nd=2)


def sidra_comunidades():
    f = "IBGE — Censo Demográfico 2022"
    i = tenta("9718 pessoas indígenas (2022)",
              lambda: sidra(9718, "350", {"1714": "60024", "2661": "32776,12869"}, "2022")) or []
    q = tenta("9578 pessoas quilombolas (2022)", lambda: sidra(9578, "4709", {"2661": "32776,60027"}, "2022")) or []
    cr = tenta("9605 população por cor ou raça (2010, 2022)",
               lambda: sidra(9605, "93", {"86": "95251,2777,2779,2780"})) or []
    lim = "Autodeclaração no Censo 2022; sem recenseamento equivalente anterior (primeira vez que quilombolas são contados)."
    ind("pop_indigena", "Pessoas indígenas (cor ou raça indígena ou que se consideram indígenas)", "comunidades", "social",
        "pessoas", f, IBGE + "9718", "SIDRA 9718", "Variável 350, total do quesito de declaração e da localização do domicílio.",
        lim, por_mun(i, 350, localizacao="32776"), nd=0)
    ind("pop_indigena_em_ti", "Pessoas indígenas residentes em terras indígenas", "comunidades", "social", "pessoas", f,
        IBGE + "9718", "SIDRA 9718", "Variável 350, localização 'em terras indígenas'.", lim, por_mun(i, 350, localizacao="12869"), nd=0)
    ind("pop_quilombola", "Pessoas quilombolas", "comunidades", "social", "pessoas", f, IBGE + "9578", "SIDRA 9578",
        "Variável 4709, total da localização do domicílio.", lim, por_mun(q, 4709, localizacao="32776"), nd=0)
    ind("pop_quilombola_em_territorio", "Pessoas quilombolas residentes em territórios quilombolas", "comunidades", "social",
        "pessoas", f, IBGE + "9578", "SIDRA 9578", "Variável 4709, localização 'em territórios quilombolas'.", lim,
        por_mun(q, 4709, localizacao="60027"), nd=0)
    tot = por_mun(cr, 93, cor="95251")
    ind("pop_cor_indigena", "População de cor ou raça indígena (censos 2010 e 2022)", "comunidades", "social", "pessoas",
        "IBGE — Censos Demográficos 2010 e 2022", IBGE + "9605", "SIDRA 9605", "Variável 93, categoria 'Indígena' do quesito cor ou raça.",
        "Só o quesito cor ou raça (comparável entre censos); menor que o total de pessoas indígenas da t. 9718.",
        por_mun(cr, 93, cor="2780"), nd=0)
    pp = junta(por_mun(cr, 93, cor="2777"))
    for c, d in por_mun(cr, 93, cor="2779").items():
        for a, v in d.items():
            pp[c][a] = pp[c].get(a, 0) + v
    ind("pop_preta_parda_pct", "População preta ou parda", "comunidades", "social", "% da população",
        "IBGE — Censos Demográficos 2010 e 2022", IBGE + "9605", "SIDRA 9605", "(Preta + parda) ÷ população total × 100.",
        "Autodeclaração; parte da variação entre censos reflete mudança de autoidentificação.", razao(pp, tot), nd=2)
    lacuna("Comunidades tradicionais não captadas pelo Censo (ribeirinhos, pescadores artesanais, assentados etc.)",
           "O IBGE só identifica indígenas e quilombolas; outros povos e comunidades tradicionais não têm estatística municipal.",
           "Consultar INCRA (assentamentos e territórios quilombolas), FUNAI, Fundação Palmares e o levantamento de campo da tese.")


def sidra_agro():
    pam = tenta("5457 PAM cana-de-açúcar", lambda: sidra(5457, "8331,216,214,215", {"782": "40106"})) or []
    tot = tenta("5457 PAM total das lavouras", lambda: sidra(5457, "8331", {"782": "0"})) or []
    f = "IBGE — Produção Agrícola Municipal (PAM)"
    lim = "Estimativa por consulta a informantes locais (não é medição); a área é atribuída ao município da lavoura."
    plant = por_mun(pam, 8331)
    ind("pam_cana_area_plantada_ha", "Cana-de-açúcar — área plantada ou destinada à colheita", "uso_do_solo", "ambiental",
        "ha", f, IBGE + "5457", "SIDRA 5457", "Variável 8331, produto 40106 (cana-de-açúcar), série anual desde 1974.", lim, plant, nd=0)
    ind("pam_cana_area_colhida_ha", "Cana-de-açúcar — área colhida", "uso_do_solo", "ambiental", "ha", f, IBGE + "5457",
        "SIDRA 5457", "Variável 216, produto 40106.", lim, por_mun(pam, 216), nd=0)
    ind("pam_cana_quantidade_t", "Cana-de-açúcar — quantidade produzida", "economia", "economico", "t", f, IBGE + "5457",
        "SIDRA 5457", "Variável 214, produto 40106.", lim, por_mun(pam, 214), nd=0)
    ind("pam_cana_valor", "Cana-de-açúcar — valor da produção", "economia", "economico", "R$ mil correntes", f, IBGE + "5457",
        "SIDRA 5457", "Variável 215, produto 40106, a partir de 1994 (Real).",
        lim + " Preços correntes.", {c: {a: v for a, v in d.items() if a >= 1995} for c, d in por_mun(pam, 215).items()}, nd=0)
    lav = por_mun(tot, 8331)
    ind("pam_lavouras_area_total_ha", "Lavouras temporárias e permanentes — área plantada total", "uso_do_solo", "ambiental",
        "ha", f, IBGE + "5457", "SIDRA 5457", "Variável 8331, total dos produtos (categoria 0).", lim, lav, nd=0)
    ind("pam_cana_pct_lavouras", "Participação da cana na área de lavouras", "uso_do_solo", "ambiental",
        "% da área de lavouras", f, IBGE + "5457", "SIDRA 5457", "Área plantada de cana ÷ área plantada total das lavouras × 100.",
        lim, razao(plant, lav), nd=2)
    area = {c: (AREA.get(c) or AREA_KM2.get(c)) for c in CODES}
    ind("pam_cana_pct_municipio", "Área plantada de cana como parcela do território municipal", "uso_do_solo", "ambiental",
        "% da área do município", f, IBGE + "5457", "SIDRA 5457, 4714",
        "Área plantada de cana (ha) ÷ área territorial do município (km² × 100) × 100.", lim,
        {c: {a: v / area[c] for a, v in d.items()} for c, d in plant.items() if area.get(c)}, nd=2)

    pe = tenta("291 PEVS silvicultura (produtos)", lambda: sidra(291, "142,143", {"194": "3458,33253,3457,3456"})) or []
    ar = tenta("5930 PEVS área de silvicultura", lambda: sidra(5930, "6549", {"734": "0,39326,39327"})) or []
    f = "IBGE — Produção da Extração Vegetal e da Silvicultura (PEVS)"
    lim = "Estimativa por informantes; a madeira é registrada no município de corte, que varia com o ciclo de 6–7 anos do eucalipto."
    for cat, id_, nome in (("3458", "pevs_tora_celulose_m3", "Madeira em tora para papel e celulose — quantidade produzida"),
                           ("33253", "pevs_tora_celulose_eucalipto_m3", "Madeira em tora de eucalipto para papel e celulose — quantidade"),
                           ("3457", "pevs_tora_total_m3", "Madeira em tora (todas as finalidades) — quantidade produzida"),
                           ("3456", "pevs_lenha_m3", "Lenha da silvicultura — quantidade produzida")):
        ind(id_, nome, "economia", "economico", "m³", f, IBGE + "291", "SIDRA 291",
            f"Variável 142, produto {cat}, série anual desde 1986.", lim, por_mun(pe, 142, produto=cat), nd=0)
    ind("pevs_tora_celulose_valor", "Madeira em tora para papel e celulose — valor da produção", "economia", "economico",
        "R$ mil correntes", f, IBGE + "291", "SIDRA 291", "Variável 143, produto 3458, a partir de 1995 (Real).",
        lim + " Preços correntes.", {c: {a: v for a, v in d.items() if a >= 1995} for c, d in por_mun(pe, 143, produto="3458").items()}, nd=0)
    for cat, id_, nome in (("0", "pevs_silvicultura_area_ha", "Silvicultura — área total dos efetivos em 31/12"),
                           ("39326", "pevs_eucalipto_area_ha", "Eucalipto — área dos efetivos da silvicultura em 31/12"),
                           ("39327", "pevs_pinus_area_ha", "Pinus — área dos efetivos da silvicultura em 31/12")):
        ind(id_, nome, "uso_do_solo", "ambiental", "ha", f, IBGE + "5930", "SIDRA 5930",
            f"Variável 6549, espécie {cat}, série anual desde 2013.", lim + " Série curta (2013+).", por_mun(ar, 6549, especie=cat), nd=0)
    euc = por_mun(ar, 6549, especie="39326")
    ind("pevs_eucalipto_pct_municipio", "Área de eucalipto como parcela do território municipal", "uso_do_solo", "ambiental",
        "% da área do município", f, IBGE + "5930", "SIDRA 5930, 4714", "Área de eucalipto (ha) ÷ área territorial (km² × 100) × 100.",
        lim, {c: {a: v / area[c] for a, v in d.items()} for c, d in euc.items() if area.get(c)}, nd=2)
    bov = tenta("3939 PPM rebanho bovino", lambda: sidra(3939, "105", {"79": "2670"})) or []
    ind("ppm_bovinos", "Efetivo do rebanho bovino", "uso_do_solo", "ambiental", "cabeças",
        "IBGE — Pesquisa da Pecuária Municipal (PPM)", IBGE + "3939", "SIDRA 3939", "Variável 105, tipo de rebanho 2670 (bovino), desde 1974.",
        "Estimativa por informantes, em 31/12 de cada ano.", por_mun(bov, 105), nd=0)


# --------------------------------------------------------------------------
# 8. DATASUS — contagens agregadas a partir dos microdados (nunca registros)
# --------------------------------------------------------------------------
def _abre(z: zipfile.ZipFile, membro: str):
    return gzip.open(z.open(membro), "rt", encoding="utf-8", errors="replace", newline="")


def _cabecalho(z: zipfile.ZipFile, membro: str) -> list[str]:
    with _abre(z, membro) as g:
        return [c.strip().upper() for c in next(csv.reader([g.readline()], delimiter=";"))]


def _linhas_mun(z: zipfile.ZipFile, membro: str, colunas: list[str], cab: list[str] | None = None):
    """Itera só as linhas que citam algum município da lista; devolve dict das colunas pedidas.

    O filtro por expressão regular evita decodificar o CSV inteiro; a confirmação é feita na coluna.
    `cab` força um leiaute quando o arquivo veio sem linha de cabeçalho (a 1ª linha passa a ser dado).
    """
    pat = re.compile("|".join(sorted(SET6)))
    with _abre(z, membro) as g:
        if cab is None:
            cab = [c.strip().upper() for c in next(csv.reader([g.readline()], delimiter=";"))]
        idx = {c: cab.index(c) for c in colunas if c in cab}
        if colunas[0] not in idx:
            raise KeyError(f"{membro}: coluna {colunas[0]} ausente")
        for linha in g:
            if not pat.search(linha):
                continue
            try:
                row = next(csv.reader([linha], delimiter=";"))
            except Exception:
                continue
            if len(row) < len(cab):
                continue
            yield {c: row[i] for c, i in idx.items()}


def _extrai_saude() -> dict:
    z = zipfile.ZipFile(ZIP_SAUDE)
    nomes = [n for n in z.namelist() if n.endswith(".csv.gz")]
    ufs = sorted({c[:2] for c in CODES})
    SIG = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI",
           "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
           "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}
    siglas = [SIG[u] for u in ufs]
    out: dict = {"cnes": {}, "sih": {}, "sih_meses": {}, "sim": {}, "sinan": {}, "ref_cnes": {}, "linhas": {}}

    def mun6(v: str) -> str | None:
        v = (v or "").strip()[:6]
        return DE6.get(v)

    def competencias(grupo: str, uf: str) -> dict:
        """{ano: (mes, membro)} — dezembro de cada ano ou o último mês disponível."""
        d: dict = {}
        for n in nomes:
            m = re.search(rf"/{grupo}{uf}(\d\d)(\d\d)\.csv\.gz$", n)
            if m:
                a, mes = 2000 + int(m.group(1)), int(m.group(2))
                if a not in d or mes > d[a][0]:
                    d[a] = (mes, n)
        return d

    # CNES: estoque na competência de referência (dezembro ou último mês do ano)
    for uf in siglas:
        for a, (mes, n) in sorted(competencias("ST", uf).items()):
            out["ref_cnes"].setdefault("ST", {})[str(a)] = mes
            for r in _linhas_mun(z, n, ["CODUFMUN", "TP_UNID", "VINC_SUS"]):
                c = mun6(r["CODUFMUN"])
                if not c:
                    continue
                d = out["cnes"].setdefault(c, {}).setdefault(str(a), Counter())
                d["estab"] += 1
                tp = r.get("TP_UNID", "").strip().zfill(2)
                d["ubs"] += tp in ("01", "02")
                d["hosp"] += tp in ("05", "07")
        for a, (mes, n) in sorted(competencias("LT", uf).items()):
            for r in _linhas_mun(z, n, ["CODUFMUN", "QT_EXIST", "QT_SUS"]):
                c = mun6(r["CODUFMUN"])
                if not c:
                    continue
                d = out["cnes"].setdefault(c, {}).setdefault(str(a), Counter())
                d["leitos"] += int(num(r["QT_EXIST"]) or 0)
                d["leitos_sus"] += int(num(r["QT_SUS"]) or 0)
        for a, (mes, n) in sorted(competencias("PF", uf).items()):
            prof, med, enf = defaultdict(set), defaultdict(set), defaultdict(set)
            for r in _linhas_mun(z, n, ["CODUFMUN", "CNS_PROF", "CPF_PROF", "CBO"]):
                c = mun6(r["CODUFMUN"])
                if not c:
                    continue
                # identificador usado só em memória para contar pessoas distintas; nunca é gravado
                pid = hash(r.get("CNS_PROF") or r.get("CPF_PROF"))
                prof[c].add(pid)
                cbo = r.get("CBO", "")
                if cbo.startswith(("225", "2231")):
                    med[c].add(pid)
                elif cbo.startswith("2235"):
                    enf[c].add(pid)
            for c in prof:
                d = out["cnes"].setdefault(c, {}).setdefault(str(a), Counter())
                d["prof"], d["medicos"], d["enfermeiros"] = len(prof[c]), len(med[c]), len(enf[c])
            log(f"     CNES-PF {uf} {a}/{mes:02d} ok")
        # SIH: internações por município de residência
        for n in sorted(x for x in nomes if re.search(rf"/RD{uf}\d{{4}}\.csv\.gz$", x)):
            m = re.search(r"(\d\d)(\d\d)\.csv\.gz$", n)
            a, mes = 2000 + int(m.group(1)), int(m.group(2))
            out["sih_meses"].setdefault(str(a), [])
            if mes not in out["sih_meses"][str(a)]:
                out["sih_meses"][str(a)].append(mes)
            for r in _linhas_mun(z, n, ["MUNIC_RES", "DIAG_PRINC", "MORTE"]):
                c = mun6(r["MUNIC_RES"])
                if not c:
                    continue
                d = out["sih"].setdefault(c, {}).setdefault(str(a), Counter())
                d["int"] += 1
                d["resp"] += r["DIAG_PRINC"].strip().upper().startswith("J")
        log(f"     SIH {uf} ok")
    # SIM: óbitos por município de residência
    sim = sorted(x for x in nomes if "/SIM/" in x)
    cabs = {n: _cabecalho(z, n) for n in sim}
    validos = {n: c for n, c in cabs.items() if "CODMUNRES" in c and "CAUSABAS" in c}
    cid = re.compile(r"^[A-Z]\d{2}[0-9A-Z]?$")
    out["sim_avisos"] = []
    for n in sim:
        a = int(re.search(r"(\d{4})\.csv\.gz$", n).group(1))
        cab = None
        if n not in validos:
            # arquivo sem linha de cabeçalho: usa o leiaute do ano mais próximo com o mesmo número de colunas
            cand = sorted((abs(int(re.search(r"(\d{4})\.csv", m).group(1)) - a), m) for m, c in validos.items()
                          if len(c) == len(cabs[n]))
            if not cand:
                out["sim_avisos"].append(f"{a}: arquivo sem cabeçalho e sem leiaute equivalente; ano descartado")
                continue
            cab = validos[cand[0][1]]
        k, ok_cid, parcial = 0, 0, {}
        for r in _linhas_mun(z, n, ["CODMUNRES", "CAUSABAS"], cab):
            c = mun6(r["CODMUNRES"])
            if not c:
                continue
            cb = r.get("CAUSABAS", "").strip().upper()
            ok_cid += bool(cid.match(cb))
            d = parcial.setdefault(c, Counter())
            d["obitos"] += 1
            d["resp"] += cb.startswith("J")
            d["circ"] += cb.startswith("I")
            d["neo"] += cb.startswith(("C", "D0", "D1", "D2", "D3", "D4"))
            k += 1
        if cab is not None and (k == 0 or ok_cid / k < 0.98):
            out["sim_avisos"].append(f"{a}: arquivo sem cabeçalho e leiaute inferido não validou (causa básica fora do padrão CID); ano descartado")
            continue
        if cab is not None:
            out["sim_avisos"].append(f"{a}: arquivo sem cabeçalho; colunas atribuídas pelo leiaute de "
                                     f"{re.search(r'(\d{4})\.csv', cand[0][1]).group(1)} e validadas pelo padrão CID ({100 * ok_cid / k:.1f}%)")
        for c, cnt in parcial.items():
            out["sim"].setdefault(c, {})[str(a)] = cnt
        log(f"     SIM {a} ok ({k} óbitos nos municípios da lista{'; leiaute inferido' if cab is not None else ''})")
    # SINAN: acidentes de trabalho e intoxicações exógenas por município de residência
    for grupo, cols in (("ACGR", ["ID_MN_RESI", "NU_ANO"]), ("IEXO", ["ID_MN_RESI", "NU_ANO", "AGENTE_TOX"])):
        for n in sorted(x for x in nomes if f"/SINAN_{grupo}/" in x):
            a = 2000 + int(re.search(r"(\d\d)\.csv\.gz$", n).group(1))
            for r in _linhas_mun(z, n, cols):
                c = mun6(r["ID_MN_RESI"])
                if not c:
                    continue
                d = out["sinan"].setdefault(c, {}).setdefault(str(a), Counter())
                d[grupo] += 1
                if grupo == "IEXO":
                    d["IEXO_agrotoxico"] += r.get("AGENTE_TOX", "").strip().zfill(2) in ("02", "03", "04")
        log(f"     SINAN {grupo} ok")
    # linhas por arquivo (manifest) para avaliar completude de anos recentes
    try:
        with z.open("manifest.csv") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"), delimiter=";"):
                if r["source"] in ("SIM", "SINAN_ACGR", "SINAN_IEXO") and r.get("rows", "").isdigit():
                    out["linhas"].setdefault(r["source"], {})[r["year"]] = int(r["rows"])
    except Exception:
        pass
    return json.loads(json.dumps(out))


def datasus():
    if not ZIP_SAUDE.exists():
        raise FileNotFoundError(ZIP_SAUDE)
    d = cache_local("datasus", [ZIP_SAUDE], _extrai_saude)
    url = "https://datasus.saude.gov.br/transferencia-de-arquivos/"
    priv = " Apenas contagens agregadas por município e ano; nenhum registro individual é exportado."

    def s(bloco: str, campo: str, anos_ok=None) -> dict:
        return {c: {int(a): v.get(campo, 0) for a, v in dd.items() if anos_ok is None or int(a) in anos_ok}
                for c, dd in d[bloco].items()}

    ref = d.get("ref_cnes", {}).get("ST", {})
    reftxt = "competência de dezembro (ou último mês disponível: " + ", ".join(f"{a}/{int(m):02d}" for a, m in sorted(ref.items()) if int(m) != 12) + ")"
    f = "DATASUS — Cadastro Nacional de Estabelecimentos de Saúde (CNES), microdados"
    lim = "Série curta (2020+); cadastro administrativo sujeito a atraso de atualização; inclui consultórios isolados e serviços privados." + priv
    for campo, id_, nome, un in (("estab", "cnes_estabelecimentos", "Estabelecimentos de saúde cadastrados", "estabelecimentos"),
                                 ("ubs", "cnes_ubs", "Postos e centros de saúde/unidades básicas (tipos 01 e 02)", "estabelecimentos"),
                                 ("hosp", "cnes_hospitais", "Hospitais gerais e especializados (tipos 05 e 07)", "estabelecimentos"),
                                 ("leitos", "cnes_leitos", "Leitos de internação existentes", "leitos"),
                                 ("leitos_sus", "cnes_leitos_sus", "Leitos de internação SUS", "leitos"),
                                 ("prof", "cnes_profissionais", "Profissionais de saúde (pessoas distintas com vínculo)", "pessoas"),
                                 ("medicos", "cnes_medicos", "Médicos (pessoas distintas, CBO 225 e 2231)", "pessoas"),
                                 ("enfermeiros", "cnes_enfermeiros", "Enfermeiros (pessoas distintas, CBO 2235)", "pessoas")):
        ind(id_, nome, "saude", "social", un, f, url, "CNES ST/LT/PF",
            f"Contagem no município do estabelecimento na {reftxt}.", lim, s("cnes", campo), arquivo=ZIP_SAUDE, nd=0)
    for campo, id_, nome in (("leitos", "cnes_leitos_por_mil", "Leitos de internação por mil habitantes"),
                             ("medicos", "cnes_medicos_por_mil", "Médicos por mil habitantes")):
        ind(id_, nome, "saude", "social", "por 1.000 hab.", "DATASUS — CNES e IBGE — população", url, "CNES LT/PF; SIDRA 6579, 9923",
            "Contagem do CNES ÷ população do mesmo ano × 1.000.",
            "Sem valor nos anos sem população publicada (2023); médico é contado onde atende, não onde mora." + priv,
            {c: {a: 1000 * v / POP[c][a] for a, v in dd.items() if POP.get(c, {}).get(a)} for c, dd in s("cnes", campo).items()},
            arquivo=ZIP_SAUDE, nd=2)
    # SIH: média mensal, porque faltam meses no pacote
    meses = {int(a): sorted(m) for a, m in d["sih_meses"].items()}
    f = "DATASUS — Sistema de Informações Hospitalares do SUS (SIH/SUS), AIH reduzida, microdados"
    lim = ("Só internações pagas pelo SUS; o pacote local não tem todos os meses (ver meses_disponiveis), por isso o valor é média mensal."
           + priv)
    for campo, id_, nome in (("int", "sih_internacoes_mes", "Internações hospitalares SUS de residentes — média mensal"),
                             ("resp", "sih_internacoes_respiratorias_mes", "Internações SUS por doenças do aparelho respiratório (CID-10 J00–J99) — média mensal")):
        ind(id_, nome, "saude" if campo == "int" else "qualidade_ar", "social", "internações/mês", f, url, "SIH-RD",
            "AIH por município de residência no ano de competência ÷ número de meses disponíveis no pacote.", lim,
            {c: {int(a): v.get(campo, 0) / len(meses[int(a)]) for a, v in dd.items() if meses.get(int(a))} for c, dd in d["sih"].items()},
            arquivo=ZIP_SAUDE, nd=2, meses_disponiveis={str(a): m for a, m in sorted(meses.items())})
    ind("sih_respiratorias_pct", "Participação das doenças respiratórias nas internações SUS", "qualidade_ar", "social",
        "% das internações", f, url, "SIH-RD", "Internações com diagnóstico principal J00–J99 ÷ total de internações de residentes × 100.",
        "Proxy de saúde respiratória, não medição de qualidade do ar; 2020–2021 distorcidos pela covid-19 (classificada fora do capítulo J)." + priv,
        {c: {int(a): 100 * v.get("resp", 0) / v["int"] for a, v in dd.items() if v.get("int")} for c, dd in d["sih"].items()},
        arquivo=ZIP_SAUDE, nd=2)
    # SIM e SINAN: descarta anos claramente incompletos (menos de 85% das linhas da média dos anos anteriores)
    def completos(fonte: str) -> set:
        ln = {int(a): n for a, n in d.get("linhas", {}).get(fonte, {}).items()}
        if not ln:
            return set()
        ok = set()
        for a in sorted(ln):
            ant = [ln[x] for x in ln if x < a]
            if fonte == "SIM" and ant and ln[a] < 0.85 * (sum(ant) / len(ant)):
                continue
            ok.add(a)
        return ok

    ok = completos("SIM")
    parc = sorted({int(a) for dd in d["sim"].values() for a in dd} - ok)
    f = "DATASUS — Sistema de Informações sobre Mortalidade (SIM), declarações de óbito, microdados"
    for av in d.get("sim_avisos", []):
        lacuna("DATASUS/SIM — arquivo do pacote sem linha de cabeçalho", av,
               "Baixar de novo o DO do ano no DATASUS (o conversor local gravou o primeiro registro como cabeçalho).", "inconsistencia")
    lim = (f"Série curta (2020+), marcada pela covid-19 em 2020–2021; anos descartados por estarem incompletos no pacote: {parc or 'nenhum'}; "
           f"{'arquivos sem cabeçalho lidos por leiaute inferido (ver lacunas); ' if d.get('sim_avisos') else ''}"
           "em municípios pequenos a contagem anual oscila muito." + priv)
    for campo, id_, nome, vec in (("obitos", "sim_obitos", "Óbitos de residentes (todas as causas)", "saude"),
                                  ("resp", "sim_obitos_respiratorias", "Óbitos por doenças do aparelho respiratório (CID-10 J)", "qualidade_ar"),
                                  ("circ", "sim_obitos_circulatorias", "Óbitos por doenças do aparelho circulatório (CID-10 I)", "saude"),
                                  ("neo", "sim_obitos_neoplasias", "Óbitos por neoplasias (CID-10 C00–D48)", "saude")):
        ind(id_, nome, vec, "social", "óbitos/ano", f, url, "SIM-DO",
            "Contagem de declarações de óbito por município de residência e capítulo da causa básica.", lim,
            s("sim", campo, ok), arquivo=ZIP_SAUDE, nd=0)
    ob = s("sim", "obitos", ok)
    ind("sim_mortalidade_bruta", "Taxa bruta de mortalidade", "saude", "social", "óbitos por 1.000 hab.",
        "DATASUS — SIM e IBGE — população", url, "SIM-DO; SIDRA 6579, 9923", "Óbitos de residentes ÷ população do mesmo ano × 1.000.",
        "Taxa bruta, não padronizada por idade; sem valor nos anos sem população publicada." + priv,
        {c: {a: 1000 * v / POP[c][a] for a, v in dd.items() if POP.get(c, {}).get(a)} for c, dd in ob.items()},
        arquivo=ZIP_SAUDE, nd=2)
    f = "DATASUS — Sistema de Informação de Agravos de Notificação (SINAN), microdados"
    lim = "Notificação compulsória com forte subnotificação e melhora de registro ao longo do tempo; o último ano do pacote é parcial." + priv
    ult = max((int(a) for dd in d["sinan"].values() for a in dd), default=None)
    anos_sinan = {int(a) for dd in d["sinan"].values() for a in dd} - {ult}  # último ano do pacote é parcial
    lim = lim.replace("o último ano do pacote é parcial", f"o último ano do pacote ({ult}) é parcial e foi descartado")
    nac = {g: {int(a): n for a, n in d.get("linhas", {}).get(f"SINAN_{g}", {}).items() if int(a) in anos_sinan} for g in ("ACGR", "IEXO")}
    for campo, id_, nome, vec in (("ACGR", "sinan_acidentes_trabalho", "Acidentes de trabalho notificados (residentes)", "emprego_renda"),
                                  ("IEXO", "sinan_intoxicacoes_exogenas", "Intoxicações exógenas notificadas (residentes)", "saude"),
                                  ("IEXO_agrotoxico", "sinan_intoxicacoes_agrotoxicos", "Intoxicações por agrotóxicos notificadas (agentes 02–04)", "saude")):
        ind(id_, nome, vec, "social", "notificações/ano", f, url, f"SINAN {campo[:4]}",
            "Contagem de notificações por município de residência e ano do arquivo.",
            lim + (f" No Brasil as notificações desse agravo passaram de {nac[campo[:4]][min(nac[campo[:4]])]:,} para "
                   f"{nac[campo[:4]][max(nac[campo[:4]])]:,} no período: parte da alta é registro, não ocorrência.".replace(",", ".")
                   if nac.get(campo[:4]) else ""),
            s("sinan", campo, anos_sinan), arquivo=ZIP_SAUDE, nd=0, notificacoes_brasil=nac.get(campo[:4]))
    lacuna("DATASUS — séries de saúde anteriores a 2020",
           "O pacote local de microdados cobre apenas 2020–2026 e o SIH não tem todos os meses; não há série longa de morbidade.",
           "Tabular no TabNet/DATASUS (SIH desde 2008, SIM desde 1996) por município de residência ou ampliar o download dos microdados.")


# --------------------------------------------------------------------------
# 9. Conferências entre fontes (inconsistências)
# --------------------------------------------------------------------------
def conferencias():
    def difs(titulo, pares, tol, como):
        """pares: [(rotulo, a, b)] -> registra os que diferem mais que tol (fração)."""
        ruins = [(r, a, b) for r, a, b in pares if a and b and abs(a - b) / max(abs(b), 1e-9) > tol]
        if ruins:
            ex = "; ".join(f"{r}: {a:,.0f} × {b:,.0f} ({100 * (a - b) / b:+.0f}%)" for r, a, b in ruins[:6]).replace(",", ".")
            lacuna(titulo, f"{len(ruins)} de {len(pares)} comparações diferem mais de {tol:.0%}. {ex}", como, "inconsistencia")
        return ruins

    # (a) MapBiomas Col. 11 × PAM (cana) e × PEVS (silvicultura), último ano comum, municípios de foco
    for id_mb, id_ibge, nome in (("mb_cana_ha", "pam_cana_area_plantada_ha", "cana-de-açúcar: MapBiomas Col. 11 × PAM/IBGE"),
                                 ("mb_silvicultura_ha", "pevs_silvicultura_area_ha", "silvicultura: MapBiomas Col. 11 × PEVS/IBGE")):
        a, b = get(id_mb), get(id_ibge)
        if not a or not b:
            continue
        pares = []
        for c in CODES:
            da, db = dict(map(tuple, a["series"].get(c, []))), dict(map(tuple, b["series"].get(c, [])))
            comuns = sorted(set(da) & set(db))
            if comuns:
                pares.append((f"{NOME[c]} {comuns[-1]}", da[comuns[-1]], db[comuns[-1]]))
                if c in FOCO and len(comuns) > 1:
                    pares.append((f"{NOME[c]} {comuns[0]}", da[comuns[0]], db[comuns[0]]))
        pares.sort(key=lambda p: (0 if any(NOME[c] in p[0] for c in FOCO) else 1))
        difs(f"Área de {nome}", pares, 0.25,
             "Tratar MapBiomas (sensoriamento remoto, área física) e IBGE (informantes, área colhida/efetivo) como medidas distintas; não misturar na mesma série.")
    # (b) área urbanizada: Col. 11 (classe 24) × módulo de risco climático
    a, b = get("mb_area_urbanizada_ha"), get("mbr_area_urbanizada_ha")
    if a and b:
        pares = []
        for c in FOCO:
            da, db = dict(map(tuple, a["series"].get(c, []))), dict(map(tuple, b["series"].get(c, [])))
            for ano in sorted(set(da) & set(db))[-1:]:
                pares.append((f"{NOME[c]} {ano}", da[ano], db[ano]))
        difs("Área urbanizada: MapBiomas Col. 11 (classe 24) × módulo Risco Climático", pares, 0.10,
             "Usar a Col. 11 como estatística oficial de área urbanizada; o módulo de risco usa máscara urbana própria.")
    # (c) bancos do pesquisador × esta extração
    def banco(nome_arq):
        p = PASTA_A / nome_arq
        if not p.exists():
            return []
        with open(p, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    sede_nome = NOME.get(SEDE, "")
    bs = [r for r in banco("banco_socioeconomico_lencois.csv") if r.get("nivel_territorial") == "Município"
          and sede_nome and r.get("territorio", "").startswith(sede_nome)]
    for indicador, id_ in (("PIB a preços correntes", "pib"), ("VAB da Indústria", "vab_industria")):
        i = get(id_)
        if not i:
            continue
        d = dict(map(tuple, i["series"].get(SEDE, [])))
        pares = [(f"{indicador} {r['ano']}", num(r["valor"]), d.get(int(r["ano"]))) for r in bs
                 if r["indicador"] == indicador and r["ano"].isdigit() and r.get("tabela_origem") == "5938"
                 and (r.get("unidade", "").startswith("Produto Interno") or r.get("unidade", "").startswith("Valor adicionado bruto a preços correntes da ind")
                      or r.get("unidade", "") in ("Mil Reais",))]
        pares = [p for p in pares if p[2]]
        if pares and not difs(f"{indicador} de {sede_nome}: banco_socioeconomico_lencois.csv × SIDRA 5938 (hoje)", pares, 0.005,
                              "O IBGE revisa a série do PIB municipal a cada divulgação; atualizar o banco local com esta extração."):
            log(f"   conferido: {indicador} do banco local = SIDRA em {len(pares)} anos")
    bp = [r for r in banco("serie_populacao_1970_2022.csv") if r.get("nivel_territorial") == "Município"]
    i = get("pop_residente")
    if bp and i:
        d = dict(map(tuple, i["series"].get(SEDE, [])))
        pares = [(f"população {r['ano']}", num(r["valor"]), d.get(int(r["ano"]))) for r in bp if r["ano"].isdigit()]
        pares = [p for p in pares if p[2]]
        vistos = Counter(r["ano"] for r in bp)
        dup = [a for a, n in vistos.items() if n > 1]
        if dup:
            lacuna("serie_populacao_1970_2022.csv — anos repetidos",
                   f"O banco local traz mais de uma linha para {', '.join(sorted(dup))} (tabelas SIDRA diferentes para o mesmo censo).",
                   "Usar o indicador pop_residente deste arquivo, que tem um valor por ano.", "inconsistencia")
        if pares and not difs(f"População de {sede_nome}: serie_populacao_1970_2022.csv × SIDRA (hoje)", pares, 0.005,
                              "Conferir a variável usada na tabela 6579 (estimativa) × censo."):
            log(f"   conferido: população do banco local = SIDRA em {len(pares)} pontos")
    bc = banco("banco_ambiental_clima.csv")
    i = get("hw_chuva_anual_mm")
    if bc and i:
        pares, extras = [], Counter()
        for r in bc:
            m = re.search(r"C[óo]d:\s*(\d+)", r.get("fonte", ""))
            if not m or not r["ano"].isdigit():
                continue
            d = dict(map(tuple, i["series"].get(m.group(1), [])))
            if int(r["ano"]) in d:
                pares.append((f"est. {m.group(1)} {r['ano']}", num(r["valor"]), d[int(r["ano"])]))
            else:
                extras[m.group(1)] += 1
        ruins = difs("Chuva anual: banco_ambiental_clima.csv × recálculo a partir dos CSV do HidroWeb", pares, 0.02,
                     "O script processar_hidroweb.py soma todas as linhas do mês (bruto + consistido), duplicando meses com os dois níveis; "
                     "usar a série hw_chuva_anual_mm, que escolhe um nível por mês.")
        if extras:
            lacuna("banco_ambiental_clima.csv — anos incompletos tratados como total anual",
                   "O banco local traz totais para anos com menos de 12 meses de dados (ex.: primeiros/últimos anos de cada estação); "
                   + ", ".join(f"estação {k}: {v} anos" for k, v in sorted(extras.items())) + " foram descartados aqui.",
                   "Usar hw_chuva_anual_mm (só anos completos) ou preencher falhas com estação vizinha/CHIRPS.", "inconsistencia")


# --------------------------------------------------------------------------
# 10. Lacunas estruturais (o que nenhuma fonte disponível cobre)
# --------------------------------------------------------------------------
def lacunas_estruturais():
    """Componentes de AIC que nenhuma fonte usada aqui cobre; texto independente da unidade."""
    vecs = Counter(i["vec"] for i in INDICADORES if not i["id"].startswith("ab_"))
    lacuna("Qualidade do ar — séries de concentração (MP10, MP2,5, SO2, NOx, compostos reduzidos de enxofre/odor)",
           f"Nenhuma fonte local ou do IBGE traz medições; há apenas {vecs.get('qualidade_ar', 0)} indicadores indiretos de saúde respiratória (SIH/SIM).",
           "Rede de monitoramento do órgão ambiental estadual (em SP: CETESB/QUALAR), automonitoramento exigido no licenciamento da unidade e inventário de emissões.")
    lacuna("Água subterrânea — níveis, vazões outorgadas e qualidade dos aquíferos",
           "Não há série municipal nas fontes; só o percentual de domicílios sem rede geral de água (Censo 2022).",
           "Cadastro de outorgas e poços do órgão gestor estadual (em SP: SP Águas/DAEE), rede de qualidade das águas subterrâneas (em SP: CETESB) e SIAGAS/SGB.")
    lacuna("Água superficial — vazões, captações outorgadas e qualidade em série recente",
           "As fontes locais só trazem chuva por estação e uma estação antiga de qualidade; não há vazão nem captação/lançamento da unidade.",
           "Séries de vazão do HidroWeb/SNIRH, outorgas (ANA e órgão estadual) e rede de qualidade do órgão ambiental estadual (em SP: CETESB/Infoáguas, IQA e IVA).")
    lacuna("Malha viária — fluxo de veículos pesados, sinistros e frota",
           "IBGE/SIDRA não publica frota nem tráfego; o AdaptaBrasil rodoviário é por trecho, sem chave municipal.",
           "SENATRAN (frota municipal anual), DNIT e órgão rodoviário estadual/concessionárias (VDM por trecho), base estadual de sinistros (em SP: Infosiga) e contagens do EIA/RIMA.")
    lacuna("Patrimônio cultural e arqueológico", "Sem estatística municipal em série nas fontes consultadas.",
           "IPHAN (CNSA/SICG), órgão estadual de patrimônio e levantamentos do licenciamento.")
    lacuna("Habitação — aluguel, déficit habitacional e domicílios vagos",
           "O Censo dá o estoque de domicílios (2000, 2010, 2022), não preço nem déficit; não há série anual municipal.",
           "Fundação João Pinheiro (déficit habitacional), CadÚnico e levantamento local de preços de aluguel antes/depois de obras de expansão.")
    lacuna("Emprego formal por setor (CNAE) e sazonalidade de obras",
           "O CEMPRE dá o total anual por município; o detalhe por atividade em nível municipal é sujeito a sigilo estatístico.",
           "RAIS e Novo CAGED (MTE/PDET) por município, subclasse CNAE e mês.")


# --------------------------------------------------------------------------
# Execução
# --------------------------------------------------------------------------
def resumo(caminho: Path):
    d = json.load(open(caminho, encoding="utf-8"))  # validação: o arquivo precisa reabrir como JSON
    inds = d["indicadores"]
    log("\n" + "=" * 78)
    log(f"{caminho}  —  {caminho.stat().st_size / 1e6:.2f} MB, {len(inds)} indicadores, {len(d['lacunas'])} lacunas/inconsistências")
    log("\nIndicadores por vec:")
    for k, n in sorted(Counter(i["vec"] for i in inds).items(), key=lambda x: -x[1]):
        log(f"  {k:20s} {n}")
    log("\nIndicadores por fonte (órgão):")
    for k, n in sorted(Counter(i["fonte"].split(" — ")[0] for i in inds).items(), key=lambda x: -x[1]):
        log(f"  {k:20s} {n}")
    log("\nIndicadores por dimensão:", dict(Counter(i["dimensao"] for i in inds)))
    byid = {i["id"]: i for i in inds}
    log("\nTrajetória do uso da terra (MapBiomas Col. 11) nos municípios de foco:")
    for c in FOCO:
        log(f"  {NOME[c]} ({c})")
        for k, rot in (("vegetacao_nativa", "vegetação nativa"), ("silvicultura", "silvicultura"),
                       ("cana", "cana-de-açúcar"), ("area_urbanizada", "área urbanizada")):
            ha, pc = byid.get(f"mb_{k}_ha"), byid.get(f"mb_{k}_pct")
            if not ha or c not in ha["series"]:
                log(f"    {rot:18s} sem dado")
                continue
            dh, dp = dict(map(tuple, ha["series"][c])), dict(map(tuple, pc["series"][c]))
            ult = max(dh)
            log(f"    {rot:18s} " + " | ".join(f"{a}: {dh.get(a, 0):>9,.0f} ha ({dp.get(a, 0):5.1f}%)".replace(",", ".")
                                              for a in (1985, 2000, ult)))


def main():
    log(f"Unidade: {F['id']} — {len(CODES)} municípios; foco do resumo: {', '.join(NOME[c] for c in FOCO)}")
    etapa("MapBiomas Col. 11 — cobertura e uso da terra", mapbiomas_cobertura)
    etapa("MapBiomas Col. 11 — irrigação", mapbiomas_irrigacao)
    etapa("MapBiomas — risco climático urbano, chuva persistente e ISH", mapbiomas_clima)
    etapa("AdaptaBrasil MCTI", adaptabrasil)
    etapa("ANA — ISH/PNSH", ana_ish)
    etapa("HidroWeb — chuva e qualidade da água", hidroweb)
    etapa("SNIS — água e esgoto", snis)
    etapa("SIDRA — demografia", sidra_demografia)
    etapa("SIDRA — economia (PIB e VAB)", sidra_economia)
    etapa("SIDRA — emprego e renda", sidra_emprego)
    etapa("SIDRA — habitação e serviços públicos", sidra_habitacao)
    etapa("SIDRA — comunidades tradicionais", sidra_comunidades)
    etapa("SIDRA — agropecuária e silvicultura", sidra_agro)
    etapa("DATASUS — contagens agregadas", datasus)
    etapa("Conferências entre fontes", conferencias)
    lacunas_estruturais()

    saida = {
        "gerado_em": HOJE,
        "municipios": [{"codigo_ibge": c, "nome": NOME[c]} for c in CODES],
        "indicadores": INDICADORES,
        "lacunas": LACUNAS,
    }
    caminho = OUT / "indicadores.json"
    caminho.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")))
    register(F, "indicadores", {
        "arquivo": "indicadores.json", "n_feicoes": len(INDICADORES),
        "fonte": "MapBiomas Col. 11, AdaptaBrasil/MCTI, IBGE/SIDRA, ANA (HidroWeb, PNSH), SNIS, DATASUS",
        "descricao": "Séries municipais em formato longo (indicadores ambientais, sociais, econômicos e climáticos) para a AIC.",
        "n_lacunas": len(LACUNAS), "script": "pipeline/s04_indicadores.py",
    })
    resumo(caminho)


if __name__ == "__main__":
    main()
