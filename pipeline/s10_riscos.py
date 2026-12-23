"""Etapa 10 — análise de risco do território segundo a lógica da ISO 14091:2021 (cadeias de impacto:
perigo, exposição, sensibilidade e capacidade adaptativa), pontos de atenção graduados por regra explícita
e PROPOSTA de contingências com gatilho, responsável e base legal.

Os números vêm dos arquivos já gerados pelo pipeline; os textos de contingência são proposta da plataforma,
a validar com os atores do território (Etapas 3 e 4 da MSC). Nada aqui é plano oficial."""
import json, statistics
from common import *

f = facility(); out = out_dir(f); L = f["codigo_ibge"]
J = lambda n: json.loads((out / n).read_text()) if (out / n).exists() else None
props = lambda n: [x["properties"] for x in (J(n + ".geojson") or {"features": []})["features"]]
ind = {i["id"]: i for i in (J("indicadores.json") or {"indicadores": []})["indicadores"]}
for extra in ("indicadores_saneamento.json", "indicadores_social.json"):
    for i in (J(extra) or {"indicadores": []})["indicadores"]:
        ind[i["id"]] = i


def serie(iid, cod=L):
    return (ind.get(iid) or {}).get("series", {}).get(cod) or []


def val(iid, ano=None, cod=L):
    s = serie(iid, cod)
    if not s:
        return None
    if ano is None:
        return s[-1][1]
    return next((v for a, v in s if a == ano), None)


def cen(iid, cod=L):
    return ((ind.get(iid) or {}).get("cenarios") or {}).get(cod) or {}


num = lambda v: float(v) if v not in (None, "", "None") else float("nan")
br = lambda v, d=1: ("{:,.%df}" % d).format(v).replace(",", "X").replace(".", ",").replace("X", ".")

sub = min(props("balanco_hidrico"), key=lambda p: p["dist_km"])
pct = num(sub["Porcentagem_Balanco_Q95"])
ana = {c["id"]: c for c in (J("balanco_ana_resumo.json") or {"cenarios": []})["cenarios"]}
agua = J("agua_resumo.json")
cap10 = next(r for r in agua["por_raio"] if r["raio_km"] == 10)
caps = props("captacoes")
unid = [c for c in caps if c.get("cnpj") and c["tipo"] == "Captação" and c.get("vigente_cadastro") and c.get("volume_anual_m3") and c["dist_km"] <= 20
        and any(k in (c.get("usuario") or "").lower() + " " for k in (f["empresa"].lower(), "lwarcel", "rio tiet"))]
cnpj_unid = max({c["cnpj"] for c in unid}, key=lambda k: sum(c["volume_anual_m3"] for c in unid if c["cnpj"] == k)) if unid else None
da_unid = [c for c in caps if c.get("cnpj") == cnpj_unid and c["tipo"] == "Captação" and c.get("vigente_cadastro") and c.get("volume_anual_m3")]
vol_unid = sum(c["volume_anual_m3"] for c in da_unid) / 1e6
pocos = [c for c in da_unid if c["fonte"] == "subterranea" and c["dist_km"] <= 5]   # poços do sítio industrial
sub_unid = sum(c["volume_anual_m3"] for c in pocos) / 1e6
anos_venc = sorted({(c.get("validade") or "")[:4] for c in da_unid if c.get("validade") and c["dist_km"] <= 20})
venc = [a for a in anos_venc if a >= HOJE[:4]]; vencidas = [a for a in anos_venc if a and a < HOJE[:4]]
relato = J("relato_empresa.json")
capt_rel = next((i for i in (relato or {}).get("indicadores", []) if i.get("gri") == "303-3" and i["escopo"] == "lencois_paulista" and len(i["serie"]) > 3), None)
rel_ult = capt_rel["serie"][-1] if capt_rel else None
iqa = [p for p in props("iqa") if p["dist_km"] <= 10]
iqa_ano = {}
for p in iqa:
    iqa_ano.setdefault(int(p["ano"]), []).append(num(p["Valor"]))
iqa_s = sorted((a, statistics.mean(v)) for a, v in iqa_ano.items())
focos = props("focos_queimadas")
foc10 = {}
for p in focos:
    if p["dist_km"] <= 10 and int(p["ano"]) <= 2025:
        foc10[int(p["ano"])] = foc10.get(int(p["ano"]), 0) + 1
foc_med = statistics.mean(foc10.values()) if foc10 else 0
foc_max = max(foc10.items(), key=lambda kv: kv[1]) if foc10 else (None, 0)
cont10 = [p for p in props("areas_contaminadas") if p["dist_km"] <= 10]
emerg10 = [p for p in props("emergencias_quimicas") if p["dist_km"] <= 10]
ar = sorted(props("estacoes_ar"), key=lambda p: p["dist_km"])
ucs = sorted(props("ucs"), key=lambda p: p["dist_km"])
ti = min(props("terras_indigenas"), key=lambda p: p["dist_km"], default=None)
emps = J("empreendimentos.json") or []
star = max((e for e in emps if e.get("obra_mao_de_obra_pico")), key=lambda e: e["obra_mao_de_obra_pico"], default=None)
rima = next((e for e in emps if e.get("obra_nivel_evidencia") == "documento_empresa" and e.get("obra_mao_de_obra_pico") and "bracell" in e["id"]), None)
lo = [e for e in emps if "bracell" in e["id"] and e.get("tipo_licenca") == "LO" and e.get("validade")]
lo_venc = min((e["validade"][:10] for e in lo), default=None)
pend = [e for e in emps if "bracell" in e["id"] and e.get("classe_previsibilidade") == "em_analise"]
futuros = [e for e in emps if e.get("classe_previsibilidade") in ("aprovado", "em_analise", "anunciado", "em_plano_aprovado")]
pop = serie("pop_residente"); pop_ult = pop[-1] if pop else (None, None)
pop21 = val("pop_residente", 2021) or pop_ult[1]
vn85, vnu = val("mb_vegetacao_nativa_pct", 1985), val("mb_vegetacao_nativa_pct")
sil = (ind.get("mb_silvicultura_ha") or {}).get("series", {})
sil85 = sum(dict(map(tuple, s)).get(1985, 0) for s in sil.values()) / 1e3; silu = sum(s[-1][1] for s in sil.values() if s) / 1e3
r_h = val("ab_seguranca_hidrica_2"); c_h = cen("ab_seguranca_hidrica_2")
bio = val("ab_biodiversidade_90004"); c_bio = cen("ab_biodiversidade_90004")
inu = val("ab_desastres_geo_hidrologicos_60044"); c_inu = cen("ab_desastres_geo_hidrologicos_60044")
maiores = [u for u in agua["maiores_usuarios_pj"][:8]]
fx = lambda c: "–".join(br(v, 2) for v in sorted(c.values())[:: max(1, len(c) - 1)]) if c else "sem cenário"
NIVEIS = {"baixo": "#22c55e", "médio": "#facc15", "alto": "#f97316", "crítico": "#dc2626"}


def item(texto, valor=None, fonte=None):
    return {"texto": texto, "valor": valor, "fonte": fonte}


cadeias = []
# ——— Água superficial
cadeias.append({"id": "agua_superficial", "titulo": "Água superficial", "cor": "#38bdf8",
    "nivel": "crítico" if pct > 100 else "alto" if pct > 50 else "médio" if pct > 30 else "baixo",
    "regra": "Crítico quando a vazão outorgada da sub-bacia supera 100 % da Q95; alto acima de 50 %; médio acima de 30 %.",
    "sintese": f"A sub-bacia {sub['Nome_SUBUGRHI'].strip()} tem {br(pct)} % da Q95 outorgada. O componente já opera além da vazão de referência antes de qualquer novo empreendimento.",
    "perigo": [item("Risco de estresse hídrico (AdaptaBrasil), índice de 0 a 1", f"{br(r_h, 2)} em 2020; {fx(c_h)} nos cenários de 2030 e 2050" if r_h is not None else None, "MCTI — AdaptaBrasil"),
               item("Demanda sobre a microbacia do sítio (ANA)", f"{br(ana['2020']['sitio']['bal_perc'], 0)} % da Q95 em 2020; {br(ana['2040']['sitio']['bal_perc'], 0)} % em 2040; {br(ana['2040_mc']['sitio']['bal_perc'], 0)} % em 2040 com mudança do clima" if ana.get("2020", {}).get("sitio") else None, "ANA — balanço hídrico por microbacia")],
    "exposicao": [item("Captações vigentes a até 10 km", f"{cap10['n']} pontos, {br(cap10['volume_anual_m3'] / 1e6)} milhões m³/ano outorgados", "ANA — CNARH"),
                  item("Volume outorgado à unidade", f"{br(vol_unid)} milhões m³/ano; relatou captar {br(rel_ult['valor'] / 1000)} milhões m³ em {rel_ult['ano']}" if rel_ult else f"{br(vol_unid)} milhões m³/ano", "ANA — CNARH; relatório de sustentabilidade da empresa")],
    "sensibilidade": [item("Vazão outorgada sobre a Q95 da sub-bacia", f"{br(pct)} % (2024)", "CRHi/SEMIL-SP"),
                      item("Qualidade da água (IQA) a até 10 km", f"média {br(iqa_s[-1][1], 0)} em {iqa_s[-1][0]}; era {br(iqa_s[0][1], 0)} em {iqa_s[0][0]}" if iqa_s else None, "CETESB"),
                      item("Enquadramento legal", "Rio Lençóis a jusante da captação municipal até o Tietê: Classe 3; demais corpos d'água não listados: Classe 2", "Decreto estadual 10.755/1977")],
    "capacidade": [item("Comitê de bacia instalado, com cobrança pelo uso", "CBH Tietê-Jacaré (UGRHI 13)", "Lei estadual 7.663/1991"),
                   item("No tronco do Tietê, a 16 km, o comprometimento é baixo", f"{br(ana['2020']['tronco']['bal_perc'])} % da Q95 em 2020" if ana.get("2020", {}).get("tronco") else None, "ANA"),
                   item("Perdas na distribuição urbana em queda", f"{br(val('snis_in049', 2006) or float('nan'))} % em 2006 para {br(val('snis_in049'))} % em {serie('snis_in049')[-1][0]}" if serie("snis_in049") else None, "SNIS")],
    "gatilhos": [{"indicador": "Vazão outorgada ÷ Q95 da sub-bacia", "gatilho": "acima de 100 % (já atingido); alerta a cada novo pedido de outorga acima de 100 m³/h", "limiar": "faixas de criticidade dos Relatórios de Situação de SP (30 % e 50 %)"},
                 {"indicador": "IQA nos pontos a jusante", "gatilho": "classe Regular ou pior (IQA ≤ 51) por dois anos seguidos", "limiar": "classes do IQA da CETESB; padrões da classe de enquadramento (CONAMA 357/2005)"},
                 {"indicador": "Estiagem", "gatilho": "declaração de escassez hídrica pelo órgão gestor ou vazão abaixo da de referência no posto fluviométrico", "limiar": "ato do órgão gestor (SP Águas)"}],
    "contingencia": [{"medida": "Regra de alocação negociada: redução escalonada das captações dos grandes usuários em estiagem, com prioridade ao abastecimento público.", "responsavel": "Grandes usuários, no âmbito do CBH Tietê-Jacaré", "base_legal": "Lei 9.433/1997 (usos prioritários); Lei estadual 7.663/1991"},
                     {"medida": "Medição contínua e divulgação das vazões captadas e lançadas pelos maiores usuários.", "responsavel": "Empresas outorgadas; SP Águas", "base_legal": "Condicionante de outorga e de licença de operação"},
                     {"medida": "Reúso e redução de captação específica como meta condicionada à renovação da licença.", "responsavel": "Empresa; CETESB", "base_legal": "Lei estadual 997/1976 e Decreto 8.468/1976"},
                     {"medida": "Reavaliar o efeito total a cada renovação de outorga na sub-bacia, não só o pedido individual.", "responsavel": "SP Águas; CBH-TJ", "base_legal": "Resolução CONAMA 001/1986 (impactos cumulativos e sinérgicos)"}],
    "lacunas": ["Q95 oficial por sub-bacia (a usada aqui é implícita).", "Vazões efetivamente captadas pelos demais usuários.", "Carga de efluentes lançada (DBO, DQO, AOX) por fonte."]})
# ——— Água subterrânea
cadeias.append({"id": "agua_subterranea", "titulo": "Água subterrânea", "cor": "#818cf8", "nivel": "alto",
    "regra": "Alto quando há concentração de poços profundos de grande vazão no mesmo aquífero e área contaminada cadastrada no entorno; crítico se houver rebaixamento medido.",
    "sintese": f"O cadastro registra {len(pocos)} poços outorgados ao CNPJ da unidade a até 5 km do sítio, somando {br(sub_unid)} milhões m³/ano, e há {len(cont10)} área(s) contaminada(s) cadastrada(s) a até 10 km.",
    "perigo": [item("Risco de estresse hídrico em alta nos cenários", f"{br(r_h, 2)} em 2020; {fx(c_h)}" if r_h is not None else None, "MCTI — AdaptaBrasil")],
    "exposicao": [item("Aquífero dos poços do sítio, conforme o cadastro", ", ".join(sorted({str(c.get('aquifero')) for c in pocos if c.get('aquifero')})) or None, "ANA — CNARH"),
                  item("Outorgas da unidade a vencer (cadastro)", ", ".join(venc) or None, "ANA — CNARH"),
                  item("Outorgas com validade já expirada no cadastro", (", ".join(vencidas) + " — conferir se foram renovadas") if vencidas else None, "ANA — CNARH")],
    "sensibilidade": [item("Áreas contaminadas a até 10 km", "; ".join(f"{str(p['Razao_Social']).title()} ({p['Classificacao_Atual']})" for p in cont10[:3]) or "nenhuma", "CETESB"),
                      item("Recarga lenta do aquífero confinado", "não quantificada nesta plataforma", None)],
    "capacidade": [item("Restrição legal a novas outorgas no raio de 500 m de áreas contaminadas", "em vigor", "CETESB / SP Águas"),
                   item("Rede pública de monitoramento de nível", "não localizada para o entorno", None)],
    "gatilhos": [{"indicador": "Nível estático nos poços de produção e de observação", "gatilho": "rebaixamento persistente em relação à série do próprio poço (valor a pactuar com o órgão gestor)", "limiar": "a definir; não há limiar legal numérico"},
                 {"indicador": "Qualidade da água subterrânea", "gatilho": "ultrapassagem de valor orientador de intervenção", "limiar": "valores orientadores da CETESB; Resolução CONAMA 396/2008"}],
    "contingencia": [{"medida": "Rede compartilhada de poços de observação entre os usuários do mesmo aquífero, com dados públicos.", "responsavel": "Grandes usuários; SP Águas; CBH-TJ", "base_legal": "Lei estadual 7.663/1991"},
                     {"medida": "Substituição temporária de fonte (rio por poço ou o inverso) conforme o gatilho acionado.", "responsavel": "Empresa", "base_legal": "Condicionante de outorga"},
                     {"medida": "Renovações de outorga dos poços analisadas em conjunto, por aquífero.", "responsavel": "SP Águas", "base_legal": "Lei 9.433/1997"}],
    "lacunas": ["Níveis e vazões medidos nos poços.", "Reserva explotável oficial do aquífero na UGRHI.", "Separação, no relato da empresa, entre volume de rio e de poços."]})
# ——— Ar e queimadas
cadeias.append({"id": "qualidade_ar", "titulo": "Qualidade do ar e queimadas", "cor": "#cbd5e1", "nivel": "alto" if foc_med >= 20 or (ar and ar[0]["dist_km"] > 25) else "médio",
    "regra": "Alto quando a média é de 20 ou mais focos por ano a até 10 km, ou quando não há estação de qualidade do ar a menos de 25 km.",
    "sintese": f"Média de {br(foc_med, 0)} focos de queimada por ano a até 10 km (pico de {foc_max[1]} em {foc_max[0]}); a estação de qualidade do ar mais próxima fica a {br(ar[0]['dist_km'], 0)} km." if ar else f"Média de {br(foc_med, 0)} focos por ano a até 10 km.",
    "perigo": [item("Focos de queimada a até 10 km, 2015–2025", f"média {br(foc_med, 0)} por ano; máximo {foc_max[1]} em {foc_max[0]}", "INPE — Programa Queimadas"),
               item("Fontes fixas de combustão no entorno", f"{len([p for p in props('usinas_aneel') if p['dist_km'] <= 10 and p.get('tipo') == 'UTE'])} termelétricas a até 10 km (bagaço, licor negro, biomassa)", "ANEEL")],
    "exposicao": [item("População do município-sede", f"{br(pop_ult[1], 0)} habitantes ({pop_ult[0]})" if pop_ult[1] else None, "IBGE"),
                  item("Emergências químicas atendidas a até 10 km", f"{len(emerg10)} entre 2014 e 2026", "CETESB")],
    "sensibilidade": [item("Tema 'qualidade do ar' ficou fora do corte material da empresa", "relevante, não material (matriz de 2024)", "Relatório de sustentabilidade"),
                      item("Odor e material particulado: sem série pública local", "lacuna", None)],
    "capacidade": [item("Estação de monitoramento mais próxima", f"{ar[0].get('Nome') or ar[0].get('NOME') or 'estação'} a {br(ar[0]['dist_km'], 0)} km" if ar else "nenhuma no recorte", "CETESB — QUALAR"),
                   item("Eliminação gradativa da queima da palha da cana", "em vigor", "Lei estadual 11.241/2002")],
    "gatilhos": [{"indicador": "Focos de queimada a até 10 km", "gatilho": f"mais de {int(foc_med * 1.5) or 1} focos no ano (1,5 vez a média)", "limiar": "estatístico, a pactuar"},
                 {"indicador": "Material particulado e ozônio", "gatilho": "ultrapassagem do padrão diário", "limiar": "Decreto estadual 59.113/2013; Resolução CONAMA 491/2018"},
                 {"indicador": "Reclamações de odor registradas", "gatilho": "mais de um episódio por mês", "limiar": "a pactuar; não há limiar legal numérico para odor"}],
    "contingencia": [{"medida": "Plano de auxílio mútuo contra incêndios entre a fábrica, as usinas e os municípios, com brigadas e aceiros coordenados na estiagem.", "responsavel": "Empresas; Defesa Civil; Corpo de Bombeiros", "base_legal": "Lei 12.608/2012 (proteção e defesa civil)"},
                     {"medida": "Instalar estação de qualidade do ar no eixo Lençóis Paulista–Macatuba, com dados públicos.", "responsavel": "CETESB; empresas emissoras", "base_legal": "Condicionante de licença de operação"},
                     {"medida": "Canal único de registro de odor e fumaça, com resposta em prazo definido.", "responsavel": "Empresas; prefeituras", "base_legal": "Lei 12.527/2011 (acesso à informação)"}],
    "lacunas": ["Emissões atmosféricas da fábrica (MP, SOx, NOx, TRS) não constam do relato.", "Concentrações medidas no entorno."]})
# ——— Biodiversidade e uso do solo
cadeias.append({"id": "biodiversidade", "titulo": "Biodiversidade e uso do solo", "cor": "#4ade80", "nivel": "alto" if (vnu or 100) < 10 else "médio",
    "regra": "Alto quando a vegetação nativa cobre menos de 10 % do município-sede e a ameaça climática ao bioma cresce nos cenários.",
    "sintese": f"A vegetação nativa de {f['municipio']} caiu de {br(vn85)} % (1985) para {br(vnu)} % ({serie('mb_vegetacao_nativa_pct')[-1][0]}); a silvicultura nos municípios do raio foi de {br(sil85)} mil para {br(silu)} mil hectares." if vn85 else "Sem série de uso do solo.",
    "perigo": [item("Ameaça climática à integridade do bioma (0 a 1)", f"{br(bio, 2)} em 2017; {fx(c_bio)} em 2040" if bio is not None else None, "MCTI — AdaptaBrasil"),
               item("Expansão da silvicultura nos municípios do raio de 50 km", f"{br(sil85)} mil ha (1985) para {br(silu)} mil ha", "MapBiomas Coleção 11")],
    "exposicao": [item("Unidades de conservação a até 25 km", f"{len([u for u in ucs if u['dist_km'] <= 25])}; a mais próxima é {str(ucs[0]['nome_uc']).title()} ({br(ucs[0]['dist_km'])} km)" if ucs else None, "MMA — CNUC")],
    "sensibilidade": [item("Vegetação nativa remanescente no município-sede", f"{br(vnu)} % da área" if vnu else None, "MapBiomas Coleção 11"),
                      item("Cana-de-açúcar no município-sede", f"{br(val('mb_cana_pct'))} % da área" if val("mb_cana_pct") else None, "MapBiomas Coleção 11")],
    "capacidade": [item("Áreas de conservação e de alto valor declaradas pela empresa", "hectares em SP não informados no relato", "Relatório de sustentabilidade")],
    "gatilhos": [{"indicador": "Vegetação nativa no município e nas microbacias de captação", "gatilho": "qualquer perda líquida anual", "limiar": "Lei 12.651/2012 (APP e reserva legal, por imóvel); meta territorial a pactuar"},
                 {"indicador": "Conversão de pastagem ou nativa em silvicultura ou cana", "gatilho": "acima da tendência de 10 anos", "limiar": "estatístico, a pactuar"}],
    "contingencia": [{"medida": "Restauração de APPs em corredor ao longo do Rio Lençóis e afluentes, com metas compartilhadas entre silvicultura e cana.", "responsavel": "Empresas com base florestal e canavieira; comitê de bacia", "base_legal": "Lei 12.651/2012; cobrança pelo uso da água (Lei estadual 12.183/2005)"},
                     {"medida": "Publicar por município os hectares plantados, conservados e em restauração.", "responsavel": "Empresas", "base_legal": "Relato GRI 304/101"}],
    "lacunas": ["Raster de uso do solo em resolução nativa.", "Hectares de eucalipto e de conservação da empresa por município."]})
# ——— Comunidades e serviços públicos
setores = props("setores_censitarios")
def pop_set(km, grupos=None):
    return sum((p.get("pop_2022") or 0) for p in setores if p["dist_km"] <= km and (grupos is None or p.get("ipvs_grupo") in grupos))
cons = dict(map(tuple, serie("emp_construcao_pessoal_ocupado")))
cons_pico = max(((a, v) for a, v in cons.items() if 2019 <= a <= 2021), key=lambda x: x[1], default=None)
itbi = dict(map(tuple, serie("imo_itbi_real")))
med = lambda anos: statistics.mean([itbi[a] for a in anos if a in itbi]) / 1e6 if any(a in itbi for a in anos) else None
pico = star["obra_mao_de_obra_pico"] if star else None
pico_rima = rima["obra_mao_de_obra_pico"] if rima else None
cadeias.append({"id": "comunidades", "titulo": "Comunidades, habitação e serviços públicos", "cor": "#f472b6",
    "nivel": "alto" if pico and pop21 and pico / pop21 >= 0.10 else "médio",
    "regra": "Alto quando o pico de trabalhadores de uma obra equivale a 10 % ou mais da população do município-sede.",
    "sintese": (f"O pico da última grande obra variou de {br(pico_rima, 0)} trabalhadores (previsto no RIMA) a {br(pico, 0)} (imprensa): entre {br(pico_rima / pop21 * 100, 0)} % e {br(pico / pop21 * 100, 0)} % da população de {f['municipio']}." if pico and pico_rima and pop21 else "Sem dado de mão de obra de obra."),
    "perigo": [item("Novas obras licenciadas, em análise ou anunciadas no entorno", f"{len(futuros)} registros", "CETESB, ANEEL, ARTESP e outros"),
               item("Pico de mão de obra da última grande obra", f"{br(pico_rima, 0)} previstos; {br(pico, 0)} relatados (fontes divergentes)" if pico and pico_rima else None, "RIMA; imprensa — ver registro")],
    "exposicao": [item("População do município-sede", f"{br(pop_ult[1], 0)} ({pop_ult[0]})" if pop_ult[1] else None, "IBGE"),
                  item("Moradores a até 5 km e a até 10 km da fábrica", f"{br(pop_set(5), 0)} e {br(pop_set(10), 0)} pessoas (Censo 2022, por setor censitário)" if setores else None, "IBGE — Censo 2022"),
                  item("Em setores de vulnerabilidade alta ou muito alta a até 10 km", f"{br(pop_set(10, (5, 6)), 0)} pessoas; a até 5 km, {br(pop_set(5, (5, 6)), 0)}" if setores else None, "SEADE — IPVS 2022"),
                  item("Alojamento disperso em municípios vizinhos na última obra", (star or {}).get("obra_alojamento"), "empresa / imprensa")],
    "sensibilidade": [item("Emprego na construção no município-sede", f"{br(cons.get(2018, float('nan')), 0)} ocupados em 2018; {br(cons_pico[1], 0)} em {cons_pico[0]}; {br(cons.get(2022, float('nan')), 0)} em 2022" if cons_pico else None, "IBGE — CEMPRE"),
                      item("Leitos SUS por mil habitantes", f"{br(val('sau_leitos_sus_por_mil_hab', 2018) or float('nan'), 2)} em 2018; {br(val('sau_leitos_sus_por_mil_hab'), 2)} em {serie('sau_leitos_sus_por_mil_hab')[-1][0]}" if serie("sau_leitos_sus_por_mil_hab") else None, "DATASUS — CNES"),
                      item("Arrecadação de ITBI, em valores reais (indicador de aquecimento imobiliário)", f"{br(med(range(2014, 2019)))} milhões/ano em 2014–2018; {br(med(range(2019, 2022)))} em 2019–2021; {br(med(range(2022, 2026)))} em 2022–2025" if med(range(2014, 2019)) else None, "Tesouro Nacional — Siconfi"),
                      item("Domicílios alugados e vagos", f"alugados {br(val('imo_domicilios_alugados_pct', 2010) or float('nan'))} % (2010) para {br(val('imo_domicilios_alugados_pct'))} % (2022); vagos {br(val('imo_domicilios_vagos_pct', 2010) or float('nan'))} % para {br(val('imo_domicilios_vagos_pct'))} %" if serie("imo_domicilios_alugados_pct") else None, "IBGE — Censos"),
                      item("Atendimento em creche (matrículas sobre a população de 0 a 3 anos)", f"{br(val('edu_creche_taxa_atendimento', 2010) or float('nan'))} % (2010) para {br(val('edu_creche_taxa_atendimento'))} % (2022)" if serie("edu_creche_taxa_atendimento") else None, "INEP; IBGE"),
                      item("Terra indígena mais próxima", f"{br(ti['dist_km'])} km ({ti.get('etnia_nome')})" if ti else None, "FUNAI")],
    "capacidade": [item("Pessoal ocupado formal no município", f"{br(val('cempre_pessoal_ocupado', 2019) or float('nan'), 0)} em 2019 para {br(val('cempre_pessoal_ocupado'), 0)} em {serie('cempre_pessoal_ocupado')[-1][0]}" if serie("cempre_pessoal_ocupado") else None, "IBGE — CEMPRE"),
                   item("Canais de engajamento da empresa", "existentes (ver relato)", "Relatório de sustentabilidade")],
    "gatilhos": [{"indicador": "Pico de mão de obra previsto no pedido de licença", "gatilho": "acima de 5 % da população do município-sede, somado a outras obras no mesmo período", "limiar": "a pactuar; não há limiar legal"},
                 {"indicador": "Ocupação de leitos, vagas em creche e preço de aluguel", "gatilho": "variação acima da tendência nos 12 meses seguintes ao início da obra", "limiar": "linha de base municipal"},
                 {"indicador": "Desmobilização", "gatilho": "desligamentos acima de 500 trabalhadores em 90 dias", "limiar": "a pactuar"}],
    "contingencia": [{"medida": "Plano de afluxo de mão de obra por obra: alojamento planejado, contratação local com meta, reforço temporário de saúde e creche custeado pelo empreendedor.", "responsavel": "Empreendedor; prefeituras; CETESB", "base_legal": "Condicionante de licença de instalação; Lei 10.257/2001 (impacto de vizinhança)"},
                     {"medida": "Plano de desmobilização com garantia de verbas rescisórias das contratadas e recolocação.", "responsavel": "Empreendedor; contratadas; Ministério Público do Trabalho", "base_legal": "Legislação trabalhista; termo de compromisso"},
                     {"medida": "Painel público mensal durante a obra: trabalhadores alojados por município, atendimentos de saúde, ocorrências.", "responsavel": "Empreendedor; prefeituras", "base_legal": "Lei 12.527/2011"}],
    "lacunas": ["Preço de aluguel durante as obras (não há série pública; o ITBI é só um indicador indireto e Bauru também subiu no período).", "Fila de creche (não é pública).", "Percentual de mão de obra local.", "Renda por setor censitário de 2022 (o IBGE ainda não publicou; a disponível é de 2010).", "Consulta à Terra Indígena Araribá: sem protocolo, segundo o relato de 2023."]})
# ——— Malha viária
cadeias.append({"id": "malha_viaria", "titulo": "Malha viária e logística", "cor": "#fde68a", "nivel": "médio",
    "regra": "Médio por falta de dado de tráfego: o nível só pode ser graduado com contagem de veículos pesados e sinistros.",
    "sintese": "A empresa relata que cerca de 92 % da celulose segue de caminhão até Pederneiras. Não há série pública de tráfego pesado nem de sinistros nos trechos usados.",
    "perigo": [item("Tráfego de madeira e de celulose", "volume não informado", "Relatório de sustentabilidade")],
    "exposicao": [item("Emergências químicas em rodovia ou indústria a até 10 km", f"{len(emerg10)} (2014–2026)", "CETESB"),
                  item("Frota de caminhões-trator registrada no município-sede", f"{br(val('soc_frota_caminhoes_trator', 2018) or float('nan'), 0)} em 2018; {br(val('soc_frota_caminhoes_trator'), 0)} em {serie('soc_frota_caminhoes_trator')[-1][0]}" if serie("soc_frota_caminhoes_trator") else None, "SENATRAN"),
                  item("Sinistros de trânsito com caminhão no município-sede", ", ".join(f"{int(v)} em {a}" for a, v in serie("soc_sinistros_com_caminhao")[::2]) if serie("soc_sinistros_com_caminhao") else None, "Infosiga-SP")],
    "sensibilidade": [item("Trechos compartilhados com cana, combustíveis e tráfego urbano", "não quantificado", None)],
    "capacidade": [item("Alternativa ferroviária e hidroviária", "terminal intermodal de Pederneiras; ferrovia em uso parcial", "IBGE BC250; relato da empresa")],
    "gatilhos": [{"indicador": "Sinistros com veículos pesados nos trechos de acesso", "gatilho": "acima da média de 5 anos", "limiar": "linha de base do Infosiga-SP"}],
    "contingencia": [{"medida": "Plano logístico conjunto na safra e em obras: janelas de tráfego, rotas alternativas e meta de transferência para a ferrovia.", "responsavel": "Empresas; concessionária; ARTESP; prefeituras", "base_legal": "Contrato de concessão; condicionante de licença"}],
    "lacunas": ["Contagem de veículos pesados por trecho.", "Sinistros não fatais só existem a partir de 2019: não há 'antes' da obra para comparar."]})
# ——— Clima
cadeias.append({"id": "clima", "titulo": "Clima", "cor": "#fb923c", "nivel": "alto" if (r_h or 0) >= 0.5 else "médio",
    "regra": "Alto quando o índice de risco de estresse hídrico do AdaptaBrasil é de 0,5 ou mais no ano-base e cresce nos cenários.",
    "sintese": f"Risco de estresse hídrico de {br(r_h, 2)} em 2020, subindo para {fx(c_h)} nos cenários; ameaça de inundações e alagamentos em {br(inu, 2)}." if r_h is not None and inu is not None else "Sem índices climáticos carregados.",
    "perigo": [item("Risco de estresse hídrico (0 a 1)", f"{br(r_h, 2)} (2020); {fx(c_h)} (2030–2050)" if r_h is not None else None, "MCTI — AdaptaBrasil"),
               item("Ameaça de inundações, enxurradas e alagamentos (0 a 1)", f"{br(inu, 2)} (2015); {fx(c_inu)}" if inu is not None else None, "MCTI — AdaptaBrasil")],
    "exposicao": [item("Área urbanizada em risco de inundação no município-sede", f"{br(val('mbr_inundacao_total_ha'), 2)} ha" if val("mbr_inundacao_total_ha") is not None else None, "MapBiomas — risco climático")],
    "sensibilidade": [item("Dependência de água da indústria e da agricultura irrigada", f"{br(cap10['volume_anual_m3'] / 1e6)} milhões m³/ano outorgados a até 10 km", "ANA — CNARH")],
    "capacidade": [item("Defesa civil municipal e plano de contingência", "não localizado nas leis coletadas", None)],
    "gatilhos": [{"indicador": "Precipitação acumulada na estação seca", "gatilho": "abaixo do percentil 20 da série histórica", "limiar": "série do posto pluviométrico (HidroWeb)"}],
    "contingencia": [{"medida": "Plano municipal de contingência de estiagem articulado ao comitê de bacia e aos grandes usuários.", "responsavel": "Defesa Civil municipal; CBH-TJ", "base_legal": "Lei 12.608/2012; Lei 12.187/2009"}],
    "lacunas": ["Planos municipais de contingência e de adaptação.", "Série de vazões nos postos fluviométricos (arquivos baixados vieram vazios)."]})

for c in cadeias:
    c["cor_nivel"] = NIVEIS[c["nivel"]]
    for k in ("perigo", "exposicao", "sensibilidade", "capacidade"):
        c[k] = [i for i in c[k] if i["valor"]]
res = {"gerado_em": HOJE, "unidade": f["id"],
       "metodo": {"norma": "ISO 14091:2021 — Adaptação às mudanças climáticas: diretrizes para avaliação de vulnerabilidade, impactos e risco",
                  "sistema_em_risco": "O território compartilhado: componentes ambientais e sociais nos municípios do raio de análise. A unidade industrial é elemento exposto e fonte de pressão.",
                  "passos": [{"clausula": "5", "nome": "Preparar", "feito": "Contexto, objetivo, escopo (raios e bacia), horizonte 2026–2046 e reunião das informações disponíveis."},
                             {"clausula": "6.1", "nome": "Cadeias de impacto", "feito": "Uma cadeia por componente, com perigo, exposição, sensibilidade e capacidade adaptativa."},
                             {"clausula": "6.2–6.4", "nome": "Indicadores e agregação", "feito": "Indicadores de fontes oficiais; nível de atenção por regra explícita, sem índice composto."},
                             {"clausula": "6.5", "nome": "Capacidade adaptativa", "feito": "Instituições, instrumentos e monitoramento existentes; parte fica como lacuna."},
                             {"clausula": "6.6–6.8", "nome": "Interpretar e revisar", "feito": "Pontos de atenção e lacunas; revisão independente e participação ainda não realizadas."},
                             {"clausula": "7", "nome": "Comunicar", "feito": "Este painel e a pasta de dados; base para o planejamento de adaptação."}],
                  "nao_feito": "A norma pede abordagem participativa e revisão independente (5.9 e 6.8): esta análise é de gabinete, com dados secundários, e os níveis são juízos explícitos a validar."},
       "cadeias": cadeias,
       "renovacao_lo": {"vencimento": lo_venc, "pendentes": [{"empreendimento": e["empreendimento"], "tipo": e.get("tipo_licenca"), "fonte": e.get("fonte_url")} for e in pend],
                        "outorgas_vencem": venc, "outorgas_expiradas_no_cadastro": vencidas,
                        "contribuicao": ["Situa o pedido individual no efeito total: sub-bacia, aquífero e demais usuários.", "Indica condicionantes verificáveis: medição pública de vazões, estação de qualidade do ar, plano de afluxo de mão de obra.",
                                         "Mostra o que o relato corporativo não informa e o órgão pode requisitar.", "É triagem com dados secundários: não substitui monitoramento nem estudo hidrológico."]},
       "comite": {"proposta": "Grupo de grandes usuários de recursos naturais vinculado ao Comitê da Bacia Tietê-Jacaré, e não um fórum só de empresas.",
                  "porque": "O comitê de bacia é o fórum legal de gestão compartilhada, com assento de usuários, municípios e sociedade civil; um grupo paralelo só de indústrias teria menos legitimidade e nenhum poder de decisão sobre outorgas.",
                  "composicao": [{"quem": u["usuario"], "porque": f"{br(u['volume_anual_m3'] / 1e6)} milhões m³/ano outorgados; {br(u['dist_km'], 0)} km"} for u in maiores] +
                                [{"quem": "Prefeituras e serviços de água e esgoto dos municípios do raio de 10 km", "porque": "abastecimento público é uso prioritário"},
                                 {"quem": "CETESB e SP Águas", "porque": "licenciam e outorgam; detêm os dados de monitoramento"},
                                 {"quem": "Comunidades, sindicatos rurais e povos indígenas com vínculo ao território", "porque": "são os afetados; conferem legitimidade ao limiar"}],
                  "pauta": ["Pactuar limiares de atenção por componente e publicá-los.", "Compartilhar dados de captação, lançamento, emissões e mão de obra de obras.", "Coordenar contingências de estiagem e de incêndio.", "Avaliar em conjunto novos empreendimentos antes do licenciamento."],
                  "base_legal": "Lei 9.433/1997; Lei estadual 7.663/1991"},
       "aviso": "Contingências e composição do grupo são proposta da plataforma, derivada de dados secundários. Não são planos oficiais e precisam de validação com os atores do território."}
(out / "riscos.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
register(f, "riscos", {"titulo": "Análise de risco do território e proposta de contingências", "dimensao": "cumulativo", "n_feicoes": len(cadeias),
                       "fonte": "Elaboração da plataforma a partir das camadas e indicadores carregados; estrutura da ISO 14091:2021", "metodo": "Cadeias de impacto por componente; nível de atenção por regra explícita.",
                       "limitacoes": "Análise de gabinete com dados secundários; níveis e contingências são proposta a validar; não é plano oficial."})
for c in cadeias:
    print(c["nivel"].upper().ljust(8), c["titulo"], "|", c["sintese"][:170])
print("LO vence:", lo_venc, "| pendentes:", len(pend), "| outorgas vencem:", venc, "| unidade:", cnpj_unid, round(vol_unid, 1), "Mm3 |", len(da_unid), "captações")
