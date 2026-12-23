"""Etapa 5b — catálogo legal ampliado: Constituição, leis e decretos federais e de SP, atos de órgãos
ambientais e sociais, tratados e jurisprudência (repositório ctresb/leis, conversão de fontes oficiais),
somados às normas municipais coletadas pelo pesquisador.

Cada norma é classificada em duas dimensões — AUTOMATICAMENTE, por expressões regulares na ementa:
  funcoes  = o que a norma exige ou institui (limiar, dever, direito, participação, sanção, ...)
  usuarios = quem pode acioná-la (órgão ambiental, comunidade/Ministério Público, empresa, município/comitê)
É triagem: não substitui leitura jurídica nem verificação de vigência no Diário Oficial."""
import csv, json, re, unicodedata, collections
from pathlib import Path
from common import *

f = facility(); out = out_dir(f)
REPO = RAW / "leis_repo" / "leis"
MUNI = f"{EXT}/[2026] DOUTORADO/01. DADOS SECUNDÁRIOS/03. LEIS/dados_coletados/indice_geral_leis.csv"
GH = "https://github.com/ctresb/leis/blob/main/"
csv.field_size_limit(10**9)


def norm(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


AMB = re.compile(r"meio ambiente|ambient|ecolog|florest|\bflora\b|\bfauna\b|biodivers|unidades? de conservacao|parque (nacional|estadual)|estacao ecologica|area de protecao|"
                 r"reserva (biologica|extrativista|legal|particular)|mata atlantica|\bcerrado\b|desmat|queimad|incendios? florestais?|recursos hidricos|bacias? hidrografic|"
                 r"aguas? (subterranea|superficia)|manancia|outorga (de|do|pelo|para)( direito de)? uso (de|dos|da) (recursos hidricos|agua)|saneamento|esgot|residuo|\blixo\b|aterro|poluic|emiss(ao|oes) (de|atmosferic)|qualidade do ar|agrotoxic|"
                 r"mudancas? (do clima|climatic)|\bclima\b|carbono|efeito estufa|licenciamento|impacto ambiental|zoneamento|uso do solo|parcelamento do solo|mineracao|barrage|"
                 r"defesa civil|desastre|eucalipt|celulose|cana-de-acucar|queima da palha|aquifer|irrigac|biocombust|protecao (de|a) vegetacao|area de preservacao|"
                 r"corpos? (d'agua|de agua|hidricos?)|efluente|produtos perigosos|substancias? perigosas?|ruido")
SOC = re.compile(r"indigena|quilombol|povos e comunidades tradicionais|comunidades tradicionais|assentamento|reforma agraria|agricultura familiar|trabalho (escravo|infantil|forcado)|"
                 r"seguranca (e saude )?(do|no) trabalh|saude (publica|do trabalhador)|sistema unico de saude|vigilancia (sanitaria|em saude)|\bcreche|educacao (infantil|basica)|"
                 r"habitac|moradia|regularizacao fundiaria|assistencia social|direitos humanos|crianca e (do )?adolescente|estatuto d[ao] (idos|crianc|cidade|igualdade)|"
                 r"pessoas? com deficiencia|igualdade racial|violencia contra|consulta previa|audiencias? publicas?|participacao (social|popular)|acesso a informacao|"
                 r"patrimonio (cultural|historico|arqueologico)|tombamento|mobilidade urbana|vulnerab|atingidos por barragens|deslocamento|reassentamento|renda basica|seguranca alimentar")
RUIDO = re.compile(r"\babre (ao|aos|a|credito)|credito (suplementar|especial|extraordinario|adicional)|\bdenomina|da denominacao|declara de utilidade publica|institui o dia|"
                   r"dia (nacional|estadual|municipal) d|semana (nacional|estadual|municipal)|concede (uma )?(pensao|titulo|aposentadoria)|pensao especial|\bnomeia|\bexonera|\bdesigna|altera a denominacao|"
                   r"autoriza a fazenda do estado|plano plurianual|diretrizes orcamentarias|\borcamento\b|quadro de pessoal|\bcargos?\b|vencimentos|gratificac|\breajust|"
                   r"\bdispensa\b|afastamento do pais|diarias|redistribu|extrato de|aviso de|licitac|pregao|\bremocao\b|titulo de cidadao|medalha|\bcomenda|"
                   r"radiodifus|radiocomunic|servico de radio|televisao|telecomunic|para pesquisar|para lavrar|autorizacao de pesquisa|concessao de lavra|a lavrar|a pesquisar|"
                   r"aproveitamento d[ae] energia hidraulica|funcionar como empresa de mineracao|desapropriac|autoriza o empenho|transferencia de recursos|situacao de emergencia|"
                   r"estado de calamidade|reconhece o projeto de assentamento|prorroga o prazo|homologa o resultado|torna public|autoriza a transferencia|imissao na posse|"
                   r"autoriza (o|a) .{0,80}a funcionar|cidadao brasileiro|concede (a|ao|as|aos) .{0,90}(autorizacao|concessao|permissao)|renova a concessao|"
                   r"aprova o ato que|outorga (concessao|permissao|autorizacao)|transforma a permissao|declara caduc|retifica|direito de lavrar|enquadramento d(os|e) (servidores|cargos|pessoal)|"
                   r"emissao de titulos|divida publica|fundo de assistencia social do palacio|doacao de (materiais|veiculos|bens)|conta vinculada do fgts|direitos autorais|contrato(s)? bancario")
NORMATIVA = re.compile(r"^(dispoe sobre|estabelece|institui|regulamenta|define|disciplina|fixa|aprova (o|a|os|as) (regulamento|regimento|norma|diretriz|plano|procedimento|criterio|manual|politica)|cria (o|a) |altera a (portaria|instrucao|resolucao))")
VEC = {k: re.compile(v) for k, v in {
    "agua": r"\baguas?\b|recursos hidricos|\bhidric|mananci|bacias? hidro|aquifer|efluente|irrigac|barrage|corpos? (d'agua|de agua)|rio tiete|reservatorio",
    "saneamento": r"saneamento|esgot|abastecimento de agua|drenagem",
    "residuos": r"residuo|\blixo\b|aterro|coleta seletiva|reciclag|logistica reversa|produtos perigosos",
    "qualidade_ar": r"qualidade do ar|atmosferic|emiss(ao|oes) (atmosferic|de poluentes|de gases|veicula|de fumaca|de material)|poluentes|queima (da palha|de residuos|a ceu aberto|controlada)|queimada|fumaca|\bodor|ruido|poluicao sonora",
    "biodiversidade": r"\bflora\b|\bfauna\b|vegeta|florest|preservacao permanente|unidades? de conservacao|area de protecao|\bapa\b|reserva (biologica|legal|extrativista|particular)|parque (nacional|estadual)|estacao ecologica|biodivers|mata atlantica|cerrado|eucalipt|pesca",
    "uso_do_solo": r"plano diretor|zoneamento|uso (e ocupacao )?do solo|parcelamento do solo|loteamento|perimetro urbano|regularizacao fundiaria|mineracao|estatuto da cidade",
    "clima": r"\bclima|climatic|carbono|efeito estufa|defesa civil|desastre|estiagem|inundac|enchente|incendio|queimad",
    "comunidades": r"indigena|quilombol|comunidades tradicionais|assentamento|reforma agraria|agricultura familiar|atingidos|reassentamento|consulta previa",
    "saude": r"saude|vigilancia sanitaria|agrotoxic|sistema unico",
    "educacao": r"creche|educacao (infantil|basica)|ensino fundamental",
    "habitacao": r"habitac|moradia|interesse social",
    "trabalho": r"trabalh|emprego",
    "patrimonio_cultural": r"patrimonio (cultural|historico|arqueologico)|tombamento",
    "malha_viaria": r"transito|rodovi|transporte de (carga|produtos)|mobilidade|ferrovi|hidrovi",
}.items()}
FUNC = {k: re.compile(v) for k, v in {
    "limiar_padrao": r"padr(ao|oes) de (qualidade|emissao|lancamento|potabilidade)|limites? (maximos? )?(de emissao|de tolerancia|de lancamento|de concentracao|de ruido|permitidos)|enquadramento d(os|as) (corpos|aguas|cursos)|classificacao d(os|as) (corpos|aguas)|valores (orientadores|maximos)|niveis (de ruido|maximos)|capacidade de suporte|vazao (minima|de referencia|ecologica)",
    "dever_obrigacao": r"licenciamento|licenca|estudo (previo )?de impacto|impacto (ambiental|de vizinhanca)|\boutorga|obrigatoriedade|obriga |plano de (gerenciamento|recuperacao|emergencia|contingencia|controle)|reserva legal|preservacao permanente|compensacao ambiental|monitoramento|cadastro (ambiental|tecnico)|regulamenta|normas (para|de|gerais)|procedimentos|criterios",
    "direito_garantia": r"direitos (humanos|sociais|fundamentais|territoriais|d[ao]s? (povos|criancas?|idos|mulher|trabalhador|pessoas?|indigen|comunidad|atingid|populac))|direito (a|ao) (moradia|saude|agua|saneamento|meio ambiente|informacao|consulta|terra|educacao|cidade)|assegura|garante|estatuto|protecao (a|d[ao]s?) (crianc|idos|mulher|indigen|trabalhador|consumidor|pesso)|consulta previa|demarcac|reconhec",
    "participacao_controle_social": r"conselho|comite|audiencias? publicas?|consulta publica|participacao|controle social|acesso a informacao|transparencia|forum|conferencia",
    "sancao_responsabilizacao": r"infrac(ao|oes)|sanc(ao|oes)|crimes?\b|penalidade|multa|responsabilidade (civil|penal|administrativa)|reparacao|acao civil publica|improbidade|fiscalizac|embargo|apreensao",
    "instrumento_economico": r"cobranca pelo uso|pagamento por servicos ambientais|incentiv|\bfundo\b|icms ecologico|compensacao financeira|credito de carbono|isenc|financiamento|subvenc|tarifa",
    "planejamento_ordenamento": r"\bplano\b|politica (nacional|estadual|municipal)|zoneamento|programa|sistema (nacional|estadual|integrado)|diretrizes|estrategia",
    "area_protegida": r"cria (o|a) (parque|estacao ecologica|area de protecao|reserva|floresta|monumento|refugio)|unidades? de conservacao|tombamento|terra indigena|territorio quilombola|area de protecao ambiental|estacao ecologica",
}.items()}
USUARIOS = {"limiar_padrao": ["orgao_ambiental", "comunidade_mp", "empresa"], "dever_obrigacao": ["orgao_ambiental", "empresa"], "direito_garantia": ["comunidade_mp"],
            "participacao_controle_social": ["comunidade_mp", "municipio_comite"], "sancao_responsabilizacao": ["orgao_ambiental", "comunidade_mp"],
            "instrumento_economico": ["municipio_comite", "empresa"], "planejamento_ordenamento": ["municipio_comite"], "area_protegida": ["orgao_ambiental", "comunidade_mp"]}

# Marcos: normas que a plataforma usa ou que fixam limiares — curadoria do autor da plataforma (conferir a vigência)
MARCOS = {
    ("federal", "lei", "6938"): "Política Nacional do Meio Ambiente; institui o licenciamento e a avaliação de impactos.",
    ("federal", "lei", "9433"): "Política Nacional de Recursos Hídricos: outorga, cobrança, enquadramento e comitês de bacia.",
    ("federal", "lei", "9605"): "Lei de Crimes Ambientais.",
    ("federal", "lei", "9985"): "Sistema Nacional de Unidades de Conservação (SNUC).",
    ("federal", "lei", "12651"): "Lei de Proteção da Vegetação Nativa (Código Florestal): APP e reserva legal.",
    ("federal", "lei", "12305"): "Política Nacional de Resíduos Sólidos.",
    ("federal", "lei", "11445"): "Diretrizes nacionais do saneamento básico.",
    ("federal", "lei", "14026"): "Novo marco legal do saneamento.",
    ("federal", "lei", "12187"): "Política Nacional sobre Mudança do Clima.",
    ("federal", "lei", "10257"): "Estatuto da Cidade: plano diretor e estudo de impacto de vizinhança.",
    ("federal", "lei", "7347"): "Ação civil pública: instrumento de defesa de interesses difusos.",
    ("federal", "lei", "12527"): "Lei de Acesso à Informação.",
    ("federal", "lei", "15190"): "Lei Geral do Licenciamento Ambiental (2025).",
    ("federal", "lei", "6001"): "Estatuto do Índio.",
    ("federal", "lei", "14755"): "Política Nacional de Direitos das Populações Atingidas por Barragens.",
    ("sp", "lei", "997"): "Controle da poluição do meio ambiente em São Paulo (base do licenciamento da CETESB).",
    ("sp", "decreto", "8468"): "Regulamento da Lei 997/1976: padrões de emissão e de qualidade em SP.",
    ("sp", "decreto", "10755"): "Enquadramento dos corpos d'água receptores do Estado de São Paulo.",
    ("sp", "lei", "7663"): "Política Estadual de Recursos Hídricos (SP).",
    ("sp", "lei", "9034"): "Plano Estadual de Recursos Hídricos 1994/95: critérios de criticidade das bacias.",
    ("sp", "lei", "12183"): "Cobrança pelo uso dos recursos hídricos em SP.",
    ("sp", "lei", "13798"): "Política Estadual de Mudanças Climáticas (SP).",
    ("sp", "lei", "12300"): "Política Estadual de Resíduos Sólidos (SP).",
    ("sp", "lei", "11241"): "Eliminação gradativa da queima da palha da cana-de-açúcar.",
    ("sp", "decreto", "59113"): "Padrões de qualidade do ar do Estado de São Paulo.",
}


ANO_MARCO = {'6938': 1981, '9433': 1997, '9605': 1998, '9985': 2000, '12651': 2012, '12305': 2010, '11445': 2007, '14026': 2020, '12187': 2009, '10257': 2001, '7347': 1985, '12527': 2011, '15190': 2025, '6001': 1973, '14755': 2023, '997': 1976, '8468': 1976, '10755': 1977, '7663': 1991, '9034': 1994, '12183': 2005, '13798': 2009, '12300': 2006, '11241': 2002, '59113': 2013}


def eh_marco(chave, h):
    num = re.sub(r"\D", "", h.get("numero", ""))
    if "complementar" in norm(h.get("tipo", "")) or (chave, especie(h.get("tipo", "")), num) not in MARCOS:
        return None
    return MARCOS[(chave, especie(h.get("tipo", "")), num)] if str(h.get("data", ""))[:4] == str(ANO_MARCO.get(num)) else None


def cabecalho(p, n=6000):
    with open(p, encoding="utf-8", errors="ignore") as fh:
        t = fh.read(n)
    if not t.startswith("---"):
        return {}, t
    fim = t.find("\n---", 3)
    h = {}
    for ln in t[3:fim].splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            h[k.strip()] = v.strip().strip('"')
    return h, t[fim + 4:]


def ementa_do_corpo(corpo, titulo):
    for par in re.split(r"\n\s*\n", corpo):
        s = re.sub(r"\s+", " ", re.sub(r"[#*_>`]", "", par)).strip()
        if len(s) < 40 or norm(s)[:40] == norm(titulo)[:40] or s.isupper():
            continue
        if re.search(r"no uso d[ae]s? (suas )?(atribuic|competenc)|^(o|a|os|as) [a-z \-]{3,90}(,| -)", norm(s)[:260]) or norm(s).startswith("a uniao, por intermedio"):
            continue   # preâmbulo ("O PRESIDENTE DO ..., no uso das atribuições"), não é ementa
        return s[:320]
    return ""


def especie(tipo):
    t = norm(tipo)
    if t.startswith("lei") and "delegada" not in t:
        return "lei"
    if t == "decreto" or t.startswith("decreto n"):
        return "decreto"
    return ""


def registro(esfera, local, chave, h, ementa, rel):
    ementa = re.sub(r"<[^>]+>", "", ementa)
    e = norm(ementa + " " + h.get("titulo", ""))
    vecs = [k for k, rx in VEC.items() if rx.search(e)]
    funcs = [k for k, rx in FUNC.items() if rx.search(e)]
    us = sorted({u for fn in funcs for u in USUARIOS[fn]})
    num = re.sub(r"\D", "", h.get("numero", ""))
    marco = eh_marco(chave, h) if chave in ("federal", "sp") else None
    rev = str(h.get("revogada", "")).lower() == "true"
    em = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", ementa)).replace('\\"', '"').strip()
    d = str(h.get("data", ""))[:10]
    return {"esfera": esfera, "local": local, "orgao": h.get("orgao") or h.get("tribunal") or "", "tipo": h.get("tipo", ""), "numero": h.get("numero", ""), "data": d,
            "ano": int(d[:4]) if d[:4].isdigit() else None, "ementa": em[:300] + ("…" if len(em) > 300 else ""), "revogada": rev,
            "url": h.get("fonte") or (GH + rel), "texto": GH + rel if rel else h.get("fonte", ""), "vecs": vecs, "funcoes": funcs, "usuarios": us, "marco": marco}


grupos = collections.defaultdict(list)
cont = collections.Counter()
for base, esfera, local, chave in ((REPO / "federal", "Federal", "Brasil", "federal"), (REPO / "estaduais" / "SP", "Estadual", "São Paulo (estado)", "sp")):
    for p in base.rglob("*.md"):
        rel = str(p.relative_to(REPO))
        if "/_" in "/" + rel:
            continue
        cont[chave + "_lidos"] += 1
        h, corpo = cabecalho(p, 3000)
        em = h.get("ementa") or ementa_do_corpo(corpo, h.get("titulo", ""))
        e = norm(em)
        marco = eh_marco(chave, h)
        if not marco and (RUIDO.search(e) or not (AMB.search(e) or SOC.search(e))):
            continue
        r = registro(esfera, local, chave, h, em, rel)
        if not marco and not r["funcoes"]:
            continue   # sem função identificável: fica fora (reduz atos individuais antigos)
        grupos[chave].append(r)
for p in (REPO / "reguladores").rglob("*.md"):
    rel = str(p.relative_to(REPO)); org = rel.split("/")[1]
    if org.startswith("_") or "/_" in "/" + rel:
        continue
    cont["reguladores_lidos"] += 1
    h, corpo = cabecalho(p)
    em = h.get("ementa") or ementa_do_corpo(corpo, h.get("titulo", ""))
    e = norm(em)
    if RUIDO.search(e) or len(em) < 40 or not (AMB.search(e) or SOC.search(e)):
        continue
    if norm(h.get("tipo", "")) == "portaria" and not NORMATIVA.search(e):
        continue   # portarias só entram quando têm conteúdo normativo geral
    r = registro("Órgãos federais", org.upper(), "reguladores", h, em, rel)
    if r["funcoes"]:
        grupos["reguladores"].append(r)
if (REPO / "constituicao.md").exists():
    grupos["federal"].append({"esfera": "Federal", "local": "Brasil", "orgao": "", "tipo": "Constituição", "numero": "1988", "data": "1988-10-05", "ano": 1988,
        "ementa": "Constituição da República Federativa do Brasil. Art. 225: direito de todos ao meio ambiente ecologicamente equilibrado; art. 231: direitos dos povos indígenas; art. 216: patrimônio cultural; arts. 182–183: política urbana.",
        "revogada": False, "url": "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm", "texto": GH + "constituicao.md",
        "vecs": ["biodiversidade", "comunidades", "patrimonio_cultural", "uso_do_solo"], "funcoes": ["direito_garantia", "dever_obrigacao"], "usuarios": ["comunidade_mp", "orgao_ambiental"],
        "marco": "Base constitucional: os componentes ambientais e sociais são bens jurídicos difusos."})
for p in (REPO / "tratados").rglob("*.md"):
    rel = str(p.relative_to(REPO)); h, corpo = cabecalho(p)
    em = h.get("ementa") or ementa_do_corpo(corpo, h.get("titulo", "")) or h.get("titulo", "")
    r = registro("Tratados", rel.split("/")[1].replace("-", " ").title(), "tratados", h, em, rel)
    if not r["funcoes"]:
        r["funcoes"] = ["direito_garantia"]; r["usuarios"] = ["comunidade_mp"]
    if re.search(r"\b169\b", h.get("titulo", "") + " " + em):
        r["marco"] = "Convenção 169 da OIT: consulta prévia, livre e informada a povos indígenas e tribais."
    grupos["tratados"].append(r)
for p in (REPO / "jurisprudencia").rglob("*.md"):
    rel = str(p.relative_to(REPO))
    if "/_" in "/" + rel or rel.split("/")[1] == "regimentos":
        continue
    cont["jurisprudencia_lidos"] += 1
    h, corpo = cabecalho(p, 9000)
    corpo = corpo.split("## Registro original")[0]
    partes = dict(re.findall(r"#{2,3}\s*(teseFirmada|questaoSubmetidaAJulgamento|Tese|Questão|Enunciado|Assuntos)\s*\n+(.+?)(?=\n#{2,3} |\Z)", corpo, flags=re.S))
    tese = partes.get("teseFirmada") or partes.get("Tese") or partes.get("Enunciado") or ""
    questao = partes.get("questaoSubmetidaAJulgamento") or partes.get("Questão") or ""
    if not (tese or questao):   # súmulas: o corpo é o enunciado
        tese = re.sub(r"^#.*$", "", corpo, flags=re.M)
    txt = re.sub(r"\s+", " ", re.sub(r"[#*_>`|]", " ", (tese + " " + questao))).strip()
    if len(txt) < 40 or txt.lower().startswith("null"):
        continue
    e = norm(txt[:2500] + " " + partes.get("Assuntos", "")[:400])
    if not (AMB.search(e) or re.search(r"indigena|quilombol|comunidades tradicionais|consulta previa|moradia|regularizacao fundiaria|atingidos|reassentamento|patrimonio (cultural|historico)|trabalho escravo|sistema unico de saude", e)):
        continue
    r = registro("Jurisprudência", h.get("tribunal") or rel.split("/")[1].upper(), "jurisprudencia", h, txt, rel)
    if not (set(r["vecs"]) & {"agua", "saneamento", "residuos", "biodiversidade", "uso_do_solo", "comunidades", "patrimonio_cultural"}) and not re.search(r"ambient|florest|indigena|quilombol|poluic", e):
        continue
    if not r["funcoes"]:
        r["funcoes"] = ["sancao_responsabilizacao"]
    r["usuarios"] = sorted(set(r["usuarios"]) | {"comunidade_mp"})
    grupos["jurisprudencia"].append(r)

with open(MUNI, encoding="utf-8-sig", newline="") as fh:   # normas municipais: coleta do pesquisador
    for r in csv.DictReader(fh):
        if r["esfera"] != "Municipal":
            continue
        cont["municipal_lidos"] += 1
        e = norm(r["ementa"])
        if RUIDO.search(e) and not re.search(r"plano diretor|distrito industrial|incentivo", e):
            continue
        h = {"titulo": f"{r['tipo']} {r['numero']}", "tipo": r["tipo"], "numero": r["numero"], "data": r["data"], "fonte": r["fonte_url"]}
        reg = registro("Municipal", r["municipio"], "municipal", h, r["ementa"], "")
        if re.search(r"distrito industrial|incentivos? (fisca|a[os]? (industri|empresa)|economic)|doacao de (area|imovel|terreno)|concessao de direito real de uso|desenvolvimento (economico|industrial)|instalacao de (industria|empresa)", e):
            reg["funcoes"].append("inducao_industrial"); reg["usuarios"] = sorted(set(reg["usuarios"]) | {"empresa", "municipio_comite"})
        if not (reg["vecs"] or reg["funcoes"]):
            continue
        if "plano diretor" in e:
            reg["marco"] = "Plano Diretor: ordena o uso do solo e a expansão urbana e industrial do município."
        grupos["municipal"].append(reg)

# Resoluções-chave do CONAMA que não constam do repositório: referência inserida manualmente (curadoria; conferir vigência no sistema do CONAMA)
for num, ano, em, vecs, funcs in (
    ("001", 1986, "Critérios e diretrizes gerais para a avaliação de impacto ambiental; o estudo deve analisar os impactos, inclusive suas propriedades cumulativas e sinérgicas.", ["agua", "biodiversidade", "comunidades"], ["dever_obrigacao"]),
    ("237", 1997, "Procedimentos e critérios do licenciamento ambiental; prazos de validade das licenças prévia, de instalação e de operação.", ["uso_do_solo"], ["dever_obrigacao"]),
    ("357", 2005, "Classificação dos corpos de água e diretrizes para o seu enquadramento; condições e padrões de qualidade por classe.", ["agua"], ["limiar_padrao"]),
    ("430", 2011, "Condições e padrões de lançamento de efluentes, complementando a Resolução 357/2005.", ["agua", "saneamento"], ["limiar_padrao", "dever_obrigacao"]),
    ("396", 2008, "Classificação e diretrizes para o enquadramento das águas subterrâneas.", ["agua"], ["limiar_padrao"]),
    ("420", 2009, "Critérios e valores orientadores de qualidade do solo e gerenciamento de áreas contaminadas.", ["uso_do_solo", "residuos"], ["limiar_padrao", "dever_obrigacao"]),
    ("382", 2006, "Limites máximos de emissão de poluentes atmosféricos para fontes fixas, por tipologia industrial.", ["qualidade_ar"], ["limiar_padrao"]),
    ("491", 2018, "Padrões de qualidade do ar. Verificar atualização posterior (Resolução 506/2024).", ["qualidade_ar"], ["limiar_padrao"])):
    grupos["reguladores"].append({"esfera": "Órgãos federais", "local": "CONAMA", "orgao": "Conselho Nacional do Meio Ambiente", "tipo": "Resolução", "numero": num, "data": str(ano), "ano": ano,
        "ementa": em, "revogada": False, "url": "https://conama.mma.gov.br", "texto": "https://conama.mma.gov.br", "vecs": vecs, "funcoes": funcs,
        "usuarios": sorted({u for fn in funcs for u in USUARIOS[fn]}), "marco": "Resolução-chave do CONAMA, inserida manualmente (não consta do repositório): conferir texto e vigência na fonte oficial."})
for v in grupos.values():
    v.sort(key=lambda x: (x["marco"] is None, -(x["ano"] or 0)))
C = collections.Counter
todas = [r for v in grupos.values() for r in v]
resumo = {"gerado_em": HOJE, "repositorio": "https://github.com/ctresb/leis (conversão de fontes oficiais; não substitui o Diário Oficial)",
          "metodo": "Seleção por expressões regulares na ementa (temas ambientais e sociais), com exclusão de atos orçamentários, de pessoal e honoríficos; classificação automática em componente, função e usuário.",
          "limitacoes": "Triagem automática: há falsos positivos e omissões; a marca de revogação vem da fonte e pode estar desatualizada; os marcos são curadoria da plataforma. Conferir o texto oficial antes de citar.",
          "lidos": dict(cont), "arquivos": {k: {"arquivo": f"leis_{k}.json", "n": len(v), "revogadas": sum(x["revogada"] for x in v), "marcos": sum(x["marco"] is not None for x in v)} for k, v in grupos.items()},
          "rotulos_grupo": {"municipal": "Municípios", "sp": "Estado de São Paulo", "federal": "União", "reguladores": "Órgãos federais", "tratados": "Tratados", "jurisprudencia": "Jurisprudência"},
          "rotulos_funcao": {"limiar_padrao": "Fixa limiar ou padrão", "dever_obrigacao": "Impõe dever ou procedimento", "direito_garantia": "Assegura direito", "participacao_controle_social": "Participação e controle social",
                             "sancao_responsabilizacao": "Sanção e responsabilização", "instrumento_economico": "Instrumento econômico", "planejamento_ordenamento": "Planejamento e ordenamento",
                             "area_protegida": "Cria ou protege área", "inducao_industrial": "Induz instalação de indústrias"},
          "rotulos_usuario": {"orgao_ambiental": "Órgão ambiental ou regulador", "comunidade_mp": "Comunidades e Ministério Público", "empresa": "Empresa", "municipio_comite": "Município e comitê de bacia"},
          "por_funcao": dict(C(x for r in todas for x in r["funcoes"]).most_common()), "por_vec": dict(C(x for r in todas for x in r["vecs"]).most_common()),
          "por_usuario": dict(C(x for r in todas for x in r["usuarios"]).most_common()), "marcos": [r for r in todas if r["marco"]],
          "por_ano": {str(a): n for a, n in sorted(C(r["ano"] for r in todas if r["ano"] and r["ano"] >= 1930).items())}}
for k, v in grupos.items():
    (out / f"leis_{k}.json").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")))
(out / "leis_resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, separators=(",", ":")))
proc = ROOT / "data" / "processed" / "leis"; proc.mkdir(parents=True, exist_ok=True)
with (proc / "leis_classificadas.csv").open("w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh); w.writerow(["esfera", "local", "orgao", "tipo", "numero", "data", "ano", "ementa", "revogada", "componentes", "funcoes", "usuarios", "marco", "url_fonte", "url_texto"])
    for r in todas:
        w.writerow([r["esfera"], r["local"], r["orgao"], r["tipo"], r["numero"], r["data"], r["ano"], r["ementa"], "sim" if r["revogada"] else "não", " | ".join(r["vecs"]), " | ".join(r["funcoes"]), " | ".join(r["usuarios"]), r["marco"] or "", r["url"], r["texto"]])
register(f, "leis", {"titulo": "Catálogo legal ambiental e social (União, SP, municípios, órgãos, tratados e jurisprudência)", "dimensao": "conformidade", "n_feicoes": len(todas),
                     "fonte": "Repositório ctresb/leis (Planalto, ALESP, DOU, tribunais) e coleta municipal do pesquisador (câmaras e prefeituras)", "url": "https://github.com/ctresb/leis",
                     "metodo": resumo["metodo"], "limitacoes": resumo["limitacoes"]})
print("lidos:", dict(cont))
print("selecionados:", {k: (v["n"], "revog", v["revogadas"], "marcos", v["marcos"]) for k, v in resumo["arquivos"].items()}, "| total", len(todas))
print("funções:", resumo["por_funcao"]); print("usuários:", resumo["por_usuario"]); print("componentes:", resumo["por_vec"])
print("marcos:", len(resumo["marcos"]), sorted({(m["esfera"][:4], m["tipo"][:12], m["numero"]) for m in resumo["marcos"] if m["esfera"] != "Municipal"}))
for k in grupos:
    print("tamanho", k, round((out / f"leis_{k}.json").stat().st_size / 1e6, 2), "MB")
