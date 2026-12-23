"""s09 — Capacidade de suporte social em série histórica (componentes sociais da AIC).

Gera public/data/<unidade>/indicadores_social.json, no mesmo esquema de
indicadores.json (s04), para os municípios de municipios.json (saída do s01).
Nenhum código de município é fixo.

Temas e fontes (todas públicas e oficiais; o conteúdo baixado é tratado só como dado):
  sau_  DATASUS/TabNet — CNES (leitos, UTI, estabelecimentos, médicos, enfermeiros),
        SIH (internações por local de residência) e SIM (óbitos por causas externas);
        SEADE (mortalidade infantil e nascidos vivos).
  edu_  INEP — microdados do Censo Escolar (um registro por ESCOLA, já agregado):
        matrículas, turmas e escolas por etapa e rede; taxa de atendimento em creche.
  imo_  Tesouro Nacional/Siconfi (ITBI e IPTU, deflacionados pelo IPCA) e
        IBGE/Censos 2010 e 2022 (alugados, vagos, uso ocasional, favelas).
  emp_  IBGE/CEMPRE por seção da CNAE 2.0 (construção, indústria) e Novo CAGED (via SEADE).
  soc_  SEADE (CadÚnico/Bolsa Família, IPDM, IDHM, IPVS), SSP-SP (ocorrências),
        SENATRAN via IBGE Cidades (frota), Infosiga-SP (sinistros), Censos (renda).

Regras: nada é inventado nem interpolado — ano sem dado fica ausente; o que não
existe em fonte aberta vai para `lacunas` com o caminho de obtenção manual;
arquivos com registros unitários (sinistros, escolas) só saem como contagens
agregadas município/ano.

Uso (a partir de pipeline/):  python3 s09_social.py [id_da_unidade]
Arquivos grandes ficam em data/raw/social/; respostas de API ficam no cache do common.fetch.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
import subprocess
import sys
import time
import traceback
import unicodedata
import urllib.parse
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from common import CACHE, HOJE, RAW, UA, facility, fetch, fetch_json, out_dir, register

csv.field_size_limit(10 ** 9)

F = facility()
OUT = out_dir(F)
MUN = json.loads((OUT / "municipios.json").read_text())
CODES = [m["codigo_ibge"] for m in MUN]
NOME = {m["codigo_ibge"]: m["nome"] for m in MUN}
DIST = {m["codigo_ibge"]: m.get("dist_km") for m in MUN}
DE6 = {c[:6]: c for c in CODES}
SET7 = set(CODES)
FOCO = [m["codigo_ibge"] for m in sorted(MUN, key=lambda m: m.get("dist_km", 1e9))[:5]]
SOCIAL = RAW / "social"
ANO_ATUAL = int(HOJE[:4])
CHAVE_MUN = hashlib.sha1(",".join(CODES).encode()).hexdigest()[:10]   # identifica a lista de municípios nos caches

INDICADORES: list[dict] = []
LACUNAS: list[dict] = []
POP: dict = {}     # população total anual (SEADE), denominador das taxas
POP04: dict = {}   # população de 0 a 4 anos anual (SEADE)


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------
def log(*a):
    print(*a, flush=True)


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def num(v):
    """Número em notação brasileira ou internacional; vazio vira None."""
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "-", "...", "..", "X", "x", "NA", "nan"):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def lacuna(item: str, motivo: str, como_obter: str):
    LACUNAS.append({"item": item, "motivo": motivo, "como_obter": como_obter})
    log(f"  ! lacuna: {item} — {motivo[:110]}")


def ind(id_, nome, vec, dimensao, unidade, fonte, url, tabela, metodo, limitacoes, series, *, nd=2, arquivo=None):
    """Registra um indicador; `series` = {municipio7: {ano: valor}}. Séries vazias não entram."""
    limpo = {}
    for c in CODES:
        pts = [[int(a), (int(v) if nd == 0 else round(float(v), nd))]
               for a, v in sorted((series.get(c) or {}).items()) if v is not None]
        if pts:
            limpo[c] = pts
    if not limpo:
        lacuna(nome, "a fonte não devolveu nenhum valor para os municípios da lista.", f"Conferir {url}")
        return
    INDICADORES.append({
        "id": id_, "nome": nome, "vec": vec, "dimensao": dimensao, "unidade": unidade, "fonte": fonte,
        "url": url, "tabela": tabela, "metodo": metodo, "limitacoes": limitacoes, "resolucao": "municipal",
        "arquivo_origem": str(arquivo) if arquivo else None, "series": limpo, "cenarios": {},
    })
    anos = [p[0] for s in limpo.values() for p in s]
    log(f"  + {id_:44s} {len(limpo):2d} mun.  {min(anos)}–{max(anos)}")


def etapa(nome: str, fn):
    log(f"\n== {nome}")
    t = time.time()
    try:
        fn()
    except Exception as e:
        traceback.print_exc()
        lacuna(nome, f"etapa falhou: {type(e).__name__}: {str(e)[:200]}",
               "Rodar novamente (as APIs públicas oscilam); se persistir, ver a URL da fonte no código da etapa.")
    log(f"   ({time.time() - t:.0f} s)")


def baixa(url: str, destino: Path, timeout: int = 1800) -> Path:
    """Baixa arquivo grande para data/raw/social/ (uma vez) com curl."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists() and destino.stat().st_size > 0:
        return destino
    tmp = destino.with_suffix(destino.suffix + ".parte")
    r = subprocess.run(["curl", "-sS", "-L", "--fail", "-m", str(timeout), "-A", UA, "-o", str(tmp), url],
                       capture_output=True)
    if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"download falhou ({url[:100]}): {r.stderr.decode('utf-8', 'ignore')[:160]}")
    tmp.rename(destino)
    return destino


def razao(a: dict, b: dict, fator: float = 100.0) -> dict:
    return {c: {ano: fator * v / b[c][ano] for ano, v in a[c].items() if b.get(c, {}).get(ano)} for c in a}


def soma(*ss: dict) -> dict:
    """Soma séries {mun: {ano: v}} nos anos em que TODAS têm valor."""
    out = defaultdict(dict)
    for c in set().union(*[set(s) for s in ss]):
        anos = set.intersection(*[set(s.get(c, {})) for s in ss])
        for a in anos:
            out[c][a] = sum(s[c][a] for s in ss)
    return out


def por_mil(a: dict, pop: dict | None = None, fator: float = 1000.0) -> dict:
    return razao(a, pop if pop is not None else POP, fator)


# --------------------------------------------------------------------------
# SEADE — repositório CKAN (resolve o endereço do recurso pelo nome do arquivo)
# --------------------------------------------------------------------------
SEADE_API = "https://repositorio.seade.gov.br/api/3/action/package_show?id="
SEADE_URL = "https://repositorio.seade.gov.br/dataset/"


def seade(pacote: str, arquivo: str) -> Path:
    destino = SOCIAL / "seade" / arquivo
    if destino.exists() and destino.stat().st_size > 0:
        return destino
    recursos = fetch_json(SEADE_API + pacote)["result"]["resources"]
    url = next((r["url"] for r in recursos if r["url"].rsplit("/", 1)[-1] == arquivo), None)
    if not url:
        raise RuntimeError(f"recurso {arquivo} não encontrado no pacote SEADE {pacote}")
    return baixa(url, destino)


def le_csv(p: Path, sep: str = ";", enc: str | None = None) -> list[dict]:
    bruto = p.read_bytes()
    for e in ([enc] if enc else ["utf-8-sig", "latin1"]):
        try:
            txt = bruto.decode(e)
            break
        except UnicodeDecodeError:
            continue
    return [{(k or "").strip(): v for k, v in r.items()} for r in csv.DictReader(io.StringIO(txt), delimiter=sep)]


def populacao_seade():
    p = seade("populacao-residente-estado-de-sao-paulo", "estimativa_pop_idade_sexo_esp.csv")
    tot, c04 = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    with open(p, encoding="latin1") as f:
        for r in csv.DictReader(f, delimiter=";"):
            c = r["cod_ibge"]
            if c not in SET7:
                continue
            v = num(r["populacao"])
            if v is None:
                continue
            if r["idade"] == "Total":
                tot[c][int(r["ano"])] += v
            elif r["idade"] == "00 a 04":
                c04[c][int(r["ano"])] += v
    POP.update({c: dict(d) for c, d in tot.items()})
    POP04.update({c: dict(d) for c, d in c04.items()})
    ind("soc_populacao_seade", "População residente — estimativa anual revisada pelo Censo 2022", "comunidades", "social",
        "habitantes", "Fundação SEADE — Estimativa da população por sexo e faixa etária",
        SEADE_URL + "populacao-residente-estado-de-sao-paulo", "estimativa_pop_idade_sexo_esp.csv",
        "Soma de homens e mulheres na linha 'Total' de idade, população em 1º de julho de cada ano.",
        "Estimativa (não contagem) baseada em estatísticas vitais e nos Censos 2000, 2010 e 2022; difere das estimativas do IBGE "
        "usadas em indicadores.json, que superestimavam a população às vésperas do Censo 2022. É o denominador das taxas deste arquivo.",
        POP, nd=0, arquivo=p)
    ind("soc_populacao_0a4_seade", "População de 0 a 4 anos — estimativa anual", "servicos_publicos", "social",
        "crianças", "Fundação SEADE — Estimativa da população por sexo e faixa etária",
        SEADE_URL + "populacao-residente-estado-de-sao-paulo", "estimativa_pop_idade_sexo_esp.csv",
        "Soma de homens e mulheres na faixa '00 a 04'.",
        "Estimativa; a faixa quinquenal não isola o público de creche (0–3 anos).", POP04, nd=0, arquivo=p)


# --------------------------------------------------------------------------
# 1. DATASUS — TabNet (CNES, SIH, SIM): só tabulações agregadas por município
# --------------------------------------------------------------------------
TABNET = "http://tabnet.datasus.gov.br/cgi/"
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


def tn_form(defp: str) -> dict:
    """Lê o formulário do TabNet: {nome_do_select: [(valor, rótulo), ...]}."""
    h = fetch(TABNET + "deftohtm.exe?" + defp, timeout=180).decode("latin1")
    sel = {}
    for m in re.finditer(r'<select[^>]*name="?([^" >]+)"?[^>]*>(.*?)</select>', h, flags=re.I | re.S):
        sel[m.group(1)] = [(a, html.unescape(b).strip())
                           for a, b in re.findall(r'<option value="?([^">]*)"?[^>]*>([^<]*)', m.group(2), flags=re.I)]
    if "Arquivos" not in sel:
        raise RuntimeError(f"formulário TabNet inesperado: {defp}")
    return sel


def tn(defp: str, form: dict, coluna: str, incremento: str, arquivos: list[str], filtros: dict | None = None) -> dict:
    """Tabula Município × coluna; devolve {municipio7: {rótulo_da_coluna: valor}} ('-' do TabNet = zero)."""
    filtros = filtros or {}
    partes = [("Linha", "Município"), ("Coluna", coluna), ("Incremento", incremento)]
    partes += [("Arquivos", a) for a in arquivos]
    for k in form:
        if k.startswith("S"):
            partes += [(k, v) for v in filtros.get(k, ["TODAS_AS_CATEGORIAS__"])]
    partes += [("zeradas", "exibirlz"), ("formato", "prn"), ("mostre", "Mostra")]
    corpo = "&".join(urllib.parse.quote(k, encoding="latin1", safe="") + "=" + urllib.parse.quote(v, encoding="latin1", safe="")
                     for k, v in partes)
    r = fetch(TABNET + "tabcgi.exe?" + defp, data=corpo.encode(), timeout=600).decode("latin1")
    i, j = r.find("<PRE>"), r.find("</PRE>")
    if i < 0 or j < 0:
        raise RuntimeError(f"TabNet não devolveu tabela ({defp}, {incremento})")
    linhas = [l.strip() for l in r[i + 5:j].strip().splitlines() if l.strip()]
    cab = [c.strip('"') for c in html.unescape(linhas[0]).split(";")][1:]
    out = {}
    for l in linhas[1:]:
        cel = l.split(";")
        m = re.match(r'"(\d{6}) ', cel[0])
        if not m or m.group(1) not in DE6:
            continue
        out[DE6[m.group(1)]] = {c: (0.0 if v.strip() == "-" else num(v)) for c, v in zip(cab, cel[1:])}
    return out


def tn_anos(tab: dict) -> dict:
    """{mun: {'2019/Dez': v}} ou {'2019': v} → {mun: {2019: v}} (descarta 'Total')."""
    out = {}
    for c, d in tab.items():
        out[c] = {}
        for k, v in d.items():
            m = re.match(r"(\d{4})", k)
            if m and v is not None:
                out[c][int(m.group(1))] = v
    return out


def arquivos_dezembro(form: dict) -> tuple[list[str], str]:
    """Competências de dezembro de cada ano + a competência mais recente do ano corrente."""
    arqs = [a for a, n in form["Arquivos"] if n.startswith("Dez/")]
    ult_arq, ult_nome = form["Arquivos"][0]
    if not ult_nome.startswith("Dez/"):
        arqs = [ult_arq] + arqs
    return arqs, ult_nome


def opcoes(form: dict, select: str, padrao: str) -> list[str]:
    return [a for a, n in form[select] if a != "TODAS_AS_CATEGORIAS__" and re.search(padrao, n, flags=re.I)]


def datasus_cnes():
    fonte = "DATASUS — Cadastro Nacional de Estabelecimentos de Saúde (CNES), TabNet"
    base = "http://tabnet.datasus.gov.br/cgi/deftohtm.exe?"
    lim = ("Cadastro autodeclarado pelos estabelecimentos; reclassificações e limpezas cadastrais geram degraus sem mudança física. "
           "Valor do ano corrente = competência mais recente, não dezembro.")

    # leitos de internação
    d = "cnes/cnv/leiintsp.def"
    f = tn_form(d)
    arqs, ult = arquivos_dezembro(f)
    met = f"Tabulação Município × Ano/mês de competência, competências de dezembro de cada ano (ano corrente: {ult})."
    leitos = tn_anos(tn(d, f, "Ano/mês_compet.", "Qtd_existente", arqs))
    sus = tn_anos(tn(d, f, "Ano/mês_compet.", "Qtd_SUS", arqs))
    ind("sau_leitos_internacao", "Leitos de internação existentes", "saude", "social", "leitos", fonte, base + d,
        "CNES — Recursos Físicos — Hospitalar — Leitos de internação (leiintsp.def)", met + " Incremento: Qtd existente.",
        lim + " Não inclui leitos complementares (UTI).", leitos, nd=0)
    ind("sau_leitos_internacao_sus", "Leitos de internação disponíveis ao SUS", "saude", "social", "leitos", fonte, base + d,
        "CNES — Leitos de internação (leiintsp.def)", met + " Incremento: Qtd SUS.", lim, sus, nd=0)
    ind("sau_leitos_por_mil_hab", "Leitos de internação por mil habitantes", "saude", "social", "leitos por 1.000 hab.",
        fonte + "; Fundação SEADE — estimativas populacionais", base + d, "CNES leiintsp.def ÷ população SEADE",
        "Leitos existentes em dezembro ÷ população estimada em 1º de julho do mesmo ano × 1.000.",
        lim + " Leitos de um município atendem a região: municípios sem hospital dependem dos vizinhos.", por_mil(leitos), nd=2)
    ind("sau_leitos_sus_por_mil_hab", "Leitos SUS de internação por mil habitantes", "saude", "social", "leitos por 1.000 hab.",
        fonte + "; Fundação SEADE — estimativas populacionais", base + d, "CNES leiintsp.def ÷ população SEADE",
        "Leitos SUS em dezembro ÷ população estimada do mesmo ano × 1.000.", lim, por_mil(sus), nd=2)

    # leitos complementares de UTI
    d = "cnes/cnv/leiutisp.def"
    f = tn_form(d)
    arqs, ult = arquivos_dezembro(f)
    uti = opcoes(f, "SLeitos_complementares", r"^UTI")
    nomes_uti = [n for a, n in f["SLeitos_complementares"] if a in uti]
    ind("sau_leitos_uti", "Leitos de UTI existentes (adulto, pediátrica, neonatal, coronariana, queimados e COVID-19)",
        "saude", "social", "leitos", fonte, base + d, "CNES — Leitos complementares (leiutisp.def)",
        f"Soma das {len(uti)} categorias de leito complementar iniciadas por 'UTI' ({'; '.join(nomes_uti)}), competências de dezembro (ano corrente: {ult}).",
        lim + " Unidades intermediárias e de isolamento ficam de fora; 2020–2022 incluem UTI COVID-19 temporárias.",
        tn_anos(tn(d, f, "Ano/mês_compet.", "Quantidade_existente", arqs, {"SLeitos_complementares": uti})), nd=0)

    # estabelecimentos por tipo
    d = "cnes/cnv/estabsp.def"
    f = tn_form(d)
    arqs, ult = arquivos_dezembro(f)
    grupos = [
        ("sau_estab_hospitais", "Hospitais (geral e especializado)", r"^HOSPITAL (GERAL|ESPECIALIZADO)"),
        ("sau_estab_ubs", "Unidades básicas de saúde (posto, centro de saúde/UBS e unidade de saúde da família)",
         r"^(POSTO DE SAUDE|CENTRO DE SAUDE/UNIDADE BASICA|UNIDADE DE SAUDE DA FAMILIA)"),
        ("sau_estab_pronto_atendimento", "Pronto atendimento e pronto-socorro",
         r"^(PRONTO ATENDIMENTO|PRONTO SOCORRO GERAL|PRONTO SOCORRO ESPECIALIZADO)"),
    ]
    for id_, nome, pad in grupos:
        ops = opcoes(f, "STipo_de_Estabelecimento", pad)
        tipos = [n for a, n in f["STipo_de_Estabelecimento"] if a in ops]
        ind(id_, nome, "saude", "social", "estabelecimentos", fonte, base + d, "CNES — Estabelecimentos por tipo (estabsp.def)",
            f"Tipos de estabelecimento: {'; '.join(tipos)}; competências de dezembro (ano corrente: {ult}).", lim,
            tn_anos(tn(d, f, "Ano/mês_compet.", "Quantidade", arqs, {"STipo_de_Estabelecimento": ops})), nd=0)
    ind("sau_estab_total", "Estabelecimentos de saúde cadastrados (todos os tipos)", "saude", "social", "estabelecimentos",
        fonte, base + d, "CNES — Estabelecimentos por tipo (estabsp.def)",
        f"Todos os tipos, competências de dezembro (ano corrente: {ult}).",
        lim + " Inclui consultórios isolados, cuja inscrição cresceu por exigência cadastral.",
        tn_anos(tn(d, f, "Ano/mês_compet.", "Quantidade", arqs)), nd=0)

    # profissionais (indivíduos)
    d = "cnes/cnv/prid02sp.def"
    f = tn_form(d)
    arqs, ult = arquivos_dezembro(f)
    med = [a for a, n in f["SMédicos"] if a != "TODAS_AS_CATEGORIAS__"]
    enf = opcoes(f, "SOcupações_de_Nível_Superior", r"enfermeir")
    limp = lim + " Conta o profissional no município do estabelecimento (quem atua em dois municípios aparece nos dois)."
    medicos = tn_anos(tn(d, f, "Ano/mês_compet.", "Quantidade", arqs, {"SMédicos": med}))
    enferm = tn_anos(tn(d, f, "Ano/mês_compet.", "Quantidade", arqs, {"SOcupações_de_Nível_Superior": enf}))
    tab = "CNES — Recursos Humanos — Profissionais — Indivíduos — CBO 2002 (prid02sp.def)"
    ind("sau_medicos", "Médicos (indivíduos) com vínculo em estabelecimento do município", "saude", "social", "profissionais",
        fonte, base + d, tab, f"Seleção de todas as {len(med)} categorias do filtro 'Médicos'; competências de dezembro (ano corrente: {ult}).",
        limp, medicos, nd=0)
    ind("sau_enfermeiros", "Enfermeiros (indivíduos) com vínculo em estabelecimento do município", "saude", "social",
        "profissionais", fonte, base + d, tab,
        f"Seleção das {len(enf)} ocupações de nível superior com 'enfermeiro' no nome; competências de dezembro (ano corrente: {ult}).",
        limp + " Não inclui técnicos e auxiliares de enfermagem.", enferm, nd=0)
    ind("sau_medicos_por_mil_hab", "Médicos por mil habitantes", "saude", "social", "médicos por 1.000 hab.",
        fonte + "; Fundação SEADE — estimativas populacionais", base + d, tab + " ÷ população SEADE",
        "Médicos em dezembro ÷ população estimada do mesmo ano × 1.000.", limp, por_mil(medicos), nd=2)
    ind("sau_enfermeiros_por_mil_hab", "Enfermeiros por mil habitantes", "saude", "social", "enfermeiros por 1.000 hab.",
        fonte + "; Fundação SEADE — estimativas populacionais", base + d, tab + " ÷ população SEADE",
        "Enfermeiros em dezembro ÷ população estimada do mesmo ano × 1.000.", limp, por_mil(enferm), nd=2)


def tn_por_ano_atendimento(defp: str, form: dict, incremento: str, filtros: dict | None = None, bloco: int = 72) -> dict:
    """Soma, por ano de atendimento, todas as competências de processamento (em blocos de arquivos)."""
    arqs = [a for a, _ in form["Arquivos"]]
    tot = defaultdict(lambda: defaultdict(float))
    for i in range(0, len(arqs), bloco):
        for c, d in tn_anos(tn(defp, form, "Ano_atendimento", incremento, arqs[i:i + bloco], filtros)).items():
            for a, v in d.items():
                tot[c][a] += v
    return tot


def datasus_sih():
    fonte = "DATASUS — Sistema de Informações Hospitalares do SUS (SIH/SUS), TabNet"
    base = "http://tabnet.datasus.gov.br/cgi/deftohtm.exe?"
    d = "sih/cnv/nrsp.def"
    f = tn_form(d)
    ini = int("20" + re.search(r"(\d{2})\d{2}\.dbf", f["Arquivos"][-1][0]).group(1))
    ult_nome = f["Arquivos"][0][1]
    fim = int(ult_nome.split("/")[1]) - 1   # o ano da última competência está incompleto

    def corta(s):
        return {c: {a: v for a, v in d_.items() if ini <= a <= fim} for c, d_ in s.items()}

    met = (f"Internações por município de residência e ano de atendimento, somando todas as competências de processamento "
           f"de jan/{ini} a {ult_nome}; o ano de {fim + 1} (incompleto) foi descartado.")
    lim = ("Só internações pagas pelo SUS (AIH aprovadas); internações particulares e de planos de saúde não entram; "
           "mudanças de oferta hospitalar alteram o número sem mudar a morbidade.")
    total = corta(tn_por_ano_atendimento(d, f, "Internações"))
    ind("sau_internacoes_sus", "Internações SUS de residentes (todas as causas)", "saude", "social", "internações/ano",
        fonte, base + d, "SIH/SUS — Morbidade hospitalar por local de residência (nrsp.def)", met, lim, total, nd=0)
    ind("sau_internacoes_sus_por_mil_hab", "Internações SUS de residentes por mil habitantes", "saude", "social",
        "internações por 1.000 hab.", fonte + "; Fundação SEADE — estimativas populacionais", base + d,
        "SIH/SUS nrsp.def ÷ população SEADE", met + " Dividido pela população estimada do ano × 1.000.", lim,
        por_mil(total), nd=1)
    for id_, nome, pad, vec in (
        ("sau_internacoes_respiratorias", "Internações SUS por doenças do aparelho respiratório (CID-10 cap. X)", r"^X\.\s", "saude"),
        ("sau_internacoes_lesoes_causas_externas",
         "Internações SUS por lesões, envenenamentos e outras consequências de causas externas (CID-10 cap. XIX)", r"^XIX\.", "saude"),
        ("sau_internacoes_gravidez_parto", "Internações SUS por gravidez, parto e puerpério (CID-10 cap. XV)", r"^XV\.", "saude"),
    ):
        ops = opcoes(f, "SCapítulo_CID-10", pad)
        s = corta(tn_por_ano_atendimento(d, f, "Internações", {"SCapítulo_CID-10": ops}))
        ind(id_, nome, vec, "social", "internações/ano", fonte, base + d,
            "SIH/SUS — Morbidade hospitalar por local de residência (nrsp.def)",
            met + f" Filtro: capítulo CID-10 {[n for a, n in f['SCapítulo_CID-10'] if a in ops][0]}.", lim, s, nd=0)
        if "respiratorias" in id_:
            ind(id_ + "_por_mil_hab", nome + " por mil habitantes", vec, "social", "internações por 1.000 hab.",
                fonte + "; Fundação SEADE — estimativas populacionais", base + d, "SIH/SUS nrsp.def ÷ população SEADE",
                met + " Dividido pela população estimada do ano × 1.000.",
                lim + " 2020–2022 sofrem o efeito da COVID-19 (codificada em outro capítulo) sobre a ocupação hospitalar.",
                por_mil(s), nd=2)

    # causas externas por grande grupo: acidentes de transporte
    d = "sih/cnv/frsp.def"
    f = tn_form(d)
    ini2 = int("20" + re.search(r"(\d{2})\d{2}\.dbf", f["Arquivos"][-1][0]).group(1))
    fim2 = int(f["Arquivos"][0][1].split("/")[1]) - 1
    ops = opcoes(f, "SGrande_Grup_Causas", r"^V01-V99")
    s = tn_por_ano_atendimento(d, f, "Internações", {"SGrande_Grup_Causas": ops})
    s = {c: {a: v for a, v in d_.items() if ini2 <= a <= fim2} for c, d_ in s.items()}
    ind("sau_internacoes_acidentes_transporte", "Internações SUS por acidentes de transporte (CID-10 V01–V99)", "malha_viaria",
        "social", "internações/ano", fonte, base + d,
        "SIH/SUS — Morbidade hospitalar por causas externas, por local de residência (frsp.def)",
        f"Internações por município de residência e ano de atendimento, grande grupo de causas V01–V99, competências de jan/{ini2} a "
        f"{f['Arquivos'][0][1]}; ano incompleto descartado.",
        lim + " Depende do preenchimento do diagnóstico secundário (causa externa) na AIH.", s, nd=0)
    lacuna("Internações por acidente de trabalho em série longa",
           "O SIH/TabNet não tem variável de acidente de trabalho tabulável por município; a série disponível é a do SINAN "
           "(notificações de acidente de trabalho), já em indicadores.json apenas de 2020 em diante (pacote local).",
           "TabNet > Epidemiológicas e Morbidade > Doenças e Agravos de Notificação (SINAN) > Acidente de trabalho, por município de "
           "notificação e ano (2007+); ou AEAT/INSS (CAT por município: https://www.gov.br/previdencia/pt-br/assuntos/previdencia-social/saude-e-seguranca-do-trabalhador/acidente_trabalho_incapacidade).")


def datasus_sim():
    fonte = "DATASUS — Sistema de Informações sobre Mortalidade (SIM), TabNet"
    base = "http://tabnet.datasus.gov.br/cgi/deftohtm.exe?"
    d = "sim/cnv/ext10sp.def"
    f = tn_form(d)
    arqs = [a for a, _ in f["Arquivos"]]
    lim = ("Municípios pequenos têm poucos óbitos por ano: a série oscila por acaso e deve ser lida em médias de período; "
           "os anos mais recentes são preliminares.")
    for id_, nome, pad, vec in (
        ("soc_obitos_acidentes_transporte", "Óbitos de residentes por acidentes de transporte (CID-10 V01–V99)", r"^V01-V99", "malha_viaria"),
        ("soc_obitos_agressoes", "Óbitos de residentes por agressões (CID-10 X85–Y09)", r"^X85-Y09", "comunidades"),
    ):
        ops = opcoes(f, "SGrande_Grupo_CID10", pad)
        s = tn_anos(tn(d, f, "Ano_do_Óbito", "Óbitos_p/Residênc", arqs, {"SGrande_Grupo_CID10": ops}))
        s = {c: {a: v for a, v in d_.items() if 2000 <= a < ANO_ATUAL} for c, d_ in s.items()}
        ind(id_, nome, vec, "social", "óbitos/ano", fonte, base + d, "SIM — Óbitos por causas externas (ext10sp.def)",
            "Óbitos por município de residência e ano do óbito, filtrando o grande grupo de causas da CID-10.", lim, s, nd=0)


def seade_mortalidade_infantil():
    p = seade("mortalidade-infantil", "obitosinfantis_periodo.csv")
    ob, nv = defaultdict(dict), defaultdict(dict)
    for r in le_csv(p, enc="latin1"):
        c = r["cod_ibge"]
        if c not in SET7:
            continue
        chaves = list(r)
        o, n = num(r[chaves[2]]), num(r[chaves[-1]])
        if o is not None:
            ob[c][int(r["ano"])] = o
        if n is not None:
            nv[c][int(r["ano"])] = n
    fonte = "Fundação SEADE — Mortalidade infantil (estatísticas vitais do registro civil)"
    url = SEADE_URL + "mortalidade-infantil"
    ind("sau_nascidos_vivos", "Nascidos vivos de mães residentes", "saude", "social", "nascimentos/ano", fonte, url,
        "obitosinfantis_periodo.csv", "Coluna 'nascidos vivos (por local de residência)'.",
        "Pressiona a demanda por maternidade, UBS e creche nos anos seguintes; não distingue famílias recém-chegadas.", nv, nd=0, arquivo=p)
    ind("sau_obitos_infantis", "Óbitos de menores de 1 ano (residentes)", "saude", "social", "óbitos/ano", fonte, url,
        "obitosinfantis_periodo.csv", "Coluna 'obitos menores de 1 Ano', por município de residência e ano de ocorrência.",
        "Contagens muito pequenas na maioria dos municípios; ler em médias de período.", ob, nd=0, arquivo=p)
    ind("sau_mortalidade_infantil", "Taxa de mortalidade infantil", "saude", "social", "óbitos por 1.000 nascidos vivos", fonte, url,
        "obitosinfantis_periodo.csv", "Óbitos de menores de 1 ano ÷ nascidos vivos do mesmo ano × 1.000.",
        "Instável em municípios com menos de ~500 nascimentos/ano (um óbito muda a taxa em vários pontos).",
        razao(ob, nv, 1000.0), nd=1, arquivo=p)


# --------------------------------------------------------------------------
# 2. INEP — Censo Escolar (microdados por escola: contagens já agregadas)
# --------------------------------------------------------------------------
INEP_URL = "https://download.inep.gov.br/dados_abertos/microdados_censo_escolar_{ano}.zip"
ETAPAS = [("creche", "creche", "INF_CRE"), ("pre_escola", "pré-escola", "INF_PRE"),
          ("fundamental", "ensino fundamental", "FUND"), ("medio", "ensino médio", "MED")]
REDES = {1: "federal", 2: "estadual", 3: "municipal", 4: "privada"}


def inep_ano(ano: int) -> dict | None:
    """Agrega um ano do Censo Escolar: {mun: {chave: valor}}. Guarda o agregado no cache."""
    chave = CACHE / f"s09_inep_{ano}_{CHAVE_MUN}.json"
    if chave.exists():
        return json.loads(chave.read_text())
    try:
        z = baixa(INEP_URL.format(ano=ano), SOCIAL / "inep" / f"microdados_censo_escolar_{ano}.zip")
    except RuntimeError:
        return None
    import pandas as pd
    zf = zipfile.ZipFile(z)
    nome = next(n for n in zf.namelist() if re.search(r"microdados_ed_basica_\d{4}\.csv$", n, flags=re.I))
    cols = ["CO_MUNICIPIO", "TP_DEPENDENCIA", "TP_SITUACAO_FUNCIONAMENTO", "QT_MAT_BAS"]
    cols += [f"QT_MAT_{s}" for _, _, s in ETAPAS] + [f"QT_TUR_{s}" for _, _, s in ETAPAS]
    with zf.open(nome) as fh:
        cab = io.TextIOWrapper(fh, encoding="latin1").readline().strip().split(";")
    usar = [c for c in cols if c in cab]
    partes = []
    with zf.open(nome) as fh:
        for df in pd.read_csv(fh, sep=";", encoding="latin1", usecols=usar, dtype=str, chunksize=100_000):
            partes.append(df[df["CO_MUNICIPIO"].isin(SET7)])
    df = pd.concat(partes)
    for c in usar:
        if c != "CO_MUNICIPIO":
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df = df[df["TP_SITUACAO_FUNCIONAMENTO"] == 1]
    out = {}
    for cod, g in df.groupby("CO_MUNICIPIO"):
        d = {"escolas_total": int((g["QT_MAT_BAS"] > 0).sum())}
        for id_, _, s in ETAPAS:
            if f"QT_MAT_{s}" not in g:
                continue
            d[f"mat_{id_}"] = float(g[f"QT_MAT_{s}"].sum())
            d[f"esc_{id_}"] = int((g[f"QT_MAT_{s}"] > 0).sum())
            if f"QT_TUR_{s}" in g:
                d[f"tur_{id_}"] = float(g[f"QT_TUR_{s}"].sum())
            for dep, rede in REDES.items():
                d[f"mat_{id_}_{rede}"] = float(g.loc[g["TP_DEPENDENCIA"] == dep, f"QT_MAT_{s}"].sum())
        out[cod] = d
    chave.write_text(json.dumps(out))
    return out


def educacao():
    fonte = "INEP — Censo Escolar da Educação Básica, microdados (tabela de escolas)"
    url = "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/censo-escolar"
    series = defaultdict(lambda: defaultdict(dict))
    anos_ok, faltam = [], []
    for ano in range(2007, ANO_ATUAL + 1):
        ag = inep_ano(ano)
        if ag is None:
            faltam.append(ano)
            continue
        anos_ok.append(ano)
        for cod in CODES:   # município sem escola ativa na etapa = zero matrículas (dado, não lacuna)
            d = ag.get(cod, {})
            for k in set(k for v in ag.values() for k in v):
                series[k][cod][ano] = d.get(k, 0)
        log(f"   censo escolar {ano}: {len(ag)} municípios")
    if not anos_ok:
        raise RuntimeError("nenhum ano do Censo Escolar pôde ser baixado")
    tab = f"microdados_ed_basica_AAAA.csv ({anos_ok[0]}–{anos_ok[-1]})"
    lim = ("Matrícula na data de referência do Censo Escolar (última quarta-feira de maio), no município da ESCOLA — "
           "não mede demanda nem fila; alunos que estudam em município vizinho contam lá.")
    met = "Soma, por município da escola, das escolas em atividade (TP_SITUACAO_FUNCIONAMENTO = 1); coluna "
    for id_, rot, s in ETAPAS:
        ind(f"edu_matriculas_{id_}", f"Matrículas em {rot} (todas as redes)", "servicos_publicos", "social", "matrículas",
            fonte, url, tab, met + f"QT_MAT_{s}.", lim, series[f"mat_{id_}"], nd=0)
        for rede in REDES.values():
            s_rede = series.get(f"mat_{id_}_{rede}", {})
            if not any(v for d in s_rede.values() for v in d.values()):
                continue   # rede inexistente na etapa em todos os municípios e anos
            if rede == "federal":
                continue
            ind(f"edu_matriculas_{id_}_{rede}", f"Matrículas em {rot} — rede {rede}", "servicos_publicos", "social",
                "matrículas", fonte, url, tab,
                met + f"QT_MAT_{s}, escolas com TP_DEPENDENCIA = {[k for k, v in REDES.items() if v == rede][0]} ({rede}).",
                lim + (" A rede privada inclui creches conveniadas com a prefeitura." if rede == "privada" else ""), s_rede, nd=0)
        ind(f"edu_escolas_{id_}", f"Escolas com matrículas em {rot}", "servicos_publicos", "social", "escolas", fonte, url, tab,
            f"Número de escolas em atividade com QT_MAT_{s} > 0.", lim + " Uma mesma escola pode ofertar várias etapas.",
            series[f"esc_{id_}"], nd=0)
        ind(f"edu_turmas_{id_}", f"Turmas de {rot}", "servicos_publicos", "social", "turmas", fonte, url, tab,
            met + f"QT_TUR_{s}.", lim, series[f"tur_{id_}"], nd=0)
        ind(f"edu_alunos_por_turma_{id_}", f"Alunos por turma em {rot}", "servicos_publicos", "social", "matrículas por turma",
            fonte, url, tab, f"QT_MAT_{s} ÷ QT_TUR_{s} no município.",
            lim + " Média municipal: esconde turmas superlotadas em bairros específicos.",
            razao(series[f"mat_{id_}"], series[f"tur_{id_}"], 1.0), nd=1)
    ind("edu_escolas_total", "Escolas de educação básica em atividade com matrículas", "servicos_publicos", "social", "escolas",
        fonte, url, tab, "Número de escolas em atividade com QT_MAT_BAS > 0.", lim, series["escolas_total"], nd=0)

    # creche ÷ crianças de 0 a 4 (anual, estimativa SEADE)
    ind("edu_creche_por_100_criancas_0a4", "Matrículas em creche por 100 crianças de 0 a 4 anos (anual)", "servicos_publicos",
        "social", "matrículas por 100 crianças de 0–4", fonte + "; Fundação SEADE — estimativas populacionais por faixa etária",
        url, tab + " ÷ estimativa_pop_idade_sexo_esp.csv",
        "Matrículas em creche (QT_MAT_INF_CRE) ÷ população estimada de 0 a 4 anos do mesmo ano × 100.",
        "NÃO é a taxa de atendimento em creche: o denominador inclui a criança de 4 anos (público da pré-escola), o que rebaixa o valor "
        "em cerca de um quinto; serve para acompanhar a tendência ano a ano entre os Censos. Denominador é estimativa.",
        razao(series["mat_creche"], POP04, 100.0), nd=1)

    # taxa de atendimento em creche = matrículas ÷ população de 0–3 anos (Censos 2010 e 2022)
    p10 = sidra(1378, "93", {"1": "0", "2": "0", "287": "6557,6558,6559,6560", "455": "0"}, "2010")
    p22 = sidra(9514, "93", {"2": "6794", "287": "6557,6558,6559,6560", "286": "113635"}, "2022")
    pop03 = defaultdict(lambda: defaultdict(float))
    conta = Counter()
    for r in p10 + p22:
        pop03[r["loc"]][r["ano"]] += r["valor"]
        conta[(r["loc"], r["ano"])] += 1
    pop03 = {c: {a: v for a, v in d.items() if conta[(c, a)] == 4} for c, d in pop03.items()}
    ind("edu_pop_0a3_censo", "População de 0 a 3 anos (Censos 2010 e 2022)", "servicos_publicos", "social", "crianças",
        "IBGE — Censos Demográficos 2010 e 2022", "https://sidra.ibge.gov.br/tabela/9514", "SIDRA 1378 (2010) e 9514 (2022)",
        "Soma das idades simples 'menos de 1 ano', 1, 2 e 3 anos.", "Só nos anos censitários.", pop03, nd=0)
    ind("edu_creche_taxa_atendimento", "Taxa de atendimento em creche (matrículas ÷ população de 0 a 3 anos)",
        "servicos_publicos", "social", "% das crianças de 0–3 anos",
        fonte + "; IBGE — Censos Demográficos 2010 e 2022", url, tab + "; SIDRA 1378 e 9514",
        "Matrículas em creche do Censo Escolar do ano censitário ÷ população de 0 a 3 anos do Censo Demográfico × 100 (2010 e 2022).",
        "Só dois pontos; matrícula pelo município da escola e população pelo de residência; crianças de 4 anos ainda em creche inflam "
        "levemente o numerador; a meta 1 do PNE é 50%. Não mede fila de espera.",
        razao(series["mat_creche"], pop03, 100.0), nd=1)
    if faltam and [a for a in faltam if a < ANO_ATUAL]:
        lacuna(f"Censo Escolar {', '.join(str(a) for a in faltam if a < ANO_ATUAL)}",
               "microdados ainda não publicados no endereço padrão do INEP na data de acesso.",
               "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/censo-escolar — rodar o script de novo após a publicação.")
    lacuna("Fila de espera por vaga em creche (demanda não atendida)",
           "Não há base pública padronizada: o Censo Escolar registra só matrículas; a lista de espera, quando existe, é publicada "
           "por cada prefeitura (Lei federal 14.685/2023 obriga a divulgação, sem padrão nem repositório nacional).",
           "Pedir por e-SIC/LAI às Secretarias Municipais de Educação de Lençóis Paulista, Macatuba, Pederneiras, Agudos e Borebi a "
           "lista de espera por creche em 31/dez de cada ano (2015–2025); conferir também os portais de transparência municipais e "
           "ações do Ministério Público/Defensoria sobre vagas em creche.")


# --------------------------------------------------------------------------
# SIDRA/IBGE
# --------------------------------------------------------------------------
def sidra(tabela: int, variaveis: str, classif: dict | None = None, periodos: str = "all",
          nivel: str = "n6", locais: str | None = None) -> list[dict]:
    """Consulta a API SIDRA: registros {loc, var, ano, periodo, valor, cats{classificação: código}}.

    '-' (zero do IBGE) vira 0; '...', '..' e 'X' (indisponível/sigilo) são descartados.
    """
    def uma(locs: str) -> list:
        url = f"https://apisidra.ibge.gov.br/values/t/{tabela}/{nivel}/{locs}/v/{variaveis}/p/{periodos}"
        for c, cats in (classif or {}).items():
            url += f"/c{c}/{cats}"
        return fetch_json(url, timeout=240)

    if locais is None and nivel == "n6":
        dados = []
        for i in range(0, len(CODES), 14):
            parte = uma(",".join(CODES[i:i + 14]))
            dados += parte if not dados else parte[1:]
    else:
        dados = uma(locais or "all")
    if not dados or not isinstance(dados, list) or len(dados) < 2:
        return []
    cab = dados[0]
    dim = {v.replace(" (Código)", ""): k for k, v in cab.items() if re.fullmatch(r"D\d+C", k)}
    kvar = dim.get("Variável")
    ktmp = next(dim[n] for n in ("Ano", "Mês", "Trimestre", "Semestre") if n in dim)
    fixos = {"D1C", kvar, ktmp}
    out = []
    for l in dados[1:]:
        v = l.get("V")
        if v in (None, "", "...", "..", "X"):
            continue
        valor = 0.0 if v == "-" else num(v)
        if valor is None:
            continue
        out.append({"loc": l["D1C"], "var": l[kvar], "ano": int(str(l[ktmp])[:4]), "periodo": str(l[ktmp]),
                    "valor": valor, "cats": {n: l[k] for n, k in dim.items() if k not in fixos}})
    return out


def pega(regs: list[dict], var, cat=None) -> dict:
    """{mun: {ano: valor}} da variável `var` e, se dado, da categoria `cat` (código) em qualquer classificação."""
    s = defaultdict(dict)
    for r in regs:
        if r["var"] == str(var) and (cat is None or str(cat) in r["cats"].values()):
            s[r["loc"]][r["ano"]] = r["valor"]
    return s


def junta(*ss: dict) -> dict:
    out = defaultdict(dict)
    for s in ss:
        for c, d in s.items():
            out[c].update(d)
    return out


IPCA: dict = {}   # média anual do número-índice


def ipca_anual():
    if IPCA:
        return IPCA
    regs = sidra(1737, "2266", None, "all", "n1", "all")
    mes = defaultdict(list)
    for r in regs:
        mes[r["ano"]].append(r["valor"])
    IPCA.update({a: sum(v) / len(v) for a, v in mes.items() if len(v) == 12})
    return IPCA


def deflaciona(s: dict, base: int) -> dict:
    ip = ipca_anual()
    return {c: {a: v * ip[base] / ip[a] for a, v in d.items() if a in ip} for c, d in s.items()}


# --------------------------------------------------------------------------
# 3. Pressão imobiliária e habitação
# --------------------------------------------------------------------------
SICONFI = "https://apidatalake.tesouro.gov.br/ords/siconfi/tt/dca"


def siconfi():
    itbi, iptu = defaultdict(dict), defaultdict(dict)
    falhas, sem_dca, sem_conta = [], [], []
    for ano in range(2013, ANO_ATUAL):
        anexo = "Anexo I-C" if ano == 2013 else "DCA-Anexo I-C"
        for cod in CODES:
            url = f"{SICONFI}?an_exercicio={ano}&no_anexo={urllib.parse.quote(anexo)}&id_ente={cod}"
            t = time.time()
            try:
                itens = fetch_json(url, timeout=120).get("items", [])
            except Exception as e:
                falhas.append(f"{NOME[cod]} {ano}")
                continue
            if time.time() - t > 0.15:
                time.sleep(0.7)   # a API do Tesouro pede no máximo ~1 requisição por segundo
            if not itens:
                sem_dca.append(f"{NOME[cod]} {ano}")
                continue
            for alvo, pad in ((itbi, r"Inter\s*Vivos"), (iptu, r"Predial e Territorial Urbana")):
                vals = [i["valor"] for i in itens
                        if re.search(pad, i["conta"], flags=re.I) and i["coluna"].startswith("Receitas")
                        and "Dedu" not in i["coluna"] and i["cod_conta"].lstrip("RO").startswith("1.1.1")
                        and not re.search(r"Multa|Juros|D[ií]vida Ativa", i["conta"], flags=re.I) and i["valor"] is not None]
                if vals:
                    alvo[cod][ano] = max(vals)   # conta-mãe do imposto (≥ desdobramentos)
                else:
                    sem_conta.append(f"{NOME[cod]} {ano} ({'ITBI' if alvo is itbi else 'IPTU'})")
        log(f"   Siconfi {ano}: ITBI em {sum(1 for c in itbi if ano in itbi[c])} municípios")
    base = max(ipca_anual())
    fonte = "Tesouro Nacional — Siconfi, Declaração de Contas Anuais (DCA), Anexo I-C (receitas orçamentárias)"
    url = "https://siconfi.tesouro.gov.br/siconfi/pages/public/consulta_finbra/finbra_list.jsf"
    lim_n = "Receita bruta realizada, declarada pela prefeitura; valores correntes."
    lim_itbi = ("O ITBI incide sobre o valor das transmissões onerosas de imóveis: sobe com preço E com número de negócios, e uma única "
                "transação grande (fazenda, área industrial) pode dominar o ano em município pequeno; mudanças de alíquota ou de planta "
                "de valores também alteram a série.")
    met = ("Conta do imposto (principal, sem multas, juros e dívida ativa) na coluna 'Receitas Brutas Realizadas' do Anexo I-C da DCA "
           "de cada exercício, consultada por município na API do Siconfi.")
    metr = f" Deflacionado pela média anual do IPCA (SIDRA 1737), a preços médios de {base}."
    ind("imo_itbi", "Arrecadação de ITBI (valores correntes)", "habitacao", "economico", "R$ correntes", fonte, url,
        "DCA Anexo I-C — Imposto sobre Transmissão 'Inter Vivos' de Bens Imóveis", met, lim_n + " " + lim_itbi, itbi, nd=2)
    ind("imo_itbi_real", f"Arrecadação de ITBI em valores reais (R$ de {base})", "habitacao", "economico", f"R$ de {base}",
        fonte + "; IBGE — IPCA", url, "DCA Anexo I-C; SIDRA 1737", met + metr, lim_itbi, deflaciona(itbi, base), nd=2)
    ind("imo_itbi_real_per_capita", f"ITBI real por habitante (R$ de {base})", "habitacao", "economico", f"R$ de {base} por hab.",
        fonte + "; IBGE — IPCA; Fundação SEADE — população", url, "DCA Anexo I-C; SIDRA 1737; população SEADE",
        met + metr + " Dividido pela população estimada do ano.", lim_itbi, razao(deflaciona(itbi, base), POP, 1.0), nd=2)
    lim_iptu = ("O IPTU reflete a planta genérica de valores e o cadastro imobiliário (novos lotes e construções), além de "
                "campanhas de cobrança e anistias; reage ao mercado com atraso.")
    ind("imo_iptu", "Arrecadação de IPTU (valores correntes)", "habitacao", "economico", "R$ correntes", fonte, url,
        "DCA Anexo I-C — Imposto sobre a Propriedade Predial e Territorial Urbana", met, lim_n + " " + lim_iptu, iptu, nd=2)
    ind("imo_iptu_real", f"Arrecadação de IPTU em valores reais (R$ de {base})", "habitacao", "economico", f"R$ de {base}",
        fonte + "; IBGE — IPCA", url, "DCA Anexo I-C; SIDRA 1737", met + metr, lim_iptu, deflaciona(iptu, base), nd=2)
    if sem_dca:
        lacuna("ITBI/IPTU — exercícios sem DCA no Siconfi",
               f"{len(sem_dca)} combinações município-ano sem declaração homologada na API: {', '.join(sem_dca[:40])}"
               + ("…" if len(sem_dca) > 40 else "") + ".",
               "Consultar o balanço anual no portal de transparência da prefeitura ou o AUDESP/TCE-SP "
               "(https://transparencia.tce.sp.gov.br/) para o exercício.")
    if sem_conta:
        lacuna("ITBI/IPTU — DCA entregue sem a conta do imposto (inconsistência de declaração)",
               f"Em {len(sem_conta)} casos a prefeitura entregou a DCA mas não detalhou o imposto (lançado em 'Outros impostos', em outra "
               f"conta ou omitido): {', '.join(sem_conta)}. O ano fica ausente na série, não é arrecadação zero.",
               "Conferir o balancete de receita do exercício no portal de transparência do município ou no AUDESP/TCE-SP.")
    if falhas:
        lacuna("ITBI/IPTU — consultas ao Siconfi que falharam", f"{len(falhas)} requisições sem resposta: {', '.join(falhas[:30])}.",
               "Rodar o script novamente (as respostas válidas ficam em cache).")
    lacuna("ITBI e IPTU de 2010 a 2012",
           "A API do Siconfi começa no exercício de 2013; os anos anteriores estão no FINBRA antigo, distribuído em bancos Access (.mdb) "
           "por ano, que o pipeline não lê.",
           "Baixar 'FINBRA — Finanças do Brasil — Dados Contábeis dos Municípios' 2010–2012 em "
           "https://www.gov.br/tesouronacional/pt-br/estados-e-municipios/dados-consolidados/finbra-financas-municipais, abrir a tabela "
           "de Receitas Orçamentárias e extrair as colunas ITBI e IPTU dos municípios; alternativa: AUDESP/TCE-SP.")


def censo_habitacao():
    ibge = "https://sidra.ibge.gov.br/tabela/"
    # condição de ocupação
    a10 = sidra(3157, "96", {"63": "95826,1055", "309": "10969", "61": "95827", "67": "10972"}, "2010")
    a22 = sidra(9928, "381", {"137": "13233", "63": "95826,1055", "125": "2932"}, "2022")
    alug = junta(pega(a10, 96, 1055), pega(a22, 381, 1055))
    tot = junta(pega(a10, 96, 95826), pega(a22, 381, 95826))
    f = "IBGE — Censos Demográficos 2010 e 2022"
    lim = ("Só dois pontos (2010 e 2022): não mostra o pico da obra (2019–2021), só o saldo entre censos. 2010 = domicílios particulares "
           "permanentes (resultados preliminares do universo); 2022 = domicílios particulares permanentes ocupados.")
    ind("imo_domicilios_alugados", "Domicílios alugados", "habitacao", "social", "domicílios", f, ibge + "9928",
        "SIDRA 3157 (2010) e 9928 (2022)", "Categoria 'Alugado' da condição de ocupação do domicílio.", lim, alug, nd=0)
    ind("imo_domicilios_alugados_pct", "Domicílios alugados (% dos domicílios ocupados)", "habitacao", "social", "%", f,
        ibge + "9928", "SIDRA 3157 (2010) e 9928 (2022)", "Alugados ÷ total de domicílios particulares permanentes × 100.", lim,
        razao(alug, tot), nd=1)
    # espécie: vagos e uso ocasional
    e10 = sidra(1310, "617", {"3": "9697,90765,90766", "1": "0"}, "2010")
    e22 = sidra(4711, "617", {"3": "9697,60002,60003"}, "2022")
    part = junta(pega(e10, 617, 9697), pega(e22, 617, 9697))
    limv = ("Só dois pontos; 'vago' é o domicílio sem morador na data de referência (inclui imóvel à venda, para alugar ou em obra). "
            "2010 conta domicílios particulares; 2022, particulares permanentes — comparabilidade boa, não perfeita.")
    for id_, nome, c10, c22 in (("imo_domicilios_vagos", "Domicílios particulares vagos", 90766, 60002),
                                ("imo_domicilios_uso_ocasional", "Domicílios particulares de uso ocasional", 90765, 60003)):
        s = junta(pega(e10, 617, c10), pega(e22, 617, c22))
        ind(id_, nome, "habitacao", "social", "domicílios", f, ibge + "4711", "SIDRA 1310 (2010, Sinopse) e 4711 (2022)",
            "Domicílios recenseados por espécie: categoria não ocupado – " + ("vago." if "vagos" in id_ else "uso ocasional."), limv, s, nd=0)
        ind(id_ + "_pct", nome + " (% dos domicílios particulares)", "habitacao", "social", "%", f, ibge + "4711",
            "SIDRA 1310 (2010, Sinopse) e 4711 (2022)", "Categoria ÷ total de domicílios particulares recenseados × 100.", limv,
            razao(s, part), nd=1)
    # favelas / aglomerados subnormais
    f10 = sidra(3379, "744,740", None, "2010")
    f22 = sidra(9883, "9910", None, "2022")
    fav = junta(pega(f10, 744), pega(f22, 9910))
    if fav:
        ind("imo_favelas", "Favelas e comunidades urbanas (2022) / aglomerados subnormais (2010)", "habitacao", "social", "unidades",
            f, ibge + "9883", "SIDRA 3379 (2010) e 9883 (2022)", "Número de aglomerados subnormais (2010) e de favelas e comunidades urbanas (2022).",
            "O conceito e o método de identificação mudaram entre 2010 e 2022 (aumento pode ser de mapeamento); município ausente da "
            "tabela = o IBGE não identificou nenhuma área (não é zero medido).", fav, nd=0)
        dom = pega(f10, 740)
        if dom:
            ind("imo_domicilios_em_aglomerados_2010", "Domicílios em aglomerados subnormais (Censo 2010)", "habitacao", "social",
                "domicílios", "IBGE — Censo Demográfico 2010", ibge + "3379", "SIDRA 3379",
                "Domicílios particulares ocupados em aglomerados subnormais.", "Só 2010 e só municípios com aglomerado identificado.", dom, nd=0)
    sem = [NOME[c] for c in CODES if c not in fav]
    lacuna("Favelas e comunidades urbanas nos demais municípios",
           f"O IBGE não identificou favelas/aglomerados em {len(sem)} dos {len(CODES)} municípios (tabelas 3379 e 9883 só listam municípios "
           "com ocorrência); a precariedade habitacional de cidades pequenas (loteamentos irregulares, cortiços, alojamentos de obra) não é captada.",
           "Planos Locais de Habitação de Interesse Social (PLHIS) e cadastros municipais de núcleos irregulares; Programa Cidade Legal "
           "(SDUH-SP); camada de IPVS por setor em setores_censitarios.geojson como aproximação.")
    lacuna("Valor médio do aluguel (Censo 2010 × 2022)",
           "O Censo 2010 só divulga domicílios alugados por CLASSES de aluguel em salários mínimos (SIDRA 3511, amostra) e o Censo 2022 "
           "ainda não tem tabela municipal de valor do aluguel no SIDRA na data de acesso.",
           "Acompanhar a divulgação da amostra do Censo 2022 (tema Características dos Domicílios) em https://sidra.ibge.gov.br/pesquisa/censo-demografico/demografico-2022; "
           "para 2010, microdados da amostra (variável V2011, valor do aluguel) por área de ponderação.")


def lacunas_imobiliario():
    lacuna("Loteamentos aprovados (GRAPROHAB-SP) por município e ano",
           "O domínio graprohab.sp.gov.br não resolve mais e o portal da Secretaria de Desenvolvimento Urbano e Habitação "
           "(habitacao.sp.gov.br) não oferece base aberta dos certificados; as atas/relatórios são PDFs por reunião.",
           "Pedir via SIC-SP (https://www.sic.sp.gov.br) à SDUH/GRAPROHAB a relação de protocolos e Certificados de Aprovação "
           "2010–2025 com município, nº de lotes/unidades e área; complementar com os decretos municipais de aprovação de loteamento "
           "(Diário Oficial dos municípios) e com os alvarás de construção/habite-se das prefeituras.")
    lacuna("Unidades habitacionais licenciadas (alvarás e habite-se)",
           "Não há base estadual ou federal aberta de alvarás por município pequeno; o dado é da prefeitura.",
           "LAI às Secretarias de Obras/Planejamento de Lençóis Paulista e Macatuba: alvarás de construção e habite-se por ano e tipo "
           "(residencial unifamiliar, multifamiliar, alojamento), 2015–2025.")
    lacuna("Preços de aluguel e de venda de imóveis em série",
           "Não existe fonte pública com série para estes municípios: o FipeZap cobre só capitais e cidades grandes, o IVAR/FGV só "
           "capitais, e o SECOVI-SP não publica o interior por município. Portais de anúncio foram excluídos por decisão metodológica.",
           "Proxies deste arquivo: ITBI real (imo_itbi_real), domicílios alugados e vagos (Censos). Para medida direta: levantamento "
           "primário com imobiliárias locais/CRECI-SP (delegacia de Bauru) ou série de contratos de locação registrados em cartório.")


# --------------------------------------------------------------------------
# 4. Emprego formal
# --------------------------------------------------------------------------
def cempre_secoes():
    def categorias(tabela: int) -> dict:
        meta = fetch_json(f"https://servicodados.ibge.gov.br/api/v3/agregados/{tabela}/metadados", timeout=120)
        return {k["nome"]: str(k["id"]) for cl in meta["classificacoes"] if str(cl["id"]) == "12762" for k in cl["categorias"]}

    fonte = "IBGE — Cadastro Central de Empresas (CEMPRE), unidades locais por seção da CNAE 2.0"
    url = "https://sidra.ibge.gov.br/tabela/9528"
    tab = "SIDRA 6450 (2006–2021) e 9528 (2022+)"
    lim = ("Posição em 31/12, pelo MUNICÍPIO DA UNIDADE LOCAL da empresa: trabalhadores de empreiteiras com CNPJ em outra cidade "
           "(caso típico de grande obra) são contados na sede da empreiteira e ficam fora; o IBGE suprime valores por sigilo quando há "
           "poucas empresas (ano ausente = dado suprimido, não zero); a série de 2022+ usa nova metodologia (eSocial).")
    for letra, rot, pre in (("F", "construção", "emp_construcao"), ("C", "indústrias de transformação", "emp_industria_transf")):
        regs, totais, nome = [], set(), ""
        for t in (6450, 9528):
            cats = categorias(t)
            nome = next(n for n in cats if re.match(rf"^{letra}\s+\D", n))
            totais.add(cats["Total"])
            regs += sidra(t, "706,707,708", {"12762": f"{cats['Total']},{cats[nome]}"})

        def sec(var: int, total: bool = False) -> dict:
            s = defaultdict(dict)
            for r in regs:
                if r["var"] == str(var) and any(v in totais for v in r["cats"].values()) == total:
                    s[r["loc"]][r["ano"]] = r["valor"]
            return s

        po = sec(707)
        ind(f"{pre}_pessoal_ocupado", f"Pessoal ocupado em unidades locais de {rot} (CNAE seção {letra})", "emprego_renda",
            "economico", "pessoas", fonte, url, tab, f"Variável 707 (pessoal ocupado total), categoria '{nome}'.", lim, po, nd=0)
        ind(f"{pre}_assalariados", f"Pessoal ocupado assalariado em {rot} (CNAE seção {letra})", "emprego_renda", "economico",
            "pessoas", fonte, url, tab, f"Variável 708 (pessoal ocupado assalariado), categoria '{nome}'.", lim, sec(708), nd=0)
        ind(f"{pre}_unidades_locais", f"Unidades locais de {rot} (CNAE seção {letra})", "emprego_renda", "economico", "unidades",
            fonte, url, tab, f"Variável 706 (número de unidades locais), categoria '{nome}'.", lim, sec(706), nd=0)
        ind(f"{pre}_pct_ocupados", f"Participação de {rot} no pessoal ocupado total", "emprego_renda", "economico", "%", fonte,
            url, tab, f"Pessoal ocupado da seção {letra} ÷ pessoal ocupado de todas as seções × 100.", lim,
            razao(po, sec(707, total=True)), nd=1)


def caged_seade():
    p = seade("emprego-formal-2021-painel", "base2020atual.csv")
    adm, des = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    admt, dest = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    meses = defaultdict(set)
    with open(p, encoding="latin1") as f:
        for r in csv.DictReader(f, delimiter=";"):
            ano = int(r["competencia"][:4])
            meses[ano].add(r["competencia"][4:6])
            c = DE6.get(r["municipio"])
            if not c:
                continue
            a, d = num(r["admissoes"]) or 0, num(r["desligamentos"]) or 0
            admt[c][ano] += a
            dest[c][ano] += d
            if r["secao"] == "F":
                adm[c][ano] += a
                des[c][ano] += d
    completos = {a for a, m in meses.items() if len(m) == 12}
    parcial = sorted(a for a in meses if a not in completos)

    def so_completos(s):
        return {c: {a: d.get(a, 0.0) for a in completos} for c in CODES for d in [s.get(c, {})]}

    fonte = "Ministério do Trabalho e Emprego — Novo CAGED, base mensal por município e seção CNAE organizada pela Fundação SEADE"
    url = SEADE_URL + "emprego-formal-2021-painel"
    lim = ("Fluxo de vínculos CLT pelo município do ESTABELECIMENTO declarante (não do canteiro de obras nem da residência); "
           "série começa em 2020 (o Novo CAGED não é comparável ao CAGED antigo); declarações fora do prazo revisam os meses recentes"
           + (f"; {', '.join(map(str, parcial))} incompleto(s) e descartado(s)." if parcial else "."))
    met = "Soma dos 12 meses de competência; município sem movimentação no ano = zero."
    a, d = so_completos(adm), so_completos(des)
    ind("emp_caged_construcao_admissoes", "Admissões formais na construção (CNAE seção F)", "emprego_renda", "economico",
        "admissões/ano", fonte, url, "base2020atual.csv", met + " Coluna admissoes, seção F.", lim, a, nd=0, arquivo=p)
    ind("emp_caged_construcao_desligamentos", "Desligamentos formais na construção (CNAE seção F)", "emprego_renda", "economico",
        "desligamentos/ano", fonte, url, "base2020atual.csv", met + " Coluna desligamentos, seção F.", lim, d, nd=0, arquivo=p)
    ind("emp_caged_construcao_saldo", "Saldo de empregos formais na construção (admissões − desligamentos)", "emprego_renda",
        "economico", "vínculos/ano", fonte, url, "base2020atual.csv", met + " Admissões − desligamentos da seção F.", lim,
        {c: {an: a[c][an] - d[c][an] for an in a[c]} for c in a}, nd=0, arquivo=p)
    at, dt = so_completos(admt), so_completos(dest)
    ind("emp_caged_total_saldo", "Saldo de empregos formais (todas as atividades)", "emprego_renda", "economico", "vínculos/ano",
        fonte, url, "base2020atual.csv", met + " Admissões − desligamentos de todas as seções.", lim,
        {c: {an: at[c][an] - dt[c][an] for an in at[c]} for c in at}, nd=0, arquivo=p)
    lacuna("Estoque anual de vínculos formais por setor na RAIS (2010–2025), em especial construção",
           "A série do CEMPRE (emp_construcao_*) cobre 2006–2024 mas conta pelo município da unidade local; a RAIS identificada por "
           "município do estabelecimento está no repositório do SEADE em três arquivos .7z de 200–320 MB (2012–2017, 2018–2021, 2022–2025) "
           "que não foram processados nesta etapa; nem a RAIS nem o CAGED informam o município do canteiro de obras.",
           "Baixar 'Emprego e salário por setor' em https://repositorio.seade.gov.br/dataset/emprego-rais-e-arquivos-auxiliares "
           "(vinculos1217.csv.7z, vinculos1821.csv.7z, vinculos.7z) e somar os vínculos da seção F por município e ano; para o efetivo "
           "real da obra, usar os relatórios de monitoramento do licenciamento (CETESB, processo do EIA-RIMA da expansão 'Projeto Star') "
           "com o histograma de mão de obra mensal.")


# --------------------------------------------------------------------------
# 5. Demais dados sociais
# --------------------------------------------------------------------------
def cadunico_seade():
    url = SEADE_URL + "transferencia-de-renda-painel"
    fonte = "MDS — Cadastro Único e Programa Bolsa Família/Auxílio Brasil, organizado pela Fundação SEADE"
    p = seade("transferencia-de-renda-painel", "bd_cad_pbf.csv")
    regs = le_csv(p, sep=",")
    kref = next(k for k in regs[0] if k.lower().startswith("refer"))
    ult = {}
    for r in regs:   # último mês disponível de cada ano
        if r["Cod_Mun"] in SET7:
            ano, mes = int(r[kref][:4]), r[kref][5:7]
            if (r["Cod_Mun"], ano) not in ult or mes > ult[(r["Cod_Mun"], ano)][0]:
                ult[(r["Cod_Mun"], ano)] = (mes, r)
    fam_cad, fam_ben, pes_ben = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    meses_usados = defaultdict(set)
    for (c, ano), (mes, r) in ult.items():
        meses_usados[ano].add(mes)
        v = num(r.get("Fam_Cad"))
        if v is not None:
            fam_cad[c][ano] = v
        fb = num(r.get("Fam_PBF")) if num(r.get("Fam_PBF")) is not None else num(r.get("Fam_PBF_Aux")) or num(r.get("Fam_Aux"))
        if fb is not None:
            fam_ben[c][ano] = fb
        pb = num(r.get("Pes_PBF")) if num(r.get("Pes_PBF")) is not None else num(r.get("Pes_Aux"))
        if pb is not None:
            pes_ben[c][ano] = pb
    ref = "; ".join(f"{a}: mês {'/'.join(sorted(m))}" for a, m in sorted(meses_usados.items()))
    lim = ("Registro administrativo: cresce com busca ativa e revisões cadastrais (averiguação de 2023), não só com pobreza; "
           "entre nov/2021 e fev/2023 o benefício chamou-se Auxílio Brasil (colunas *_Aux usadas quando a do PBF está vazia).")
    ind("soc_cadunico_familias", "Famílias inscritas no Cadastro Único", "emprego_renda", "social", "famílias", fonte, url,
        "bd_cad_pbf.csv", f"Coluna Fam_Cad no último mês disponível de cada ano ({ref}).", lim, fam_cad, nd=0, arquivo=p)
    ind("soc_pbf_familias", "Famílias beneficiárias do Bolsa Família / Auxílio Brasil", "emprego_renda", "social", "famílias",
        fonte, url, "bd_cad_pbf.csv", "Coluna Fam_PBF (ou Fam_PBF_Aux/Fam_Aux no período do Auxílio Brasil) no último mês disponível de cada ano.",
        lim, fam_ben, nd=0, arquivo=p)
    ind("soc_pbf_pessoas", "Pessoas beneficiárias do Bolsa Família / Auxílio Brasil", "emprego_renda", "social", "pessoas", fonte,
        url, "bd_cad_pbf.csv", "Coluna Pes_PBF (ou Pes_Aux) no último mês disponível de cada ano.", lim, pes_ben, nd=0, arquivo=p)

    p2 = seade("objetivo-estrategico-4-assistencia-social", "oe04_rend_cadunico_meio_sm.csv")
    pes, baixa_r, pct = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    for r in le_csv(p2):
        c = r["cod_ibge"]
        if c in SET7:
            a = int(r["ano"])
            for alvo, k in ((pes, "pes_insc_cadun"), (baixa_r, "pes_rf_ate_meio_sm"), (pct, "perc_rf_ate_meio_sm")):
                v = num(r[k])
                if v is not None:
                    alvo[c][a] = v
    url2 = SEADE_URL + "objetivo-estrategico-4-assistencia-social"
    ind("soc_cadunico_pessoas", "Pessoas inscritas no Cadastro Único", "emprego_renda", "social", "pessoas", fonte, url2,
        "oe04_rend_cadunico_meio_sm.csv", "Coluna pes_insc_cadun, um valor por ano.", lim, pes, nd=0, arquivo=p2)
    ind("soc_cadunico_pessoas_pct_pop", "Pessoas inscritas no Cadastro Único (% da população)", "emprego_renda", "social", "%",
        fonte + "; Fundação SEADE — população", url2, "oe04_rend_cadunico_meio_sm.csv ÷ população SEADE",
        "Pessoas inscritas ÷ população estimada do ano × 100.", lim, razao(pes, POP), nd=1, arquivo=p2)
    ind("soc_cadunico_baixa_renda_pessoas", "Pessoas no Cadastro Único com renda familiar per capita até ½ salário mínimo",
        "emprego_renda", "social", "pessoas", fonte, url2, "oe04_rend_cadunico_meio_sm.csv", "Coluna pes_rf_ate_meio_sm.",
        lim + " O valor real de ½ salário mínimo muda a cada ano.", baixa_r, nd=0, arquivo=p2)
    ind("soc_cadunico_baixa_renda_pct_pop", "Pessoas de baixa renda no Cadastro Único (% da população)", "emprego_renda", "social",
        "%", fonte + "; Fundação SEADE — população", url2, "oe04_rend_cadunico_meio_sm.csv ÷ população SEADE",
        "Pessoas com renda familiar per capita até ½ salário mínimo ÷ população estimada do ano × 100.", lim,
        razao(baixa_r, POP), nd=1, arquivo=p2)
    lacuna("Cadastro Único/Bolsa Família antes de 2013 e renda média declarada no CadÚnico",
           "O serviço de dados do MDS (aplicacoes.mds.gov.br/sagi/servicos/misocial) redireciona para uma página de avisos e não "
           "responde a consultas automáticas; a série do SEADE começa em 2013 (pessoas) e 2018 (famílias e Bolsa Família) e não traz renda média.",
           "VIS DATA 3 (https://aplicacoes.cidadania.gov.br/vis/data3/data-explorer.php) > Cadastro Único > famílias por faixa de "
           "renda e Bolsa Família > famílias beneficiárias, por município e mês, exportando CSV manualmente; ou CECAD 2.0 (exige captcha).")


def ipdm_idhm():
    p = seade("indice-paulista-de-desenvolvimento-municipal-ipdm", "ipdm.csv")
    por_tipo = defaultdict(lambda: defaultdict(dict))
    for r in le_csv(p, enc="latin1"):
        if r["cod_ibge"] in SET7 and num(r["Valor"]) is not None:
            por_tipo[slug(r["Tipo"])][r["cod_ibge"]][int(r["Ano"])] = num(r["Valor"])
    fonte = "Fundação SEADE — Índice Paulista de Desenvolvimento Municipal (IPDM)"
    url = SEADE_URL + "indice-paulista-de-desenvolvimento-municipal-ipdm"
    for tipo, s in sorted(por_tipo.items()):
        rot = {"ipdm": "IPDM — índice sintético", "riqueza": "IPDM — dimensão riqueza", "longevidade": "IPDM — dimensão longevidade",
               "escolaridade": "IPDM — dimensão escolaridade"}.get(tipo, f"IPDM — {tipo}")
        ind(f"soc_ipdm_{tipo}" if tipo != "ipdm" else "soc_ipdm", rot, "comunidades", "social", "índice (0 a 1)", fonte, url,
            "ipdm.csv", f"Coluna Valor para o tipo '{tipo}', série bienal.",
            "Bienal (2014–2024); sucede o IPRS com metodologia própria — não comparar com o IPRS antigo nem com o IDHM.", s, nd=3, arquivo=p)
    # IDHM 2010 (Atlas do Desenvolvimento Humano, distribuído pelo SEADE)
    z = seade("social", "idhm.zip")
    import pyogrio
    pasta = z.parent / "idhm"
    if not (pasta / "IDHM.dbf").exists():
        pasta.mkdir(exist_ok=True)
        zipfile.ZipFile(z).extract("IDHM.dbf", pasta)
    df = pyogrio.read_dataframe(pasta / "IDHM.dbf", read_geometry=False)
    kc = next(c for c in df.columns if slug(c).startswith("cod"))
    for col, id_, rot in (("IDMH", "soc_idhm", "IDHM — Índice de Desenvolvimento Humano Municipal"),
                          ("IDHM_E", "soc_idhm_educacao", "IDHM — dimensão educação"),
                          ("IDHM_L", "soc_idhm_longevidade", "IDHM — dimensão longevidade"),
                          ("IDHM_R", "soc_idhm_renda", "IDHM — dimensão renda")):
        k = next((c for c in df.columns if c.upper() in (col, col.replace("IDMH", "IDHM"))), None)
        if k is None:
            continue
        s = {}
        for _, r in df.iterrows():
            c = str(r[kc]).split(".")[0].strip()[:7]
            if c in SET7 and r[k] is not None and float(r[k]) > 0:
                s[c] = {2010: float(r[k])}
        ind(id_, rot + " (2010)", "comunidades", "social", "índice (0 a 1)",
            "PNUD/IPEA/FJP — Atlas do Desenvolvimento Humano no Brasil 2013 (Censo 2010), distribuído pela Fundação SEADE",
            SEADE_URL + "social", "idhm.zip (IDHM.dbf)", f"Leitura direta da coluna {k} da tabela de atributos.",
            "Um único ano (2010), com duas casas decimais neste arquivo; o IDHM de 2022 ainda não foi publicado e o de 2000 não está aqui.",
            s, nd=3, arquivo=z)
    lacuna("IDHM 2000 e IDHM 2022 municipais",
           "O arquivo do SEADE traz só 2010; o Atlas Brasil publica 1991/2000/2010 em planilha que exige download interativo, e o IDHM "
           "com base no Censo 2022 não havia sido divulgado na data de acesso.",
           "http://www.atlasbrasil.org.br/acervo/biblioteca > 'Base de dados — Municípios (Censos 1991, 2000 e 2010)' (xlsx); colunas IDHM, IDHM_E, IDHM_L, IDHM_R.")
    lacuna("IDH por bairro ou setor (Unidades de Desenvolvimento Humano — UDH)",
           "As UDHs do Atlas Brasil só existem para regiões metropolitanas e aglomerações selecionadas; nenhum dos municípios da área de "
           "estudo tem UDH, logo não há IDH intraurbano.",
           "Usar a camada setores_censitarios.geojson (IPVS/SEADE e Censo 2022 por setor censitário), gerada por s09b_setores.py, como medida "
           "de vulnerabilidade intraurbana.")


def ipvs_municipal():
    grupos_altos = ("alta", "muito_alta")
    p22 = seade("ipvs-populacao-domicilios-e-setores-censitarios", "ipvs_esp.csv")
    tot, alta = defaultdict(float), defaultdict(float)
    for r in le_csv(p22, enc="latin1"):
        if r["cod_ibge"] in SET7:
            v = num(r["n_pessoas"]) or 0
            tot[r["cod_ibge"]] += v
            if slug(r["grupo_ipvs"]).replace("_vulnerabilidade", "") in grupos_altos:
                alta[r["cod_ibge"]] += v
    s22 = {c: {2022: 100 * alta[c] / tot[c]} for c in tot if tot[c]}
    p10 = seade("ipvs2010-base-de-dados", "baseipvs2010.csv")
    t10, a10 = defaultdict(float), defaultdict(float)
    with open(p10, encoding="latin1") as f:
        for r in csv.DictReader(f, delimiter=";"):
            if r["v1"] in SET7 and r["v10"] not in ("0", "", None):
                v = num(r["v14"]) or 0
                t10[r["v1"]] += v
                if r["v10"] in ("5", "6", "7"):
                    a10[r["v1"]] += v
    s10 = {c: {2010: 100 * a10[c] / t10[c]} for c in t10 if t10[c]}
    ind("soc_ipvs_pop_alta_vulnerabilidade_pct", "População em setores de alta ou muito alta vulnerabilidade social (IPVS)",
        "comunidades", "social", "% da população em setores classificados",
        "Fundação SEADE — Índice Paulista de Vulnerabilidade Social (IPVS), edições 2010 e 2022",
        SEADE_URL + "ipvs-populacao-domicilios-e-setores-censitarios", "baseipvs2010.csv (2010) e ipvs_esp.csv (2022)",
        "2010: moradores (v14) dos setores dos grupos 5, 6 e 7 ÷ moradores dos setores classificados; 2022: pessoas dos grupos 'Alta' e "
        "'Muito Alta Vulnerabilidade' ÷ pessoas de todos os grupos.",
        "As duas edições usam malhas de setores e variáveis diferentes (2022 sem renda do Censo): a comparação 2010×2022 é indicativa, "
        "não uma série homogênea; o grupo 7 (alta, rurais) só existe em 2010.", junta(s10, s22), nd=1, arquivo=p22)


def renda_censo():
    r10 = sidra(3974, "3948", {"12085": "100543", "58": "95253"}, "2010")
    r22 = sidra(10295, "13431", {"2": "6794", "86": "95251", "58": "95253"}, "2022")
    s = junta(pega(r10, 3948), pega(r22, 13431))
    f = "IBGE — Censos Demográficos 2010 e 2022"
    lim = ("Conceitos próximos, não idênticos: 2010 = média entre pessoas de 10 anos ou mais com rendimento domiciliar per capita "
           "(amostra, SIDRA 3974); 2022 = média entre todos os moradores de domicílios particulares permanentes ocupados (SIDRA 10295). "
           "Só dois pontos: não mostra o efeito da obra, só o saldo entre censos.")
    ind("soc_renda_domiciliar_pc_censo", "Rendimento domiciliar per capita médio mensal (Censos 2010 e 2022, valores correntes)",
        "emprego_renda", "social", "R$ correntes", f, "https://sidra.ibge.gov.br/tabela/10295", "SIDRA 3974 (2010) e 10295 (2022)",
        "Variável 3948 (2010, total) e 13431 (2022, total).", lim, s, nd=2)
    ind("soc_renda_domiciliar_pc_censo_real", "Rendimento domiciliar per capita médio mensal (Censos 2010 e 2022, R$ de 2022)",
        "emprego_renda", "social", "R$ de 2022", f + "; IBGE — IPCA", "https://sidra.ibge.gov.br/tabela/10295",
        "SIDRA 3974, 10295 e 1737", "Valor de 2010 corrigido pela razão entre as médias anuais do IPCA de 2022 e de 2010.", lim,
        deflaciona(s, 2022), nd=2)


SSP = "https://www.ssp.sp.gov.br/v1/"
SSP_GRUPOS = [
    ("soc_ssp_homicidio_doloso", "Homicídios dolosos (ocorrências)", [r"^HOMIC[IÍ]DIO DOLOSO \(2\)$"], "comunidades"),
    ("soc_ssp_lesao_corporal_dolosa", "Lesões corporais dolosas (ocorrências)", [r"^LES[AÃ]O CORPORAL DOLOSA$"], "comunidades"),
    ("soc_ssp_estupros", "Estupros, inclusive de vulnerável (ocorrências)", [r"^TOTAL DE ESTUPRO"], "comunidades"),
    ("soc_ssp_roubos", "Roubos — outros, de veículo, a banco e de carga (ocorrências)",
     [r"^TOTAL DE ROUBO - OUTROS", r"^ROUBO DE VE[IÍ]CULO$", r"^ROUBO A BANCO$", r"^ROUBO DE CARGA$"], "comunidades"),
    ("soc_ssp_furtos", "Furtos — outros e de veículo (ocorrências)", [r"^FURTO - OUTROS$", r"^FURTO DE VE[IÍ]CULO$"], "comunidades"),
    ("soc_ssp_lesao_culposa_transito", "Lesões corporais culposas por acidente de trânsito (ocorrências)",
     [r"^LES[AÃ]O CORPORAL CULPOSA POR ACIDENTE DE TR[AÂ]NSITO$"], "malha_viaria"),
    ("soc_ssp_homicidio_culposo_transito", "Homicídios culposos por acidente de trânsito (ocorrências)",
     [r"^HOMIC[IÍ]DIO CULPOSO POR ACIDENTE DE TR[AÂ]NSITO$"], "malha_viaria"),
]


def ssp_sp():
    muns = fetch_json(SSP + "Municipios/RecuperaMunicipios", timeout=120)["data"]
    id_ssp = {slug(m["nome"]): m["idMunicipio"] for m in muns}
    series = {g[0]: defaultdict(dict) for g in SSP_GRUPOS}
    sem_id, falhas, parciais = [], [], set()
    for cod in CODES:
        i = id_ssp.get(slug(NOME[cod]))
        if i is None:
            sem_id.append(NOME[cod])
            continue
        base = f"{SSP}OcorrenciasMensais/RecuperaDadosMensaisAgrupados?grupoDelito=6&tipoGrupo=MUNIC%C3%8DPIO&idGrupo={i}"
        try:
            dados = []   # sem o parâmetro `ano` a API só devolve os 4 últimos anos: consulta um a um
            for ano in range(2001, ANO_ATUAL + 1):
                dados += fetch_json(base + f"&ano={ano}", timeout=120)["data"]
        except Exception:
            falhas.append(NOME[cod])
            continue
        for bloco in dados:
            ano = int(bloco["ano"])
            itens = bloco.get("listaDados") or []
            if not itens:
                continue
            if max(int(x.get("publicado") or 0) for x in itens) < 12:
                parciais.add(ano)   # ano sem os 12 meses publicados
                continue
            for id_, _, pads, _ in SSP_GRUPOS:
                usados = [x for x in itens if any(re.search(p, x["delito"]["delito"].strip()) for p in pads)]
                # só soma se todos os delitos do grupo têm os 12 meses (subitens criados no meio do ano ficam de fora)
                if usados and all(int(x.get("publicado") or 0) == 12 for x in usados):
                    series[id_][cod][ano] = sum(x["total"] for x in usados)
    fonte = "Secretaria da Segurança Pública do Estado de São Paulo (SSP-SP) — Estatísticas: dados mensais por município"
    url = "https://www.ssp.sp.gov.br/estatistica/dados-mensais"
    lim = ("Ocorrências REGISTRADAS em boletim, pelo município do fato: sobem com a disposição de registrar (delegacia eletrônica, a partir "
           "de 2013–2020) e caem com subnotificação; a tipificação de estupro mudou em 2009 (Lei 12.015); 2020–2021 têm o efeito do "
           "isolamento da pandemia; contagens pequenas oscilam por acaso."
           + (f" Ano(s) {', '.join(map(str, sorted(parciais)))} sem 12 meses publicados foram descartados." if parciais else ""))
    for id_, nome, pads, vec in SSP_GRUPOS:
        ind(id_, nome, vec, "social", "ocorrências/ano", fonte, url, "API /v1/OcorrenciasMensais (grupo de delitos 6)",
            "Soma dos 12 meses do(s) delito(s) " + "; ".join(p.strip("^$").replace("\\", "") for p in pads) + ", por município.",
            lim, series[id_], nd=0)
    patr = soma(series["soc_ssp_roubos"], series["soc_ssp_furtos"])
    ind("soc_ssp_crimes_patrimonio_por_100mil", "Furtos e roubos por 100 mil habitantes", "comunidades", "social",
        "ocorrências por 100.000 hab.", fonte + "; Fundação SEADE — população", url, "API /v1/OcorrenciasMensais ÷ população SEADE",
        "(Furtos + roubos) ÷ população estimada do ano × 100.000.", lim, por_mil(patr, fator=100000.0), nd=1)
    ind("soc_ssp_lesao_dolosa_por_100mil", "Lesões corporais dolosas por 100 mil habitantes", "comunidades", "social",
        "ocorrências por 100.000 hab.", fonte + "; Fundação SEADE — população", url, "API /v1/OcorrenciasMensais ÷ população SEADE",
        "Lesões corporais dolosas ÷ população estimada do ano × 100.000.", lim,
        por_mil(series["soc_ssp_lesao_corporal_dolosa"], fator=100000.0), nd=1)
    if sem_id or falhas:
        lacuna("SSP-SP — municípios sem série", f"sem correspondência de nome: {sem_id}; consulta falhou: {falhas}.",
               "Conferir o nome em https://www.ssp.sp.gov.br/estatistica/dados-mensais e rodar novamente.")


def frota():
    ids = {"28120": ("soc_frota_veiculos", "Frota de veículos (total)"),
           "28123": ("soc_frota_caminhoes", "Frota de caminhões"),
           "28124": ("soc_frota_caminhoes_trator", "Frota de caminhões-trator (cavalos mecânicos)"),
           "28128": ("soc_frota_motocicletas", "Frota de motocicletas")}
    series = {k: defaultdict(dict) for k in ids}
    for i in range(0, len(CODES), 10):
        locs = "|".join(CODES[i:i + 10])
        d = fetch_json(f"https://servicodados.ibge.gov.br/api/v1/pesquisas/22/periodos/all/indicadores/{'|'.join(ids)}/resultados/{locs}",
                       timeout=180)
        for bloco in d:
            k = str(bloco["id"])
            for r in bloco["res"]:
                c = DE6.get(str(r["localidade"])[:6])
                if c and k in series:
                    for ano, v in r["res"].items():
                        if num(v) is not None:
                            series[k][c][int(ano)] = num(v)
    fonte = "SENATRAN — Frota de veículos por município (posição de dezembro), distribuída pelo IBGE Cidades"
    url = "https://cidades.ibge.gov.br/brasil/sp/pesquisa/22/28120"
    lim = ("Veículos REGISTRADOS (emplacados) no município: não mede o tráfego de passagem nem a frota de empreiteiras e transportadoras "
           "emplacada em outras cidades; inclui veículos fora de circulação não baixados.")
    for k, (id_, nome) in ids.items():
        ind(id_, nome, "malha_viaria", "social", "veículos", fonte, url, f"IBGE Cidades, pesquisa 22, indicador {k}",
            "Leitura direta do indicador por município e ano.", lim, series[k], nd=0)
    ind("soc_frota_por_100_hab", "Veículos registrados por 100 habitantes", "malha_viaria", "social", "veículos por 100 hab.",
        fonte + "; Fundação SEADE — população", url, "IBGE Cidades (pesquisa 22, indicador 28120) ÷ população SEADE",
        "Frota total ÷ população estimada do ano × 100.", lim, razao(series["28120"], POP), nd=1)


def infosiga():
    z = baixa("https://infosiga.detran.sp.gov.br/painel/download/file/dados_infosiga.zip", SOCIAL / "infosiga" / "dados_infosiga.zip")
    chave = CACHE / f"s09_infosiga_{z.stat().st_size}_{CHAVE_MUN}.json"
    if chave.exists():
        ag = json.loads(chave.read_text())
    else:
        ag = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
        tipos = Counter()
        zf = zipfile.ZipFile(z)
        for n in zf.namelist():
            if not re.match(r"sinistros_.*\.csv$", n):   # só a tabela de sinistros (eventos); pessoas e veículos não são lidos
                continue
            with zf.open(n) as fh:
                for r in csv.DictReader(io.TextIOWrapper(fh, encoding="latin1"), delimiter=";"):
                    c = r.get("cod_ibge", "").strip()
                    if c not in SET7 or not (r.get("ano_sinistro") or "").strip().isdigit():
                        continue
                    ano = r["ano_sinistro"].strip()
                    tipo = slug(r.get("tipo_registro", ""))
                    tipos[tipo] += 1
                    d = ag[c][ano]
                    d["registros"] += 1
                    d["tipo_" + tipo] += 1
                    for k in ("fatal", "grave", "leve"):
                        d["vit_" + k] += num(r.get("qtd_gravidade_" + k)) or 0
                    if (num(r.get("qtd_caminhao")) or 0) > 0:
                        d["com_caminhao"] += 1
                        if tipo == "sinistro_fatal":
                            d["fatal_com_caminhao"] += 1
        ag = {c: {a: dict(v) for a, v in d.items()} for c, d in ag.items()}
        chave.write_text(json.dumps(ag))
        log("   tipos de registro:", dict(tipos))
    anos_todos = sorted({int(a) for d in ag.values() for a in d})
    completos = [a for a in anos_todos if 2015 <= a < ANO_ATUAL]

    def serie(campo, ini):
        return {c: {a: ag.get(c, {}).get(str(a), {}).get(campo, 0.0) for a in completos if a >= ini} for c in CODES}

    fonte = "DETRAN-SP — Infosiga SP, dados abertos de sinistros de trânsito"
    url = "https://infosiga.detran.sp.gov.br/"
    lim = ("Sinistros pelo município de OCORRÊNCIA (inclui rodovias que cruzam o município); municípios pequenos têm poucos casos por ano; "
           f"{ANO_ATUAL} (incompleto) descartado. Município sem registro no ano = zero.")
    ind("soc_sinistros_fatais", "Sinistros de trânsito fatais", "malha_viaria", "social", "sinistros/ano", fonte, url,
        "dados_infosiga.zip — sinistros_*.csv", "Contagem de registros com tipo_registro = 'SINISTRO FATAL', por município e ano do sinistro.",
        lim + " Série de fatais desde 2015.", serie("tipo_sinistro_fatal", 2015), nd=0, arquivo=z)
    ind("soc_obitos_transito_infosiga", "Óbitos em sinistros de trânsito", "malha_viaria", "social", "óbitos/ano", fonte, url,
        "dados_infosiga.zip — sinistros_*.csv", "Soma de qtd_gravidade_fatal dos sinistros, por município e ano do sinistro.",
        lim + " Série desde 2015.", serie("vit_fatal", 2015), nd=0, arquivo=z)
    ind("soc_sinistros_nao_fatais", "Sinistros de trânsito não fatais com vítima", "malha_viaria", "social", "sinistros/ano", fonte,
        url, "dados_infosiga.zip — sinistros_*.csv", "Contagem de registros com tipo_registro = 'SINISTRO NAO FATAL'.",
        lim + " Os não fatais só entram na base a partir de 2019.", serie("tipo_sinistro_nao_fatal", 2019), nd=0, arquivo=z)
    ind("soc_vitimas_graves_transito", "Vítimas graves em sinistros de trânsito", "malha_viaria", "social", "vítimas/ano", fonte, url,
        "dados_infosiga.zip — sinistros_*.csv", "Soma de qtd_gravidade_grave dos sinistros.",
        lim + " Disponível a partir de 2019.", serie("vit_grave", 2019), nd=0, arquivo=z)
    ind("soc_sinistros_com_caminhao", "Sinistros de trânsito com caminhão envolvido (fatais e não fatais)", "malha_viaria", "social",
        "sinistros/ano", fonte, url, "dados_infosiga.zip — sinistros_*.csv", "Contagem de sinistros com qtd_caminhao > 0.",
        lim + " Disponível a partir de 2019; proxy do tráfego pesado (obra e, depois, logística de madeira e celulose).",
        serie("com_caminhao", 2019), nd=0, arquivo=z)


# --------------------------------------------------------------------------
# Saída
# --------------------------------------------------------------------------
def resumo(caminho: Path):
    d = json.load(open(caminho))   # valida o JSON gravado
    inds = d["indicadores"]
    log(f"\n{caminho}  ({caminho.stat().st_size / 1e6:.2f} MB) — {len(inds)} indicadores, {len(d['lacunas'])} lacunas")
    for pre, n in sorted(Counter(i["id"].split("_")[0] for i in inds).items()):
        ii = [i for i in inds if i["id"].startswith(pre + "_")]
        anos = [p[0] for i in ii for s in i["series"].values() for p in s]
        log(f"  {pre}_: {n:3d} indicadores, {min(anos)}–{max(anos)}")
    byid = {i["id"]: i for i in inds}
    chaves = ["emp_construcao_pessoal_ocupado", "imo_itbi_real", "edu_matriculas_creche", "edu_creche_taxa_atendimento",
              "sau_leitos_por_mil_hab", "soc_ssp_furtos", "soc_sinistros_nao_fatais"]
    for c in FOCO[:2]:
        log(f"\n  {NOME[c]} ({c})")
        for k in chaves:
            if k in byid and c in byid[k]["series"]:
                s = byid[k]["series"][c]
                log(f"    {k:34s} " + " ".join(f"{a}:{v:,.0f}" if abs(v) >= 100 else f"{a}:{v}" for a, v in s if a >= 2014))


def main():
    log(f"Unidade: {F['id']} — {len(CODES)} municípios; foco: {', '.join(NOME[c] for c in FOCO)}")
    etapa("SEADE — população (denominadores)", populacao_seade)
    etapa("DATASUS/CNES — capacidade instalada", datasus_cnes)
    etapa("DATASUS/SIH — internações por residência", datasus_sih)
    etapa("DATASUS/SIM — óbitos por causas externas", datasus_sim)
    etapa("SEADE — mortalidade infantil e nascidos vivos", seade_mortalidade_infantil)
    etapa("INEP — Censo Escolar", educacao)
    etapa("Tesouro/Siconfi — ITBI e IPTU", siconfi)
    etapa("IBGE/Censos — habitação", censo_habitacao)
    lacunas_imobiliario()
    etapa("IBGE/CEMPRE — emprego por seção CNAE", cempre_secoes)
    etapa("Novo CAGED (SEADE) — construção", caged_seade)
    etapa("SEADE — Cadastro Único e Bolsa Família", cadunico_seade)
    etapa("SEADE — IPDM e IDHM", ipdm_idhm)
    etapa("SEADE — IPVS municipal", ipvs_municipal)
    etapa("IBGE/Censos — renda domiciliar per capita", renda_censo)
    etapa("SSP-SP — ocorrências criminais", ssp_sp)
    etapa("SENATRAN/IBGE — frota", frota)
    etapa("Infosiga-SP — sinistros de trânsito", infosiga)

    ids = [i["id"] for i in INDICADORES]
    assert len(ids) == len(set(ids)), f"ids repetidos: {[k for k, n in Counter(ids).items() if n > 1]}"
    saida = {"gerado_em": HOJE, "municipios": [{"codigo_ibge": c, "nome": NOME[c]} for c in CODES],
             "indicadores": INDICADORES, "lacunas": LACUNAS}
    caminho = OUT / "indicadores_social.json"
    caminho.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")))
    register(F, "indicadores_social", {
        "arquivo": "indicadores_social.json", "n_feicoes": len(INDICADORES), "dimensao": "social",
        "fonte": "DATASUS (CNES, SIH, SIM), INEP (Censo Escolar), Tesouro Nacional (Siconfi), IBGE (Censos, CEMPRE, IPCA, Cidades), "
                 "Fundação SEADE, SSP-SP, DETRAN-SP (Infosiga), MTE (Novo CAGED)",
        "descricao": "Séries municipais anuais de capacidade de suporte social (saúde, educação, habitação/pressão imobiliária, "
                     "emprego, assistência, segurança e trânsito) para a AIC.",
        "n_lacunas": len(LACUNAS), "script": "pipeline/s09_social.py",
    })
    resumo(caminho)


if __name__ == "__main__":
    main()
