"""s08 — Saneamento básico, resíduos sólidos e projeções de população em série histórica.

Completa o "filme" do diagnóstico de AIC para todos os municípios de
municipios.json (saída do s01) com três blocos de dados secundários:

  san_      água e esgoto      SNIS Série Histórica 1995–2022 (base municipal consolidada),
                               SINISA ano-base 2023, ICTEM/CETESB 2008–2024 (DataGEO),
                               ANA Atlas Esgotos (situação 2013 e ETEs 2020)
  res_      resíduos e aterros IQR/CETESB 1997–2025 e IQT 2019–2025 (DataGEO),
                               SNIS Resíduos 2002–2022 (indicadores e fluxo de resíduos),
                               SINISA Resíduos 2023 (rotas, destino e unidades com coordenada)
  popproj_  população          Fundação SEADE: projeção quinquenal 2000–2050 por idade e
                               estimativa anual 2000–2026

Saídas em public/data/<unidade>/:
  indicadores_saneamento.json  (mesmo esquema de indicadores.json)
  saneamento_cadastro.json     (atributos de texto por município e ano)
  aterros_etes.geojson         (ETEs, aterros e transbordos com coordenada oficial)

Regras: nenhum código de município é fixo (a lista vem do JSON da unidade); nada é
inventado nem interpolado — ano sem dado fica ausente e o que falha vai para `lacunas`.
Todo acesso à rede passa por curl (common.fetch) com cache em disco.

Uso (a partir de pipeline/):  python3 s08_saneamento_residuos.py [id_da_unidade]
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import subprocess
import time
import traceback
import unicodedata
import urllib.parse
import zipfile
from collections import defaultdict
from pathlib import Path

from common import CACHE, HOJE, UA, facility, fetch, fetch_json, out_dir, register

# --------------------------------------------------------------------------
# Estado global da execução
# --------------------------------------------------------------------------
F = facility()
OUT = out_dir(F)
MUNS = json.loads((OUT / "municipios.json").read_text())
COD = [m["codigo_ibge"] for m in MUNS]                 # 7 dígitos
NOME = {m["codigo_ibge"]: m["nome"] for m in MUNS}
COD6 = {c[:6]: c for c in COD}                         # SNIS usa 6 dígitos
UFS = sorted({m.get("uf", "") for m in MUNS if m.get("uf")})

INDICADORES: list[dict] = []
LACUNAS: list[dict] = []
CADASTRO: dict[str, dict] = {c: {"nome": NOME[c]} for c in COD}
PONTOS: list[dict] = []                                # feições de aterros_etes.geojson


def norm(s) -> str:
    """Nome de município comparável: sem acento, minúsculo, só letras e dígitos."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


POR_NOME = {norm(n): c for c, n in NOME.items()}


def num(v):
    """Converte número em notação brasileira ou inglesa; texto não numérico vira None."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if v != v else float(v)
    s = str(v).strip()
    if not s or not re.fullmatch(r"-?[\d.,]+", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def arred(v, nd=2):
    if v is None:
        return None
    v = round(v, nd)
    return int(v) if v == int(v) else v


def lacuna(item: str, motivo: str, como_obter: str) -> None:
    LACUNAS.append({"item": item, "motivo": motivo, "como_obter": como_obter})
    print(f"  ! lacuna: {item} — {motivo[:110]}")


def ind(id_: str, nome: str, vec: str, dimensao: str, unidade: str, fonte: str, url: str, tabela: str,
        metodo: str, limitacoes: str, series: dict, nd: int = 2, **extra) -> None:
    """Registra um indicador; séries vazias são descartadas e anos sem dado ficam ausentes."""
    limpo = {}
    for c, pts in series.items():
        if c not in NOME:
            continue
        p = sorted({int(a): arred(v, nd) for a, v in pts if v is not None}.items())
        if p:
            limpo[c] = [[a, v] for a, v in p]
    if not limpo:
        lacuna(f"{id_} — {nome}", "A fonte não trouxe nenhum valor para os municípios da unidade.", url)
        return
    INDICADORES.append({"id": id_, "nome": nome, "vec": vec, "dimensao": dimensao, "unidade": unidade,
                        "fonte": fonte, "url": url, "tabela": tabela, "metodo": metodo,
                        "limitacoes": limitacoes, "resolucao": "municipal", "arquivo_origem": None,
                        "series": limpo, "cenarios": {}, **extra})
    anos = [a for pts in limpo.values() for a, _ in pts]
    print(f"  + {id_}: {len(limpo)}/{len(COD)} municípios, {min(anos)}–{max(anos)}")


def etapa(titulo: str, fn) -> None:
    print(f"\n== {titulo}")
    try:
        fn()
    except Exception as e:  # uma fonte fora do ar não derruba as demais
        traceback.print_exc()
        lacuna(titulo, f"Falha ao processar a fonte: {type(e).__name__}: {str(e)[:200]}",
               "Reexecutar o script; se persistir, baixar manualmente no endereço da fonte indicado no código.")


# --------------------------------------------------------------------------
# 1. SNIS — Série Histórica (aplicação web com sessão; sem login nem CAPTCHA)
# --------------------------------------------------------------------------
SNIS = "https://app4.cidades.gov.br/serieHistorica"
SNIS_FONTE = "Ministério das Cidades — SNIS Série Histórica"


class SnisSessao:
    """Reproduz as chamadas do navegador ao SNIS Série Histórica usando curl com cookie de sessão.

    A aplicação monta o relatório em três passos (getGridConfig → relatorio/Rel<nome> → CSV);
    o CSV final e as unidades das colunas ficam em cache, então a rede só é usada uma vez."""

    def __init__(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        self.jar = str(CACHE / "snis_cookies.txt")     # cookie de sessão anônima (sem login)

    def _curl(self, url: str, campos: list | None = None, timeout: int = 420) -> bytes:
        cmd = ["curl", "-sS", "-L", "--fail", "-m", str(timeout), "-A", UA, "-b", self.jar, "-c", self.jar,
               "-H", "X-Requested-With: XMLHttpRequest"]
        corpo = None
        if campos is not None:
            corpo = urllib.parse.urlencode(campos).encode()
            cmd += ["--data-binary", "@-"]
        ultimo = ""
        for i in range(3):
            r = subprocess.run(cmd + [url], input=corpo, capture_output=True)
            if r.returncode == 0 and r.stdout:
                return r.stdout
            ultimo = r.stderr.decode("utf-8", "ignore").strip()[:200]
            time.sleep(4 * (i + 1))
        raise RuntimeError(f"SNIS sem resposta em {url[-60:]}: {ultimo}")

    def _json(self, url: str, campos: list) -> dict:
        d = json.loads(self._curl(url, campos))
        d.pop("debug", None)
        return d

    def opcoes(self, modulo: str, elemento: str, deps: dict | None = None) -> dict:
        """Opções de um filtro (getSelectOpt), já sem o prefixo 'xxx' que a aplicação usa para ordenar."""
        chave = hashlib.sha1(json.dumps(["opt", modulo, elemento, deps], sort_keys=True).encode()).hexdigest()
        p = CACHE / f"snis_{chave}.json"
        if p.exists():
            return json.loads(p.read_text())
        campos = [("ajax", "1"), ("action", ""), ("element", elemento)]
        for k, vs in (deps or {}).items():
            campos += [(f"dependencies[{k}][]", v) for v in vs]
        bruto = self._json(f"{SNIS}/{modulo}/getSelectOpt", campos)["arrSelect"][elemento]

        def limpa(o):
            return {k.replace("xxx", ""): (limpa(v) if isinstance(v, dict) else v) for k, v in o.items()}
        res = limpa(bruto)
        CACHE.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, ensure_ascii=False))
        return res

    def relatorio(self, modulo: str, modelo: str, filtros: list[tuple[str, str]]) -> tuple[list[dict], dict]:
        """Executa a consulta e devolve (linhas como dicionários, unidades por coluna)."""
        chave = hashlib.sha1(json.dumps([modulo, modelo, filtros]).encode()).hexdigest()
        pc, pu = CACHE / f"snis_{chave}.csv", CACHE / f"snis_{chave}.unidades.json"
        if not (pc.exists() and pc.stat().st_size > 0 and pu.exists()):
            serial = urllib.parse.urlencode([(f"{modelo}[{k}][]", v) for k, v in filtros])
            self._curl(f"{SNIS}/{modulo}/index", [("ajax", "1")])
            cfg = self._json(f"{SNIS}/{modulo}/getGridConfig", [("data", serial), ("starting", "1"), ("search-id", "")])
            for _ in range(12):
                if "colNames" in cfg:
                    break
                cfg = self._json(f"{SNIS}/{modulo}/getGridConfig", [("search-id", cfg.get("search-id") or "")])
            if "colNames" not in cfg:
                raise RuntimeError(f"SNIS {modulo}: a configuração da consulta não foi concluída")
            unidades = {n: (m.get("und_info") or "") for n, m in zip(cfg["colNames"], cfg["colModel"])}
            rel = self._json(f"{SNIS}/relatorio/Rel{modulo}",
                             [("data", serial), ("sidx", "a.sgl_est,a.nom_mun,a.ano_ref"), ("sord", "ASC"),
                              ("search-id", cfg.get("search-id") or "")])
            if rel.get("status") != "ok" or not rel.get("nameRel"):
                raise RuntimeError(f"SNIS {modulo}: exportação recusada ({str(rel)[:120]})")
            bruto = self._curl(f"{SNIS}/" + rel["nameRel"].replace("\\", "/").lstrip("/"))
            CACHE.mkdir(parents=True, exist_ok=True)
            pc.write_bytes(bruto)
            pu.write_text(json.dumps(unidades, ensure_ascii=False))
        texto = pc.read_bytes().decode("utf-16-le", "ignore").lstrip("﻿")
        linhas = list(csv.reader(io.StringIO(texto), delimiter=";", quotechar='"'))
        cab = [c.strip() for c in linhas[0]]
        if len(cab) < 3:
            raise RuntimeError(f"SNIS {modulo}: CSV sem cabeçalho (sessão não reconhecida)")
        dados = [dict(zip(cab, l)) for l in linhas[1:] if len(l) >= len(cab) - 1 and not l[0].startswith("TOTAL")]
        return dados, json.loads(pu.read_text())


def num_br(v):
    """Número do CSV do SNIS: ponto é separador de milhar e vírgula é decimal."""
    s = str(v or "").strip()
    if not s or not re.fullmatch(r"-?[\d.]+(,\d+)?", s):
        return None
    return float(s.replace(".", "").replace(",", "."))


def _col(linha: dict, codigo: str):
    for k in linha:
        if k.startswith(codigo + " - "):
            return k
    return None


# (código SNIS, id, nome, vec, dimensão)
SNIS_AE = [
    ("AG001", "san_agua_pop_atendida", "População total atendida com abastecimento de água", "servicos_publicos", "social"),
    ("IN055_AE", "san_agua_atendimento_total_pct", "Índice de atendimento total de água", "servicos_publicos", "social"),
    ("IN023_AE", "san_agua_atendimento_urbano_pct", "Índice de atendimento urbano de água", "servicos_publicos", "social"),
    ("AG006", "san_agua_volume_produzido", "Volume de água produzido", "agua_superficial", "ambiental"),
    ("AG010", "san_agua_volume_consumido", "Volume de água consumido", "agua_superficial", "ambiental"),
    ("IN022_AE", "san_agua_consumo_per_capita", "Consumo médio per capita de água", "agua_superficial", "ambiental"),
    ("IN049_AE", "san_agua_perdas_distribuicao_pct", "Índice de perdas na distribuição de água", "agua_superficial", "ambiental"),
    ("IN051_AE", "san_agua_perdas_por_ligacao", "Índice de perdas de água por ligação", "agua_superficial", "ambiental"),
    ("ES001", "san_esgoto_pop_atendida", "População total atendida com esgotamento sanitário", "servicos_publicos", "social"),
    ("IN056_AE", "san_esgoto_atendimento_total_pct", "Índice de atendimento total de esgoto (referido aos municípios atendidos com água)", "servicos_publicos", "social"),
    ("IN024_AE", "san_esgoto_atendimento_urbano_pct", "Índice de atendimento urbano de esgoto (referido aos municípios atendidos com água)", "servicos_publicos", "social"),
    ("IN015_AE", "san_esgoto_coleta_pct", "Índice de coleta de esgoto", "agua_superficial", "ambiental"),
    ("IN016_AE", "san_esgoto_tratamento_pct", "Índice de tratamento de esgoto (sobre o volume coletado)", "agua_superficial", "ambiental"),
    ("IN046_AE", "san_esgoto_tratado_agua_consumida_pct", "Índice de esgoto tratado referido à água consumida", "agua_superficial", "ambiental"),
    ("ES005", "san_esgoto_volume_coletado", "Volume de esgotos coletado", "agua_superficial", "ambiental"),
    ("ES006", "san_esgoto_volume_tratado", "Volume de esgotos tratado", "agua_superficial", "ambiental"),
]
SNIS_RS = [
    ("CO119", "res_massa_coletada_t_ano", "Resíduos domiciliares e públicos (RDO + RPU) coletados por todos os agentes", "servicos_publicos", "ambiental"),
    ("CO164", "res_pop_atendida_coleta", "População total atendida com coleta regular de resíduos (ao menos 1 vez por semana)", "servicos_publicos", "social"),
    ("IN015_RS", "res_cobertura_coleta_total_pct", "Taxa de cobertura da coleta de resíduos domiciliares — população total", "servicos_publicos", "social"),
    ("IN016_RS", "res_cobertura_coleta_urbana_pct", "Taxa de cobertura da coleta de resíduos domiciliares — população urbana", "servicos_publicos", "social"),
    ("IN021_RS", "res_massa_per_capita_urbana", "Massa coletada (RDO + RPU) per capita — população urbana", "servicos_publicos", "ambiental"),
    ("IN030_RS", "res_coleta_seletiva_cobertura_pct", "Taxa de cobertura da coleta seletiva porta a porta — população urbana", "servicos_publicos", "social"),
    ("CS026", "res_coleta_seletiva_t_ano", "Quantidade recolhida pela coleta seletiva", "servicos_publicos", "ambiental"),
    ("CS009", "res_reciclaveis_recuperados_t_ano", "Materiais recicláveis recuperados", "servicos_publicos", "ambiental"),
    ("IN031_RS", "res_recuperacao_reciclaveis_pct", "Taxa de recuperação de recicláveis em relação ao total coletado (RDO + RPU)", "servicos_publicos", "ambiental"),
]
SNIS_TEXTO = ["CS001"]
SNIS_LIM = ("Autodeclarado pelo prestador ao SNIS, sem auditoria; anos em que o município não respondeu ficam ausentes "
            "e mudanças de prestador ou de método de medição podem gerar quebras na série.")
T_DIA_SNIS: dict = defaultdict(dict)       # {cod: {ano: t/dia}} derivado de CO119


def _faixas(itens: list[tuple[int, int]]) -> str:
    return f"{itens[0][0]}–{itens[-1][0]}" if itens[0][0] != itens[-1][0] else str(itens[0][0])


def snis_consolidado():
    ss = SnisSessao()
    mod = "consolidadoMunicipio"
    anos = sorted(ss.opcoes(mod, "ano_ref"))
    glo = ss.opcoes(mod, "fk_glossario", {"tipo_info": ["1"]})
    por_cod = {}
    for fam, itens in glo.items():
        if "ano anterior" in fam:
            continue
        for k, rot in itens.items():
            por_cod.setdefault(rot.split(" - ")[0].strip(), k)
    pedidos = [c for c, *_ in SNIS_AE + SNIS_RS] + SNIS_TEXTO
    faltam = [c for c in pedidos if c not in por_cod]
    if faltam:
        lacuna("SNIS — campos ausentes do glossário", f"Códigos não encontrados no glossário atual: {', '.join(faltam)}.",
               f"{SNIS}/ → Municípios → Informações e indicadores municipais consolidados → aba +/- Colunas.")
    filtros = ([("tipo_info", "1")] + [("ano_ref", a) for a in anos] + [("sgl_est", u) for u in UFS]
               + [("cod_mun", c) for c in sorted(COD6)] + [("fk_glossario", por_cod[c]) for c in pedidos if c in por_cod])
    linhas, unidades = ss.relatorio(mod, "ShMunicipios", filtros)
    print(f"  SNIS consolidado municipal: {len(linhas)} linhas município×ano, {anos[0]}–{anos[-1]}")
    val = defaultdict(lambda: defaultdict(list))      # código → município → [(ano, v)]
    hist = defaultdict(list)
    for r in linhas:
        c = COD6.get((r.get("Código do Município") or "").strip())
        ano = (r.get("Ano de Referência") or "").strip()
        if not c or not ano.isdigit():
            continue
        ano = int(ano)
        for cod, *_ in SNIS_AE + SNIS_RS:
            k = _col(r, cod)
            if k:
                val[cod][c].append((ano, num_br(r[k])))
        if (r.get("Prestadores") or "").strip():
            hist[c].append((ano, r["Prestadores"].strip(), (r.get("Serviços") or "").strip(),
                            (r.get("Natureza Jurídica") or "").strip()))
        k = _col(r, "CS001")
        if k and r[k].strip():
            CADASTRO[c].setdefault("coleta_seletiva_snis", []).append({"ano": ano, "existe": r[k].strip()})
    url = f"{SNIS}/"
    for cod, id_, nome, vec, dim in SNIS_AE + SNIS_RS:
        k = next((u for u in unidades if u.startswith(cod + " - ")), None)
        ind(id_, f"{nome} (SNIS {cod})", vec, dim, unidades.get(k, "") or "", f"{SNIS_FONTE}, base municipal consolidada",
            url, f"SNIS {cod} — Informações e indicadores municipais consolidados",
            f"Valor anual do campo {cod} exportado da consulta 'Informações e indicadores municipais consolidados' para os municípios da unidade.",
            SNIS_LIM, val[cod])
    # esgoto coletado e não tratado: volume coletado × (1 − índice de tratamento), ambos declarados no mesmo ano.
    # Não se usa ES005 − ES006 porque ES006 exclui o esgoto exportado e tratado por outro prestador (caso de Jaú).
    dif = defaultdict(list)
    for c in COD:
        col, tra = dict(val["ES005"][c]), dict(val["IN016_AE"][c])
        for a in sorted(set(col) & set(tra)):
            if col[a] is not None and tra[a] is not None and 0 <= tra[a] <= 100:
                dif[c].append((a, col[a] * (1 - tra[a] / 100)))
    ind("san_esgoto_coletado_nao_tratado", "Esgoto coletado e não tratado (SNIS ES005 × (1 − IN016))", "agua_superficial", "ambiental",
        "1.000 m³/ano", f"{SNIS_FONTE}, base municipal consolidada", url, "SNIS ES005 e IN016",
        "Volume de esgotos coletado (ES005) multiplicado pela fração não tratada (100 − IN016, índice de tratamento de esgoto) do mesmo ano; só calculado quando os dois campos foram declarados e IN016 está entre 0 e 100.",
        "Não inclui o esgoto que nem chega à rede (fossas, lançamento direto) e herda as imprecisões dos volumes autodeclarados, muitas vezes estimados e não medidos.",
        dif)
    for c in COD:
        for a, v in val["CO119"][c]:
            if v is not None:
                T_DIA_SNIS[c][a] = round(v / 365, 2)
        # histórico de prestadores, agrupado por períodos contínuos com o mesmo texto
        grupos = []
        for a, p, s, n in sorted(hist[c]):
            if grupos and grupos[-1]["_k"] == (p, s, n) and grupos[-1]["_fim"] == a - 1:
                grupos[-1]["_fim"] = a
            else:
                grupos.append({"_k": (p, s, n), "_ini": a, "_fim": a})
        CADASTRO[c]["prestadores_snis"] = [
            {"anos": str(g["_ini"]) if g["_ini"] == g["_fim"] else f"{g['_ini']}–{g['_fim']}",
             "prestadores": g["_k"][0], "servicos": g["_k"][1], "natureza_juridica": g["_k"][2] or None} for g in grupos]
    sem = [NOME[c] for c in COD if not any(v is not None for _, v in val["AG001"][c])]
    if sem:
        lacuna("SNIS — municípios sem nenhuma declaração de água", f"Sem valor de AG001 em nenhum ano: {', '.join(sem)}.",
               "Consultar o prestador local ou a ARSESP; o SNIS só publica o que o prestador declarou.")


def snis_fluxo():
    """Fluxo de resíduos (2002–2022): para onde vai o lixo de cada município e que tipo de unidade o recebe."""
    ss = SnisSessao()
    mod = "fluxoResiduos"
    anos = sorted(ss.opcoes(mod, "ano_ref"))
    m6 = sorted(COD6)
    und = ss.opcoes(mod, "und_cod", {"sgl_est": UFS, "cod_mun_origem": m6})
    unds = [k for g in und.values() if isinstance(g, dict) for k in g]
    filtros = ([("ano_ref", a) for a in anos] + [("sgl_est", u) for u in UFS]
               + [("cod_mun_origem", c) for c in m6] + [("und_cod", u) for u in unds])
    linhas, _ = ss.relatorio(mod, "ShFluxoRs", filtros)
    print(f"  SNIS fluxo de resíduos: {len(linhas)} linhas unidade×origem×ano, {anos[0]}–{anos[-1]}")
    exporta = defaultdict(dict)
    n = 0
    for r in linhas:
        origem = (r.get(_col(r, "UP025") or "", "") or "").split("/")[0]
        c = POR_NOME.get(norm(origem))
        ano = (r.get("Ano de Referência") or "").strip()
        if not c or not ano.isdigit():
            continue
        ano = int(ano)
        tipo = (r.get(_col(r, "UP003") or "", "") or "").strip()
        sede = (r.get("Município") or "").strip()
        CADASTRO[c].setdefault("fluxo_residuos_snis", []).append({
            "ano": ano, "unidade": (r.get("Nome da Unidade") or "").strip(), "tipo_unidade": tipo or None,
            "municipio_unidade": sede, "operador": (r.get(_col(r, "UP004") or "", "") or "").strip() or None,
            "t_ano_total": arred(num_br(r.get(_col(r, "UP080") or "", ""))),
            "t_ano_rdo_rpu": arred(num_br(r.get(_col(r, "UP007") or "", "")))})
        n += 1
        if tipo in ("Aterro sanitário", "Aterro controlado", "Lixão"):
            fora = 1 if norm(sede) != norm(NOME[c]) else 0
            exporta[c][ano] = max(exporta[c].get(ano, 0), fora)
    for c in COD:
        if "fluxo_residuos_snis" in CADASTRO[c]:
            CADASTRO[c]["fluxo_residuos_snis"].sort(key=lambda x: (x["ano"], x["unidade"]))
    ind("res_snis_disposicao_fora_municipio", "Disposição de resíduos em aterro ou lixão fora do município (SNIS, 1 = sim)",
        "servicos_publicos", "ambiental", "0/1", f"{SNIS_FONTE}, Resíduos Sólidos — fluxo e quantidade de resíduos",
        f"{SNIS}/", "SNIS UP003, UP025 e UP080 — Fluxo e quantidade de resíduos",
        "Vale 1 quando, no ano, alguma unidade do tipo aterro sanitário, aterro controlado ou lixão situada em outro município declarou receber resíduos do município; 0 quando só há unidade no próprio município.",
        "Depende de a unidade receptora ter respondido ao SNIS e citado o município de origem; ano sem declaração fica ausente, o que não significa ausência de envio.",
        {c: list(v.items()) for c, v in exporta.items()}, nd=0)
    print(f"  {n} registros de fluxo gravados no cadastro")


# --------------------------------------------------------------------------
# 2. SINISA — ano-base 2023 (planilhas publicadas em gov.br/cidades)
# --------------------------------------------------------------------------
SINISA_BASE = "https://www.gov.br/cidades/pt-br/acesso-a-informacao/acoes-e-programas/saneamento/sinisa"
SINISA_PAG = f"{SINISA_BASE}/resultados-sinisa"
SINISA_ARQ = {
    "agua": f"{SINISA_BASE}/arquivos/SINISA_Resultados_Ref2023.zip",
    "esgoto": f"{SINISA_BASE}/resultados-sinisa/SINISA_ESGOTO_Planilhas_2023_v2.zip",
    "residuos": f"{SINISA_BASE}/resultados-sinisa/SINISA_RESIDUOS_Planilhas_2023.rar",
}
SINISA_ANO = 2023
SINISA_FONTE = "Ministério das Cidades — SINISA (sucessor do SNIS), ano de referência 2023"
RE_COD = re.compile(r"^[A-Z]{3}\d{4}[A-Z]?$")


def _membros(chave: str) -> dict[str, bytes]:
    """Planilhas .xlsx de um pacote do SINISA (zip, ou rar lido com bsdtar)."""
    bruto = fetch(SINISA_ARQ[chave], timeout=900)
    if bruto[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(bruto))
        return {n.split("/")[-1]: z.read(n) for n in z.namelist() if n.lower().endswith(".xlsx")}
    tmp = CACHE / ("sinisa_" + hashlib.sha1(SINISA_ARQ[chave].encode()).hexdigest() + ".rar")
    tmp.write_bytes(bruto)
    lista = subprocess.run(["bsdtar", "-tf", str(tmp)], capture_output=True)
    if lista.returncode != 0:
        raise RuntimeError("bsdtar não conseguiu abrir o .rar do SINISA: " + lista.stderr.decode()[:120])
    res = {}
    for n in lista.stdout.decode("utf-8", "ignore").splitlines():
        if n.lower().endswith(".xlsx"):
            res[n.split("/")[-1]] = subprocess.run(["bsdtar", "-xOf", str(tmp), n], capture_output=True).stdout
    return res


def _planilha(xlsx: bytes, aba: str) -> list[dict]:
    """Lê uma aba do SINISA como lista de dicionários indexados pelo código da informação (linha de códigos é detectada)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(xlsx), read_only=True, data_only=True)
    ws = next((w for w in wb.worksheets if norm(w.title).startswith(norm(aba))), None)
    if ws is None:
        raise RuntimeError(f"aba '{aba}' não encontrada ({[w.title for w in wb.worksheets]})")
    it = ws.iter_rows(values_only=True)
    topo = [next(it, ()) for _ in range(16)]
    ncol = max(len(r) for r in topo)
    chaves = [None] * ncol
    for j in range(ncol):
        for r in topo:
            v = str(r[j]).strip() if j < len(r) and r[j] is not None else ""
            t = v.replace("*", "").strip()
            if RE_COD.match(t):
                chaves[j] = t
                break
            if t.lower().startswith("cod_ibge") or t in ("Nom_Mun", "UF", "Fluxo de resíduos"):
                chaves[j] = t.lower()
                break
    usados = set()
    for j, k in enumerate(chaves):          # primeira ocorrência vence (há 'UF' repetido)
        if k in usados:
            chaves[j] = None
        elif k:
            usados.add(k)
    jc = chaves.index("cod_ibge")
    linhas = []
    for r in list(topo) + list(it):
        if not r or jc >= len(r) or not re.fullmatch(r"\d{7}", str(r[jc] or "").strip()):
            continue
        linhas.append({k: r[j] for j, k in enumerate(chaves) if k and j < len(r)})
    return linhas


def _por_mun(linhas: list[dict]) -> dict[str, dict]:
    res: dict[str, dict] = {}
    for l in linhas:
        c = str(l["cod_ibge"]).strip()
        if c in NOME:
            d = res.setdefault(c, {})
            for k, v in l.items():
                if d.get(k) is None:
                    d[k] = v
    return res


def _acha(membros: dict, *partes: str) -> bytes:
    for n, b in membros.items():
        if all(norm(p) in norm(n) for p in partes):
            return b
    raise RuntimeError(f"planilha com {partes} não encontrada no pacote do SINISA")


def _sinisa_ind(id_, nome, vec, dim, unidade, tabela, valores: dict, relacionada: str | None, modulo: str):
    ind(id_, f"{nome} (SINISA 2023)", vec, dim, unidade, SINISA_FONTE + f", módulo {modulo}", SINISA_PAG, tabela,
        f"Valor do campo {tabela.split(' ')[1]} da planilha publicada do SINISA para o ano de referência 2023 (base municipal).",
        "Primeira coleta do SINISA: fórmulas, população de referência (Censo 2022) e formulários diferem do SNIS, então o ponto de 2023 "
        "não é diretamente comparável à série 1995–2022; indicadores 'não calculados' pela fonte ficam ausentes.",
        {c: [(SINISA_ANO, v)] for c, v in valores.items()},
        **({"serie_relacionada": relacionada} if relacionada else {}))


def sinisa_agua_esgoto():
    for chave, modulo, ind_abas, campos_ind, gest_aba, campos_gest, pop_cods, pref in (
        ("agua", "Abastecimento de Água", ("Atendimento", "Estruturais e Operacionais"),
         [("IAG0001", "san_sinisa_agua_atendimento_total_pct", "Atendimento da população total com rede de abastecimento de água", "servicos_publicos", "social", "%", "san_agua_atendimento_total_pct"),
          ("IAG0002", "san_sinisa_agua_atendimento_urbano_pct", "Atendimento da população urbana com rede de abastecimento de água", "servicos_publicos", "social", "%", "san_agua_atendimento_urbano_pct"),
          ("IAG2006", "san_sinisa_agua_consumo_per_capita", "Consumo total médio per capita de água", "agua_superficial", "ambiental", "l/hab/dia", "san_agua_consumo_per_capita"),
          ("IAG2013", "san_sinisa_agua_perdas_distribuicao_pct", "Perdas totais de água na distribuição", "agua_superficial", "ambiental", "%", "san_agua_perdas_distribuicao_pct"),
          ("IAG2015", "san_sinisa_agua_perdas_por_ligacao", "Perdas totais de água por ligação", "agua_superficial", "ambiental", "l/lig/dia", "san_agua_perdas_por_ligacao")],
         "Gestão Técnica de Água",
         [("GTA1001", "san_sinisa_agua_volume_produzido", "Volume de água produzido", "agua_superficial", "ambiental", "1.000 m³/ano", "san_agua_volume_produzido"),
          ("GTA1211", "san_sinisa_agua_volume_consumido", "Volume de água consumido", "agua_superficial", "ambiental", "1.000 m³/ano", "san_agua_volume_consumido")],
         ("GTA0001", "GTA0002", "san_sinisa_agua_pop_atendida", "População atendida com rede de abastecimento de água (urbana + rural)", "san_agua_pop_atendida"),
         "agua"),
        ("esgoto", "Esgotamento Sanitário", ("Atendimento", "Estruturais e Operacionais"),
         [("IES0001", "san_sinisa_esgoto_atendimento_total_pct", "Atendimento da população total com rede coletora de esgoto", "servicos_publicos", "social", "%", "san_esgoto_atendimento_total_pct"),
          ("IES0002", "san_sinisa_esgoto_atendimento_urbano_pct", "Atendimento da população urbana com rede coletora de esgoto", "servicos_publicos", "social", "%", "san_esgoto_atendimento_urbano_pct"),
          ("IES2002", "san_sinisa_esgoto_coleta_pct", "Esgoto coletado referido à água consumida", "agua_superficial", "ambiental", "%", "san_esgoto_coleta_pct"),
          ("IES2004", "san_sinisa_esgoto_tratamento_pct", "Esgoto tratado referido ao esgoto coletado", "agua_superficial", "ambiental", "%", "san_esgoto_tratamento_pct"),
          ("IES2003", "san_sinisa_esgoto_tratado_agua_consumida_pct", "Esgoto tratado referido à água consumida", "agua_superficial", "ambiental", "%", "san_esgoto_tratado_agua_consumida_pct")],
         "Gestão Técnica de Esgoto",
         [("GTE1002", "san_sinisa_esgoto_volume_coletado", "Volume total de esgoto coletado", "agua_superficial", "ambiental", "1.000 m³/ano", "san_esgoto_volume_coletado"),
          ("GTE1014", "san_sinisa_esgoto_volume_tratado", "Volume total de esgoto tratado", "agua_superficial", "ambiental", "1.000 m³/ano", "san_esgoto_volume_tratado")],
         ("GTE0001", "GTE0002", "san_sinisa_esgoto_pop_atendida", "População atendida com rede de esgotamento sanitário (urbana + rural)", "san_esgoto_pop_atendida"),
         "esgoto"),
    ):
        try:
            m = _membros(chave)
            xi = _acha(m, "Indicadores", "Base Municipal")
            dados = {}
            for aba in ind_abas:
                for c, d in _por_mun(_planilha(xi, aba)).items():
                    dados.setdefault(c, {}).update({k: v for k, v in d.items() if v is not None})
            for cod, id_, nome, vec, dim, un, rel in campos_ind:
                _sinisa_ind(id_, nome, vec, dim, un, f"SINISA {cod} — Indicadores, base municipal",
                            {c: num(d.get(cod)) for c, d in dados.items()}, rel, modulo)
            g = _por_mun(_planilha(_acha(m, "Gestao Tecnica", "Base Municipal"), gest_aba))
            for cod, id_, nome, vec, dim, un, rel in campos_gest:
                _sinisa_ind(id_, nome, vec, dim, un, f"SINISA {cod} — Informações de gestão técnica, base municipal",
                            {c: num(d.get(cod)) for c, d in g.items()}, rel, modulo)
            u, r, id_, nome, rel = pop_cods
            soma = {}
            for c, d in g.items():
                a, b = num(d.get(u)), num(d.get(r))
                if a is not None:                       # a parcela rural pode não ter sido declarada
                    soma[c] = a + (b or 0)
            _sinisa_ind(id_, nome, "servicos_publicos", "social", "Habitantes", f"SINISA {u}+{r} — Informações de gestão técnica, base municipal",
                        soma, rel, modulo)
            for c, d in g.items():
                CADASTRO[c][f"prestador_{pref}"] = (str(d.get("CAD0005") or "").strip() or None)
                CADASTRO[c][f"prestador_{pref}_sigla"] = (str(d.get("CAD0006") or "").strip() or None)
                CADASTRO[c][f"natureza_juridica_{pref}"] = (str(d.get("CAD0002") or "").strip() or None)
                CADASTRO[c][f"prestador_{pref}_ano"] = SINISA_ANO
            sem = [NOME[c] for c in COD if c not in g]
            if sem:
                lacuna(f"SINISA 2023 — {modulo}: municípios fora da base municipal",
                       f"Sem linha na planilha de gestão técnica (prestador não respondeu ou não há serviço): {', '.join(sem)}.",
                       f"{SINISA_PAG} → Planilhas de Informações e Indicadores; conferir também a aba 'Prestadores locais e regionais'.")
        except Exception as e:
            traceback.print_exc()
            lacuna(f"SINISA 2023 — {modulo}", f"Falha ao ler o pacote: {type(e).__name__}: {str(e)[:160]}",
                   f"Baixar manualmente em {SINISA_PAG} (Planilhas de Informações e Indicadores).")


def _grau(v):
    """Coordenada do formulário do SINISA: vem como texto do tipo 'Lat -22.4694' / 'Long -48.9863'."""
    if isinstance(v, (int, float)):
        return float(v)
    mm = re.search(r"-?\d+(?:[.,]\d+)?", str(v or ""))
    return float(mm.group(0).replace(",", ".")) if mm else None


def _coord(lat, lon):
    la, lo = _grau(lat), _grau(lon)
    if la is None or lo is None:
        return None
    if la > 0 and lo < -40:           # campos trocados no formulário não são corrigidos: descarta
        return None
    if not (-34.0 <= la <= 5.5 and -74.5 <= lo <= -34.0):
        return None
    return [round(lo, 5), round(la, 5)]


def sinisa_residuos():
    m = _membros("residuos")
    modulo = "Manejo de Resíduos Sólidos"
    indic = _por_mun(_planilha(_acha(m, "Indicadores"), "Planilha de Indicadores"))
    for cod, id_, nome, vec, dim, un, rel in (
        ("IRS0001", "res_sinisa_cobertura_coleta_total_pct", "Cobertura da população total com coleta de resíduos domiciliares", "servicos_publicos", "social", "%", "res_cobertura_coleta_total_pct"),
        ("IRS0002", "res_sinisa_cobertura_coleta_urbana_pct", "Cobertura da população urbana com coleta de resíduos domiciliares", "servicos_publicos", "social", "%", "res_cobertura_coleta_urbana_pct"),
        ("IRS0005", "res_sinisa_coleta_seletiva_cobertura_pct", "Cobertura da população total com coleta seletiva", "servicos_publicos", "social", "%", "res_coleta_seletiva_cobertura_pct"),
        ("IRS1004", "res_sinisa_massa_per_capita", "Massa média per capita de resíduos sólidos urbanos coletados", "servicos_publicos", "ambiental", "kg/hab/dia", "res_massa_per_capita_urbana"),
        ("IRS3002", "res_sinisa_disposicao_inadequada_pct", "Disposição final inadequada de resíduos sólidos urbanos", "servicos_publicos", "ambiental", "%", None),
        ("IRS3010", "res_sinisa_recuperacao_pct", "Recuperação de recicláveis secos e orgânicos em relação ao total coletado", "servicos_publicos", "ambiental", "%", "res_recuperacao_reciclaveis_pct"),
    ):
        _sinisa_ind(id_, nome, vec, dim, un, f"SINISA {cod} — Planilha de indicadores", {c: num(d.get(cod)) for c, d in indic.items()}, rel, modulo)
    xm = _acha(m, "Formulario_Manejo")
    man = _por_mun(_planilha(xm, "Manejo_Resíduos_Sólidos_Urbanos"))
    for cod, id_, nome, rel in (
        ("GTR1028", "res_sinisa_massa_coletada_t_ano", "Massa total anual de resíduos sólidos urbanos coletados", "res_massa_coletada_t_ano"),
        ("GTR1029", "res_sinisa_massa_recuperada_t_ano", "Massa anual recuperada de resíduos domiciliares secos e orgânicos", "res_reciclaveis_recuperados_t_ano"),
    ):
        _sinisa_ind(id_, nome, "servicos_publicos", "ambiental", "t/ano", f"SINISA {cod} — Formulário de manejo", {c: num(d.get(cod)) for c, d in man.items()}, rel, modulo)
    # rotas de coleta e destino declarado
    destinos_fora = set()
    for l in _planilha(xm, "Manejo_Coleta_e_Destinação"):
        c = str(l["cod_ibge"]).strip()
        if c not in NOME or not (l.get("GTR1010") or l.get("GTR1011") or l.get("GTR1013")):
            continue
        cd = str(l.get("cod_ibge_mun_dest") or "").strip()
        CADASTRO[c].setdefault("rotas_destino_sinisa_2023", []).append({
            "tipo_coleta": str(l.get("GTR1001") or "").strip() or None,
            "t_ano": arred(num(l.get("GTR1008"))),
            "envia_para_outro_municipio": str(l.get("fluxo de resíduos") or "").strip() or None,
            "municipio_destino": str(l.get("GTR1010") or "").strip() or None,
            "codigo_ibge_destino": cd if re.fullmatch(r"\d{7}", cd) else None,
            "tipo_unidade_destino": str(l.get("GTR1011") or "").strip() or None,
            "nome_unidade": str(l.get("GTR1013") or "").strip() or None})
        if re.fullmatch(r"\d{7}", cd):
            destinos_fora.add(cd)
    alvo = set(COD) | destinos_fora
    # unidades de disposição final e de transbordo com coordenada declarada
    descartadas = 0
    for arq, aba, tipo_f, f_nome, f_lat, f_lon, f_oper, f_qtd, f_tipo in (
        ("Destinacao_Final", "Infra_Disposição_Final_caracter", None, "GTR3202", "GTR3203", "GTR3204", "GTR3205", "GTR3223", "GTR3201"),
        ("Unidades_de_Transbordo", "Infra_Transbordo_caracteristica", "Unidade de transbordo", "GTR3001", "GTR3002", "GTR3003", "GTR3004", "GTR3012", None),
    ):
        for l in _planilha(_acha(m, arq), aba):
            c = str(l["cod_ibge"]).strip()
            nome_u = str(l.get(f_nome) or "").strip()
            if c not in alvo or not nome_u:
                continue
            xy = _coord(l.get(f_lat), l.get(f_lon))
            if xy is None:
                descartadas += 1
                continue
            PONTOS.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": xy}, "properties": {
                "tipo": tipo_f or (str(l.get(f_tipo) or "").strip() or "Unidade de disposição final"),
                "nome": nome_u, "municipio": str(l.get("nom_mun") or NOME.get(c, "")).strip(), "codigo_ibge": c,
                "fonte": "Ministério das Cidades — SINISA Resíduos Sólidos (coordenada declarada pelo município)", "ano": SINISA_ANO,
                "em_operacao": str(l.get(f_oper) or "").strip() or None, "t_ano_recebida": arred(num(l.get(f_qtd))),
                "na_lista_da_unidade": c in NOME}})
    lacuna("SINISA — ano de referência 2024 e localização de aterros no SINIR",
           "Na data da coleta a página de resultados do SINISA só publicava planilhas do ano de referência 2023; o SINIR (Sistema Nacional de "
           "Informações sobre a Gestão dos Resíduos Sólidos) não foi consultado nesta etapa, e as coordenadas usadas são as declaradas pelos "
           "municípios ao SINISA 2023.",
           f"{SINISA_PAG} (acompanhar a publicação do ano-base 2024) e https://sinir.gov.br/ → Relatórios/Painéis → Unidades de destinação.")
    if descartadas:
        lacuna("SINISA 2023 — unidades de resíduos sem coordenada utilizável",
               f"{descartadas} unidades de disposição final ou transbordo dos municípios de interesse sem latitude/longitude válida no formulário.",
               "Conferir a localização no licenciamento da CETESB (consulta de processos) ou no SINIR.")


# --------------------------------------------------------------------------
# 3. CETESB via DataGEO (WFS) — ICTEM, IQR e IQT
# --------------------------------------------------------------------------
DG = "https://datageo.ambiente.sp.gov.br/geoserver/datageo/ows"
DG_URL = "https://datageo.ambiente.sp.gov.br"


def dg_camadas() -> set[str]:
    xml = fetch(f"{DG}?service=WFS&version=1.1.0&request=GetCapabilities", timeout=300).decode("utf-8", "ignore")
    return {n.split(":", 1)[1] for n in re.findall(r"<Name>(datageo:[^<]+)</Name>", xml)}


def dg_tabela(camada: str) -> list[dict]:
    """Atributos (sem geometria) de uma camada; os nomes mudam entre anos, então são lidos do esquema."""
    xsd = fetch(f"{DG}?service=WFS&version=1.1.0&request=DescribeFeatureType&typeName=datageo:{camada}").decode("utf-8", "ignore")
    attrs = [n for n, t in re.findall(r'<xsd:element[^>]*name="([^"]+)"[^>]*type="([^"]+)"', xsd)
             if not t.startswith("gml:") and not t.startswith("datageo:")]
    fc = fetch_json(f"{DG}?service=WFS&version=1.1.0&request=GetFeature&typeName=datageo:{camada}"
                    f"&propertyName={','.join(attrs)}&outputFormat=application/json", timeout=300)
    return [f["properties"] for f in fc["features"]]


def _campo(props: dict, *prefixos: str):
    for k in props:
        if any(k.lower().startswith(p) for p in prefixos):
            return k
    return None


def enquadra_iqr(ano: int, v: float) -> str:
    """Faixas oficiais do Inventário Estadual de RSU: até 2011 três classes; de 2012 em diante duas."""
    if ano <= 2011:
        return "inadequado" if v <= 6.0 else ("controlado" if v <= 8.0 else "adequado")
    return "inadequado" if v <= 7.0 else "adequado"


def _municipio_do_texto(txt: str) -> str:
    return re.split(r"\s+-\s+|\s*/\s*", (txt or "").strip())[0].strip()


def cetesb_datageo():
    camadas = dg_camadas()

    def serie(padroes: list[str], campo_valor: str):
        achadas = {}
        for n in camadas:
            for p in padroes:
                mm = re.fullmatch(p, n)
                if mm:
                    achadas[int(mm.group(1))] = n
        res, textos, fora = defaultdict(list), defaultdict(dict), set()
        for ano in sorted(achadas):
            try:
                linhas = dg_tabela(achadas[ano])
            except Exception as e:
                lacuna(f"DataGEO — camada {achadas[ano]}", f"Falha ao ler: {str(e)[:120]}", f"{DG_URL} → camada {achadas[ano]}")
                continue
            vistos = set()
            for p in linhas:
                kn = _campo(p, "nome", "munic")
                c = POR_NOME.get(norm(p.get(kn))) if kn else None
                if not c:
                    continue
                vistos.add(c)
                kv = _campo(p, campo_valor)
                v = num(p.get(kv)) if kv else None
                if v is not None:
                    res[c].append((ano, v))
                textos[c][ano] = {k: (str(x).strip() if isinstance(x, str) else x) for k, x in p.items()}
            fora |= set(COD) - vistos
        return achadas, res, textos, fora

    # ICTEM
    anos_ic, ictem, _, fora = serie([r"ICTEM(\d{4})", r"VWM_ICTEM_CETESB_(\d{4})_POL"], "ictem")
    ind("san_ictem", "ICTEM — Indicador de Coleta e Tratabilidade de Esgoto da População Urbana de Município", "agua_superficial", "ambiental",
        "índice 0–10", "CETESB — Relatório de Qualidade das Águas Interiores (ICTEM), via DataGEO/SEMIL-SP", DG_URL,
        "DataGEO: ICTEM<ano> e VWM_ICTEM_CETESB_<ano>_POL",
        "Valor anual do ICTEM por município lido das camadas do DataGEO (uma camada por ano), casado pelo nome do município.",
        "Índice composto (coleta, tratamento, eficiência de remoção, destino do lodo e atendimento ao enquadramento do corpo receptor); as parcelas e a carga poluidora não vêm na camada, e não há camada para todos os anos.",
        ictem)
    if anos_ic:
        falt = [a for a in range(min(anos_ic), max(anos_ic) + 1) if a not in anos_ic]
        if falt:
            lacuna("ICTEM — anos sem camada no DataGEO", f"Não há camada para {', '.join(map(str, falt))} (série disponível: {min(anos_ic)}–{max(anos_ic)}).",
                   "CETESB, Relatório de Qualidade das Águas Interiores do ano correspondente, Apêndice 'Dados de saneamento por município' (https://cetesb.sp.gov.br/aguas-interiores/publicacoes-e-relatorios/).")
    # IQR
    anos_iq, iqr, txt_iqr, fora_iqr = serie([r"IQR(\d{4})", r"VWM_IQR_CETESB_(\d{4})_POL"], "iqr")
    ind("res_iqr", "IQR — Índice de Qualidade de Aterro de Resíduos (local onde o município dispõe)", "servicos_publicos", "ambiental",
        "índice 0–10", "CETESB — Inventário Estadual de Resíduos Sólidos Urbanos, via DataGEO/SEMIL-SP", DG_URL,
        "DataGEO: VWM_IQR_CETESB_<ano>_POL (1997–2008, 2014–2025) e IQR<ano> (2009–2013)",
        "IQR anual do local de disposição usado pelo município, lido das camadas do DataGEO (uma por ano) e casado pelo nome do município.",
        "Quando o município exporta o lixo, o índice é o do aterro de destino; a metodologia mudou em 2012 (IQR 'nova proposta', duas classes em vez de três), o que quebra a comparabilidade da série.",
        iqr)
    inadeq, exporta = defaultdict(list), defaultdict(list)
    for c in COD:
        lista = []
        vals = dict(iqr.get(c, []))
        for ano in sorted(set(vals) | set(txt_iqr.get(c, {}))):
            p = txt_iqr.get(c, {}).get(ano, {})
            kd = _campo(p, "dispoe")
            disp = (p.get(kd) or None) if kd else None
            v = vals.get(ano)
            enq = enquadra_iqr(ano, v) if v is not None else None
            if v is not None:
                inadeq[c].append((ano, 1 if enq == "inadequado" else 0))
            if disp:
                exporta[c].append((ano, 0 if norm(_municipio_do_texto(disp)) == norm(NOME[c]) else 1))
            lista.append({"ano": ano, "dispoe_em": disp, "iqr": arred(v), "enquadramento": enq,
                          "enquadramento_origem": "derivado do IQR pelas faixas do Inventário CETESB" if enq else None,
                          "t_dia": None, "t_dia_snis_co119": T_DIA_SNIS.get(c, {}).get(ano)})
        CADASTRO[c]["destino_residuos"] = lista
    ind("res_iqr_inadequado", "Disposição em local enquadrado como inadequado pelo IQR (1 = sim)", "servicos_publicos", "ambiental", "0/1",
        "CETESB — Inventário Estadual de Resíduos Sólidos Urbanos, via DataGEO/SEMIL-SP", DG_URL, "Derivado de res_iqr",
        "Enquadramento derivado do IQR pelas faixas oficiais do Inventário: até 2011, IQR ≤ 6,0 inadequado (6,1–8,0 controlado; > 8,0 adequado); de 2012 em diante, IQR ≤ 7,0 inadequado.",
        "A camada do DataGEO não traz o enquadramento publicado; ele foi reconstituído pela faixa e pode divergir do Inventário em casos de arredondamento ou de aterros interditados.",
        inadeq, nd=0)
    ind("res_exporta_residuos", "Município dispõe os resíduos em outro município (CETESB, 1 = sim)", "servicos_publicos", "ambiental", "0/1",
        "CETESB — Inventário Estadual de Resíduos Sólidos Urbanos, via DataGEO/SEMIL-SP", DG_URL,
        "DataGEO: VWM_IQR_CETESB_<ano>_POL, atributo Dispoe_em",
        "Vale 1 quando o município citado no atributo 'Dispoe_em' difere do próprio município; o texto original fica em saneamento_cadastro.json.",
        "O atributo só existe nas camadas de 2014 em diante e vem vazio para parte dos municípios; ano sem texto fica ausente.",
        exporta, nd=0)
    if fora_iqr:
        lacuna("IQR — municípios não localizados em alguma camada", f"Sem correspondência de nome em ao menos um ano: {', '.join(sorted(NOME[c] for c in fora_iqr))}.",
               f"{DG_URL} → camadas VWM_IQR_CETESB_<ano>_POL; conferir a grafia do município.")
    # IQT — transbordo
    anos_it, iqt, txt_iqt, _ = serie([r"VWM_IQT_CETESB_(\d{4})_POL"], "iqt")
    ind("res_iqt", "IQT — Índice de Qualidade de Estações de Transbordo usadas pelo município", "servicos_publicos", "ambiental",
        "índice 0–10", "CETESB — Inventário Estadual de Resíduos Sólidos Urbanos, via DataGEO/SEMIL-SP", DG_URL,
        "DataGEO: VWM_IQT_CETESB_<ano>_POL",
        "IQT anual da estação de transbordo utilizada pelo município, lido das camadas do DataGEO.",
        "Só há valor para municípios que usam transbordo; as camadas começam em 2019.", iqt)
    for c in COD:
        lista = []
        for ano, p in sorted(txt_iqt.get(c, {}).items()):
            kt, kd, kv = _campo(p, "transbordo"), _campo(p, "dispoe"), _campo(p, "iqt")
            if (kt and p.get(kt)) or (kv and num(p.get(kv)) is not None):
                lista.append({"ano": ano, "transbordo_em": p.get(kt) if kt else None, "dispoe_em": p.get(kd) if kd else None,
                              "iqt": arred(num(p.get(kv))) if kv else None})
        if lista:
            CADASTRO[c]["transbordo"] = lista
    lacuna("Quantidade de resíduos (t/dia) e enquadramento publicado do Inventário CETESB",
           "As camadas de IQR do DataGEO só trazem o índice e, de 2014 em diante, o texto 'Dispoe_em'; a quantidade em t/dia e o enquadramento "
           "oficial estão apenas nos PDFs do Inventário Estadual de Resíduos Sólidos Urbanos, e o site cetesb.sp.gov.br respondeu HTTP 403 "
           "(bloqueio a acesso automatizado) e o repositorio.cetesb.sp.gov.br HTTP 503 na data da coleta. No cadastro, 't_dia' ficou nulo e "
           "'t_dia_snis_co119' traz a massa coletada declarada ao SNIS dividida por 365.",
           "Abrir no navegador https://cetesb.sp.gov.br/residuossolidos/residuos-urbanos-saude-construcao-civil/publicacoes-e-relatorios/ → "
           "'Inventário Estadual de Resíduos Sólidos Urbanos' de cada ano → tabela 'Enquadramento dos municípios quanto às condições de "
           "tratamento e disposição dos RSU' (colunas RSU t/dia, IQR, enquadramento), UGRHIs 13, 16 e 17.")


# --------------------------------------------------------------------------
# 4. ANA — Atlas Esgotos (situação 2013 por município e ETEs 2020)
# --------------------------------------------------------------------------
ANA = "https://www.snirh.gov.br/arcgis/rest/services/SPR"
ANA_URL = "https://www.snirh.gov.br/portal/snirh/snirh-1/atlas-esgotos"


def ana_atlas():
    lista = ",".join(f"'{c}'" for c in COD)
    q = urllib.parse.urlencode({"where": f"MUN_CD_MUN IN ({lista})", "outFields": "*", "returnGeometry": "false", "f": "json"})
    d = fetch_json(f"{ANA}/Esgotos_Situacao_2013/MapServer/1/query?{q}")
    if "features" not in d:
        raise RuntimeError(f"ANA Atlas Esgotos 2013 sem feições: {str(d)[:150]}")
    at = {str(f["attributes"]["MUN_CD_MUN"]).strip(): f["attributes"] for f in d["features"]}
    fonte = "ANA — Atlas Esgotos: Despoluição de Bacias Hidrográficas (situação 2013)"
    lim = ("Retrato único de 2013 (não é série), estimado pela ANA para a sede municipal com base em população urbana e dados dos "
           "prestadores; a atualização municipal de 2020 não está publicada no serviço consultado.")
    for campo, id_, nome, un in (
        ("MUN_C_GERA", "san_ana_carga_gerada_dbo", "Carga orgânica gerada (DBO) pela população urbana", "kg DBO/dia"),
        ("MUN_C_REMA", "san_ana_carga_remanescente_dbo", "Carga orgânica remanescente (DBO) lançada nos corpos d'água", "kg DBO/dia"),
        ("MUN_EFIC_1", "san_ana_remocao_dbo_pct", "Remoção da carga orgânica (DBO) gerada", "%"),
        ("MUN_ISCST", "san_ana_sem_coleta_sem_tratamento_pct", "Parcela da população urbana sem coleta e sem tratamento de esgoto", "%"),
        ("MUN_ICS", "san_ana_coleta_sem_tratamento_pct", "Parcela da população urbana com coleta e sem tratamento de esgoto", "%"),
        ("MUN_IFSUTI", "san_ana_solucao_individual_pct", "Parcela da população urbana com solução individual (fossa séptica)", "%"),
        ("MUN_ICT_FI", "san_ana_coleta_com_tratamento_pct", "Parcela da população urbana com coleta e tratamento de esgoto", "%"),
    ):
        ind(id_, f"{nome} (ANA 2013)", "agua_superficial", "ambiental", un, fonte, ANA_URL,
            f"Esgotos_Situacao_2013/MapServer/1, campo {campo}",
            f"Valor do campo {campo} da camada 'Remoção da Carga de Esgotos Gerada na Sede Municipal' do Atlas Esgotos.", lim,
            {c: [(2013, num(a.get(campo)))] for c, a in at.items()})
    for c, a in at.items():
        CADASTRO[c]["prestador_esgoto_ana_2013"] = (a.get("MUN_NM_PRE") or "").strip() or None
    # ETEs 2020 (pontos)
    q = urllib.parse.urlencode({"where": f"ETE_MUN_CD_IBGE IN ({','.join(COD)})", "outFields": "*", "f": "geojson", "outSR": "4326"})
    g = fetch_json(f"{ANA}/ETE_2019/FeatureServer/0/query?{q}")
    n = 0
    for f in g.get("features", []):
        p, geo = f["properties"], f.get("geometry")
        c = str(p.get("ETE_MUN_CD_IBGE"))
        if c not in NOME or not geo:
            continue
        xy = [round(geo["coordinates"][0], 5), round(geo["coordinates"][1], 5)]
        receptor = (p.get("ETE_NM_CORPORECEPTOR") or "").strip() or None
        rem = num(p.get("ETE_PC_REMOCAODBO"))
        PONTOS.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": xy}, "properties": {
            "tipo": "ETE", "nome": (p.get("ETE_NM") or "").strip(), "municipio": NOME[c], "codigo_ibge": c,
            "fonte": "ANA — Atlas Esgotos, atualização da base de ETEs 2020", "ano": 2020,
            "situacao": (p.get("ETE_DS_STATUS") or "").strip() or None, "tipologia": (p.get("ETE_DS_TIPOLOGIA") or "").strip() or None,
            "corpo_receptor": receptor, "remocao_dbo_pct": arred(rem * 100) if rem is not None else None,
            "na_lista_da_unidade": True}})
        CADASTRO[c].setdefault("etes_ana_2020", []).append({
            "nome": (p.get("ETE_NM") or "").strip(), "situacao": (p.get("ETE_DS_STATUS") or "").strip() or None,
            "tipologia": (p.get("ETE_DS_TIPOLOGIA") or "").strip() or None, "corpo_receptor": receptor,
            "remocao_dbo_pct": arred(rem * 100) if rem is not None else None})
        n += 1
    print(f"  {n} ETEs (ANA 2020) nos municípios da unidade")
    sem_rec = sum(1 for f in PONTOS if f["properties"]["tipo"] == "ETE" and not f["properties"].get("corpo_receptor"))
    if sem_rec:
        lacuna("ANA Atlas Esgotos — corpo receptor das ETEs",
               f"{sem_rec} das {n} ETEs dos municípios da unidade vêm sem nome de corpo receptor no serviço ETE_2019 (campo ETE_NM_CORPORECEPTOR em branco).",
               "Planilha 'Atlas Esgotos — Atualização da Base de Dados de ETEs 2020' em https://metadados.snirh.gov.br/ (buscar 'Atlas Esgotos') "
               "ou o Apêndice de saneamento do Relatório de Águas Interiores da CETESB, que lista o corpo receptor por município.")
    sem_ete = [NOME[c] for c in COD if "etes_ana_2020" not in CADASTRO[c]]
    if sem_ete:
        lacuna("ANA Atlas Esgotos — municípios sem ETE na base 2020", f"Nenhuma ETE cadastrada para: {', '.join(sem_ete)}.",
               "Conferir no Apêndice de saneamento do Relatório de Águas Interiores da CETESB e no licenciamento da CETESB.")


# --------------------------------------------------------------------------
# 5. Fundação SEADE — projeção e estimativa de população
# --------------------------------------------------------------------------
SEADE = "https://repositorio.seade.gov.br/dataset"
SEADE_PROJ = f"{SEADE}/c3ac7075-8e04-470a-917a-adebb3b3a440/resource/4d0ca846-21be-4513-a8c3-f60d215b2835/download/evolucao_esp_sexoidade_2000_50.csv"
SEADE_TX = f"{SEADE}/c3ac7075-8e04-470a-917a-adebb3b3a440/resource/2a0551df-ec74-473c-b0c3-387f0f128523/download/evolucao_esp_crescimento_2000_50.csv"
SEADE_EST = f"{SEADE}/dc441004-a605-4ba3-97d5-ebafa3ce17fa/resource/b0d6f1bb-8a45-422a-9773-f501f3b6f620/download/estimativa_pop_idade_sexo_esp.csv"
SEADE_EST_IND = f"{SEADE}/dc441004-a605-4ba3-97d5-ebafa3ce17fa/resource/c5b1040c-c2c6-4412-8480-a534cdca8be2/download/estimativa_pop_indicadores_esp.csv"


def _csv(url: str):
    return csv.DictReader(io.StringIO(fetch(url, timeout=600).decode("latin-1")), delimiter=";")


def _grupo(faixa: str) -> str | None:
    mm = re.match(r"\s*(\d+)", faixa or "")
    if not mm:
        return None
    i = int(mm.group(1))
    return "0_14" if i < 15 else ("15_64" if i < 65 else "65_mais")


def _soma_idades(url: str, campo_idade: str):
    tot = defaultdict(lambda: defaultdict(float))
    grp = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for r in _csv(url):
        c = (r.get("cod_ibge") or "").strip()
        if c not in NOME:
            continue
        v, g = num_br(r.get("populacao")), _grupo(r.get(campo_idade))
        if v is None or g is None:
            continue
        a = int(r["ano"])
        tot[c][a] += v
        grp[g][c][a] += v
    return tot, grp


def seade():
    rot = {"0_14": "0 a 14 anos", "15_64": "15 a 64 anos", "65_mais": "65 anos ou mais"}
    # projeção quinquenal
    tot, grp = _soma_idades(SEADE_PROJ, "faixa_etaria")
    f_proj = "Fundação SEADE — Projeção da população por idade e sexo, municípios do Estado de SP (2000–2050)"
    u_proj = "https://repositorio.seade.gov.br/dataset/populacao-por-idade-sexo"
    tot_e, grp_e = _soma_idades(SEADE_EST, "idade")
    comuns = [(c, a) for c in tot for a in tot[c] if a >= 2022 and a in tot_e.get(c, {})]
    iguais = sum(1 for c, a in comuns if abs(tot[c][a] - tot_e[c][a]) < 1)
    lim = ("Projeção pelo método dos componentes demográficos, em pontos quinquenais (sem valores para os anos intermediários). O texto do "
           "repositório ainda descreve a base como Censo 2010 e avisa que novas projeções estão em elaboração"
           + (f", mas em {iguais} de {len(comuns)} pares município×ano comuns a partir de 2022 o valor coincide com a estimativa anual "
              "calibrada pelo Censo 2022, o que indica arquivo já revisado; a documentação metodológica não esclarece." if comuns else "."))
    ind("popproj_total", "População projetada — total", "demografia", "social", "habitantes", f_proj, u_proj,
        "evolucao_esp_sexoidade_2000_50.csv", "Soma da população de homens e mulheres de todas as faixas etárias em cada ano da série quinquenal (2000–2010 censitária ajustada; 2015–2050 projetada).",
        lim, {c: list(v.items()) for c, v in tot.items()}, nd=0)
    for g, r in rot.items():
        ind(f"popproj_{g}", f"População projetada — {r}", "demografia", "social", "habitantes", f_proj, u_proj,
            "evolucao_esp_sexoidade_2000_50.csv", f"Soma das faixas etárias quinquenais de {r}, homens e mulheres, em cada ano da série.",
            lim, {c: list(v.items()) for c, v in grp[g].items()}, nd=0)
        ind(f"popproj_{g}_pct", f"População projetada — participação de {r}", "demografia", "social", "%", f_proj, u_proj,
            "evolucao_esp_sexoidade_2000_50.csv", f"População de {r} dividida pela população total projetada do mesmo ano, vezes 100.",
            lim, {c: [(a, 100 * x / tot[c][a]) for a, x in v.items() if tot[c].get(a)] for c, v in grp[g].items()})
    tx = defaultdict(list)
    for r in _csv(SEADE_TX):
        c = (r.get("cod_ibge") or "").strip()
        if c in NOME:
            for k, v in r.items():
                mm = re.search(r"(\d{4})/(\d{4})", k or "")
                if mm and num_br(v) is not None:
                    tx[c].append((int(mm.group(2)), num_br(v)))
    ind("popproj_tx_crescimento", "Taxa geométrica de crescimento anual da população por decênio (projeção)", "demografia", "social", "% a.a.",
        f_proj, u_proj, "evolucao_esp_crescimento_2000_50.csv",
        "Taxa anual de crescimento de cada decênio (2000/2010 … 2040/2050) publicada pela SEADE, registrada no ano final do período.",
        lim, tx)
    # estimativa anual
    f_est = "Fundação SEADE — Estimativa da população residente, municípios do Estado de SP (2000–2026)"
    u_est = "https://repositorio.seade.gov.br/dataset/populacao-residente-estado-de-sao-paulo"
    lim_e = "Estimativa anual baseada nas estatísticas vitais e nos Censos 2000, 2010 e 2022; não é projeção e termina no ano corrente da publicação."
    ind("popproj_estimativa_total", "População estimada — total (base observada da projeção)", "demografia", "social", "habitantes", f_est, u_est,
        "estimativa_pop_idade_sexo_esp.csv", "Soma anual da população estimada de homens e mulheres de todas as idades.", lim_e,
        {c: list(v.items()) for c, v in tot_e.items()}, nd=0)
    for g, r in rot.items():
        ind(f"popproj_estimativa_{g}_pct", f"População estimada — participação de {r}", "demografia", "social", "%", f_est, u_est,
            "estimativa_pop_idade_sexo_esp.csv", f"População estimada de {r} dividida pela população total estimada do mesmo ano, vezes 100.", lim_e,
            {c: [(a, 100 * x / tot_e[c][a]) for a, x in v.items() if tot_e[c].get(a)] for c, v in grp_e[g].items()})
    idm = defaultdict(list)
    for r in _csv(SEADE_EST_IND):
        c = (r.get("cod_ibge") or "").strip()
        if c in NOME and num_br(r.get("id_media")) is not None:
            idm[c].append((int(r["ano"]), num_br(r["id_media"])))
    ind("popproj_estimativa_idade_media", "Idade média da população estimada", "demografia", "social", "anos", f_est, u_est,
        "estimativa_pop_indicadores_esp.csv", "Idade média da população residente publicada pela SEADE para cada ano.", lim_e, idm)
    lacuna("Projeção municipal de população — anos intermediários do horizonte 2026–2046 e documentação da base censitária",
           "A projeção municipal publicada pela SEADE é quinquenal (2025, 2030, 2035, 2040, 2045, 2050); a descrição do conjunto cita o Censo 2010 "
           "como base e informa que novas projeções estão em elaboração, e o IBGE só projeta por UF. Os anos 2026–2029, 2031–2034 etc. não foram "
           "interpolados, e não há cenários alternativos (alto/baixo) nem projeção que incorpore a migração induzida pelo empreendimento.",
           "Acompanhar https://repositorio.seade.gov.br/dataset/populacao-por-idade-sexo e https://populacao.seade.gov.br/ para a revisão pós-Censo 2022.")


# --------------------------------------------------------------------------
# 6. Gravação e resumo
# --------------------------------------------------------------------------
def grava():
    # prestador_agua / prestador_esgoto: SINISA 2023; se faltar, último registro do SNIS
    for c in COD:
        d = CADASTRO[c]
        ult = (d.get("prestadores_snis") or [{}])[-1]
        for serv in ("agua", "esgoto"):
            if not d.get(f"prestador_{serv}"):
                d[f"prestador_{serv}"] = ult.get("prestadores")
                d[f"natureza_juridica_{serv}"] = ult.get("natureza_juridica")
                d[f"prestador_{serv}_ano"] = ult.get("anos")
                if ult:
                    d[f"prestador_{serv}_origem"] = "SNIS (texto consolidado de todos os prestadores do município)"
            else:
                d[f"prestador_{serv}_origem"] = "SINISA 2023"
        d.setdefault("destino_residuos", [])
    saida = {"gerado_em": HOJE, "municipios": [{"codigo_ibge": c, "nome": NOME[c]} for c in COD],
             "indicadores": INDICADORES, "lacunas": LACUNAS}
    p1 = OUT / "indicadores_saneamento.json"
    p1.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")))
    p2 = OUT / "saneamento_cadastro.json"
    p2.write_text(json.dumps({"gerado_em": HOJE, "municipios": CADASTRO}, ensure_ascii=False, indent=1))
    p3 = OUT / "aterros_etes.geojson"
    if PONTOS:
        p3.write_text(json.dumps({"type": "FeatureCollection", "features": PONTOS}, ensure_ascii=False, separators=(",", ":")))
        register(F, "aterros_etes", {
            "titulo": "ETEs, aterros e unidades de transbordo com coordenada oficial", "dimensao": "conformidade",
            "fonte": "ANA — Atlas Esgotos (ETEs 2020); Ministério das Cidades — SINISA Resíduos Sólidos 2023 (disposição final e transbordo)",
            "url": f"{ANA_URL} ; {SINISA_PAG}", "cobertura": "Municípios da unidade e municípios de destino dos resíduos",
            "ano_referencia": "2020 (ETEs) e 2023 (resíduos)", "n_feicoes": len(PONTOS)})
    else:
        lacuna("aterros_etes.geojson", "Nenhuma fonte oficial devolveu pontos com coordenada.", f"{ANA_URL} ; {SINISA_PAG}")
        p1.write_text(json.dumps({**saida, "lacunas": LACUNAS}, ensure_ascii=False, separators=(",", ":")))
    # validação
    for p in (p1, p2) + ((p3,) if PONTOS else ()):
        with open(p, encoding="utf-8") as fh:
            json.load(fh)
    d = json.loads(p1.read_text())
    print("\n================ RESUMO ================")
    print(f"{p1.name}: {len(d['indicadores'])} indicadores, {len(d['lacunas'])} lacunas, {p1.stat().st_size / 1024:.0f} kB")
    for pref in ("san_", "res_", "popproj_"):
        its = [i for i in d["indicadores"] if i["id"].startswith(pref)]
        print(f"\n[{pref}] {len(its)} indicadores")
        por_fonte = defaultdict(list)
        for i in its:
            por_fonte[i["fonte"].split(",")[0].split(" (")[0]].append(i)
        for fonte, lst in por_fonte.items():
            anos = [a for i in lst for pts in i["series"].values() for a, _ in pts]
            cob = min(len(i["series"]) for i in lst), max(len(i["series"]) for i in lst)
            print(f"   {len(lst):>2} · {fonte[:70]} · {min(anos)}–{max(anos)} · {cob[0]}–{cob[1]} municípios")
    print(f"\n{p2.name}: {len(CADASTRO)} municípios")
    if PONTOS:
        tipos = defaultdict(int)
        for f in PONTOS:
            tipos[f["properties"]["tipo"]] += 1
        print(f"{p3.name}: {len(PONTOS)} pontos — " + ", ".join(f"{k}: {v}" for k, v in sorted(tipos.items())))
    print("\nLacunas:")
    for l in d["lacunas"]:
        print("  -", l["item"])


def main():
    print(f"s08 — saneamento, resíduos e projeções · {F['id']} · {len(COD)} municípios")
    etapa("SNIS Série Histórica — base municipal consolidada (água, esgoto e resíduos)", snis_consolidado)
    etapa("SNIS Série Histórica — fluxo de resíduos", snis_fluxo)
    etapa("SINISA 2023 — água e esgoto", sinisa_agua_esgoto)
    etapa("SINISA 2023 — resíduos sólidos", sinisa_residuos)
    etapa("CETESB/DataGEO — ICTEM, IQR e IQT", cetesb_datageo)
    etapa("ANA — Atlas Esgotos", ana_atlas)
    etapa("Fundação SEADE — projeção e estimativa de população", seade)
    grava()


if __name__ == "__main__":
    main()
