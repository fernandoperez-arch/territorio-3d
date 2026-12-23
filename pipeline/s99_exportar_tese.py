"""Etapa 99 — exporta TODOS os dados secundários usados pela plataforma para uma pasta avulsa,
organizada por tema, em CSV (abre no Excel) e GeoJSON (abre no QGIS), com planilha de fontes,
dicionário de variáveis e referências. Não inclui cadastros com CPF."""
import csv, json, shutil, datetime as dt
from pathlib import Path
import geopandas as gpd
from common import *

f = facility(); src = out_dir(f)
dst = ROOT / "dados_secundarios_tese"
if dst.exists():
    shutil.rmtree(dst)
dst.mkdir()
cat = json.loads((src / "catalogo.json").read_text())
J = lambda n: json.loads((src / n).read_text()) if (src / n).exists() else None
TEMAS = {"01_territorio": "Recorte territorial", "02_agua": "Recursos hídricos", "03_uso_do_solo_e_biodiversidade": "Uso do solo e biodiversidade", "04_clima_e_ar": "Clima, queimadas e qualidade do ar",
         "05_populacao_e_social": "População, vulnerabilidade, saúde, educação e habitação", "06_saneamento_e_residuos": "Saneamento básico, resíduos e aterros",
         "07_economia_e_empresas": "Atividades econômicas e empresas", "08_infraestrutura": "Infraestrutura e logística", "09_licencas_e_projetos": "Licenças, processos, projetos e mão de obra",
         "10_leis": "Catálogo legal", "11_relato_da_empresa": "Relato de sustentabilidade da empresa", "12_riscos_e_contingencia": "Análise de risco e contingências", "13_modelo_3d": "Modelo 3D do sítio"}
CAMADA = {"raios": "01_territorio", "municipios": "01_territorio", "contexto_uf": "01_territorio", "unidade": "01_territorio",
          "hidrografia": "02_agua", "massas_dagua": "02_agua", "captacoes": "02_agua", "balanco_hidrico": "02_agua", "ugrhi": "02_agua", "iqa": "02_agua", "ish_ana": "02_agua", "aquiferos": "02_agua",
          "balanco_ana_2020": "02_agua", "balanco_ana_2040": "02_agua", "balanco_ana_2040_mc": "02_agua", "ucs": "03_uso_do_solo_e_biodiversidade",
          "focos_queimadas": "04_clima_e_ar", "estacoes_ar": "04_clima_e_ar", "emergencias_quimicas": "04_clima_e_ar",
          "terras_indigenas": "05_populacao_e_social", "localidades": "05_populacao_e_social", "areas_urbanas": "05_populacao_e_social", "setores_censitarios": "05_populacao_e_social",
          "aterros": "06_saneamento_e_residuos", "aterros_etes": "06_saneamento_e_residuos", "areas_contaminadas": "06_saneamento_e_residuos",
          "usinas_aneel": "07_economia_e_empresas", "mineracao_anm": "07_economia_e_empresas", "empresas": "07_economia_e_empresas",
          "rodovias": "08_infraestrutura", "ferrovias": "08_infraestrutura", "hidrovia": "08_infraestrutura", "linhas_transmissao": "08_infraestrutura", "energia_ibge": "08_infraestrutura",
          "previstos": "09_licencas_e_projetos", "edificios": "13_modelo_3d", "sitio_elementos": "13_modelo_3d"}
fontes, dic = [], []


def pasta(t):
    p = dst / t; p.mkdir(exist_ok=True); return p


def grava_csv(path, linhas, cols=None):
    linhas = [{k: (v.tolist() if hasattr(v, "tolist") else v) for k, v in l.items()} for l in linhas]   # arrays do geopandas viram listas
    if not linhas:
        return 0
    cols = cols or list(dict.fromkeys(k for l in linhas for k in l))
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", delimiter=";")
        w.writeheader()
        for l in linhas:
            w.writerow({k: (" | ".join(map(str, v)) if isinstance(v, list) else json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v) for k, v in l.items()})
    for c in cols:
        dic.append({"arquivo": str(path.relative_to(dst)), "variavel": c, "exemplo": next((str(l.get(c))[:80] for l in linhas if l.get(c) not in (None, "")), "")})
    return len(linhas)


def fonte(tema, arq, meta, n, iid=""):
    d = meta.get("data_acesso") or HOJE
    mes = ["jan.", "fev.", "mar.", "abr.", "maio", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."][int(d[5:7]) - 1]
    ref = f"{(meta.get('fonte') or '').split(' — ')[0].upper()}. {meta.get('titulo') or iid}." + (f" Disponível em: {meta['url']}." if meta.get("url") else "") + f" Acesso em: {int(d[8:10])} {mes} {d[:4]}."
    fontes.append({"tema": TEMAS[tema], "arquivo": str(arq.relative_to(dst)), "conjunto": meta.get("titulo") or iid, "fonte": meta.get("fonte"), "url": meta.get("url"), "data_acesso": d,
                   "ano_referencia": meta.get("ano_referencia"), "escala_ou_resolucao": meta.get("escala") or meta.get("resolucao"), "cobertura": meta.get("cobertura"), "metodo": meta.get("metodo"),
                   "limitacoes": meta.get("limitacoes"), "n_registros": n, "referencia_gerada": ref})


# ——— camadas geográficas: GeoJSON + CSV de atributos (com longitude/latitude de referência)
for arq in sorted(src.glob("*.geojson")):
    lid = arq.stem; tema = CAMADA.get(lid, "01_territorio"); p = pasta(tema)
    shutil.copy(arq, p / arq.name)
    try:
        g = gpd.read_file(arq)
        c = g.geometry.representative_point()
        linhas = g.drop(columns="geometry").assign(longitude=c.x.round(5), latitude=c.y.round(5)).to_dict("records")
        n = grava_csv(p / f"{lid}.csv", linhas)
    except Exception as e:  # noqa: BLE001
        n = 0; print("  aviso", lid, str(e)[:80])
    fonte(tema, p / arq.name, cat.get(lid, {"titulo": lid}), n, lid)

# ——— indicadores municipais (formato longo, por tema) + cenários + metadados
muns = {m["codigo_ibge"]: m["nome"] for m in J("municipios.json")}
grupo = lambda i: ("06_saneamento_e_residuos" if i["id"].startswith(("san_", "res_", "snis_")) or any(k in i["id"] for k in ("esgoto", "lixo", "agua_rede")) else
                   "03_uso_do_solo_e_biodiversidade" if i["vec"] in ("uso_do_solo", "biodiversidade") else "02_agua" if i["vec"] in ("agua_superficial", "agua_subterranea") else
                   "04_clima_e_ar" if i["vec"] in ("clima", "qualidade_ar") else "07_economia_e_empresas" if i["vec"] in ("economia", "emprego_renda") or i["id"].startswith("emp_") else
                   "08_infraestrutura" if i["vec"] == "malha_viaria" else "05_populacao_e_social")
series, cen, meta_i = {}, [], []
for arq_i in ("indicadores.json", "indicadores_saneamento.json", "indicadores_social.json"):
    d = J(arq_i)
    for i in (d or {}).get("indicadores", []):
        t = grupo(i)
        for cod, s in i.get("series", {}).items():
            for a, v in s:
                series.setdefault(t, []).append({"indicador": i["id"], "nome": i["nome"], "unidade": i.get("unidade"), "codigo_ibge": cod, "municipio": muns.get(cod, cod), "ano": a, "valor": v, "fonte": i.get("fonte")})
        for cod, cs in (i.get("cenarios") or {}).items():
            for k, v in cs.items():
                cen.append({"indicador": i["id"], "nome": i["nome"], "codigo_ibge": cod, "municipio": muns.get(cod, cod), "cenario": k, "valor": v, "fonte": i.get("fonte")})
        meta_i.append({"indicador": i["id"], "nome": i["nome"], "tema": TEMAS[t], "componente": i.get("vec"), "unidade": i.get("unidade"), "fonte": i.get("fonte"), "url": i.get("url"), "tabela": i.get("tabela"),
                       "metodo": i.get("metodo"), "limitacoes": i.get("limitacoes"), "arquivo_dados": f"{t}/indicadores_municipais.csv", "n_municipios": len(i.get("series", {}))})
    for l in (d or {}).get("lacunas", []):
        series.setdefault("_lac", []).append({"origem": arq_i, **l})
for t, linhas in series.items():
    if t == "_lac":
        continue
    n = grava_csv(pasta(t) / "indicadores_municipais.csv", linhas)
    fonte(t, pasta(t) / "indicadores_municipais.csv", {"titulo": f"Indicadores municipais em série — {TEMAS[t]}", "fonte": "Diversas (coluna 'fonte' de cada linha; ver 00_indicadores_metadados.csv)",
                                                         "metodo": "Formato longo: uma linha por indicador, município e ano.", "cobertura": f"{len(muns)} municípios do raio de 50 km"}, n)
grava_csv(dst / "00_indicadores_metadados.csv", meta_i)
grava_csv(dst / "00_indicadores_cenarios_futuros.csv", cen)
grava_csv(dst / "00_lacunas_de_dados.csv", series.get("_lac", []) + [{"origem": n, **l} for n in ("lacunas_camadas.json", "lacunas_agua.json") for l in (J(n) or [])])

# ——— tabelas específicas
p = pasta("01_territorio"); grava_csv(p / "municipios_do_raio.csv", J("municipios.json"))
p = pasta("02_agua"); ag = J("agua_resumo.json") or {}
for k in ("por_finalidade", "por_municipio", "por_sub_ugrhi", "por_ano_validade", "maiores_usuarios_pj", "por_raio"):
    grava_csv(p / f"outorgas_{k}.csv", ag.get(k, []))
grava_csv(p / "subbacias_demanda_e_q95.csv", (J("subbacias.json") or {}).get("subbacias", []))
ana = J("balanco_ana_resumo.json") or {"cenarios": []}
grava_csv(p / "balanco_ana_resumo.csv", [{"cenario": c["rotulo"], **{f"sitio_{k}": v for k, v in (c.get("sitio") or {}).items()}, **{f"tronco_{k}": v for k, v in (c.get("tronco") or {}).items()}} for c in ana["cenarios"]])
p = pasta("06_saneamento_e_residuos"); sc = (J("saneamento_cadastro.json") or {}).get("municipios", {})
grava_csv(p / "prestadores_por_municipio.csv", [{"codigo_ibge": c, **{k: v for k, v in m.items() if k != "destino_residuos"}} for c, m in sc.items()])
grava_csv(p / "destino_dos_residuos_por_ano.csv", [{"codigo_ibge": c, "municipio": m.get("nome"), **d} for c, m in sc.items() for d in m.get("destino_residuos", [])])
fx = J("fluxos_residuos.json") or {}
if fx.get("fluxos"):
    n = grava_csv(p / "fluxos_de_residuos_entre_municipios.csv", [{k: v for k, v in x.items() if k not in ("de", "para")} for x in fx["fluxos"]])
    fonte("06_saneamento_e_residuos", p / "fluxos_de_residuos_entre_municipios.csv", cat.get("fluxos_residuos", {}), len(fx["fluxos"]), "fluxos_residuos")
p = pasta("07_economia_e_empresas"); em = J("empresas.json") or {}
grava_csv(p / "empresas_pessoas_juridicas.csv", em.get("empresas", []))
grava_csv(p / "estabelecimentos_por_municipio_e_secao_cnae.csv", em.get("por_municipio", []))
grava_csv(p / "industrias_abertas_por_ano.csv", [{"ano": a, "industrias_secoes_BCDE": n, "industria_de_transformacao": c} for a, n, c in em.get("aberturas_industria_por_ano", [])])
if em:
    fonte("07_economia_e_empresas", p / "empresas_pessoas_juridicas.csv", cat.get("empresas", {}), len(em.get("empresas", [])), "empresas")
p = pasta("09_licencas_e_projetos"); grava_csv(p / "licencas_processos_projetos.csv", J("empreendimentos.json") or [])
fonte("09_licencas_e_projetos", p / "licencas_processos_projetos.csv", cat.get("previstos", {}), len(J("empreendimentos.json") or []), "previstos")
for n in ("licenciamento_marco_legal_prazos.md", "licenciamento_lacunas.md", "licenciamento_mao_de_obra_efeitos.md"):
    if (ROOT / "docs" / n).exists():
        shutil.copy(ROOT / "docs" / n, p / n.replace("licenciamento_", ""))
p = pasta("10_leis"); lc = ROOT / "data" / "processed" / "leis" / "leis_classificadas.csv"
if lc.exists():
    with open(lc, encoding="utf-8-sig", newline="") as fh:
        todas = list(csv.DictReader(fh))
    grava_csv(p / "leis_classificadas.csv", todas)
    grava_csv(p / "marcos_legais.csv", [l for l in todas if l.get("marco")])
    fonte("10_leis", p / "leis_classificadas.csv", cat.get("leis", {}), len(todas), "leis")
p = pasta("11_relato_da_empresa"); rel = J("relato_empresa.json")
if rel:
    grava_csv(p / "temas_de_materialidade.csv", rel["materialidade"]["temas"])
    grava_csv(p / "indicadores_relatados.csv", [{"componente": i["vec"], "indicador": i["indicador"], "gri": i.get("gri"), "escopo": i["escopo"], "ano": s["ano"], "valor": s["valor"], "unidade": s.get("unidade"),
                                                 "ano_relatorio": i["ano_relatorio"], "pagina_pdf": i["pagina"], "citacao": i.get("citacao"), "observacao": i.get("observacao")} for i in rel["indicadores"] for s in i["serie"]])
    grava_csv(p / "planos_de_expansao.csv", rel.get("planos_de_expansao_e_investimentos", []))
    grava_csv(p / "lacunas_do_relato_para_aic.csv", [{"lacuna": l} for l in rel.get("lacunas_para_aic", [])])
    fonte("11_relato_da_empresa", p / "indicadores_relatados.csv", {"titulo": "Relatórios de Sustentabilidade Bracell 2023, 2024 e 2025 — extração estruturada", "fonte": "Bracell — Relatórios de Sustentabilidade",
          "url": "https://www.bracell.com/sustentabilidade/relatorios-de-sustentabilidade/", "metodo": "Extração do texto dos PDFs com página de origem.", "limitacoes": "A classificação 'territorialmente mediado' é do pesquisador, não do relatório."}, len(rel["indicadores"]))
p = pasta("12_riscos_e_contingencia"); ri = J("riscos.json")
if ri:
    grava_csv(p / "pontos_de_atencao.csv", [{"componente": c["titulo"], "nivel": c["nivel"], "regra": c["regra"], "sintese": c["sintese"], "lacunas": c["lacunas"]} for c in ri["cadeias"]])
    grava_csv(p / "cadeias_de_impacto.csv", [{"componente": c["titulo"], "elemento": k, **i} for c in ri["cadeias"] for k in ("perigo", "exposicao", "sensibilidade", "capacidade") for i in c[k]])
    grava_csv(p / "gatilhos.csv", [{"componente": c["titulo"], **g} for c in ri["cadeias"] for g in c["gatilhos"]])
    grava_csv(p / "contingencias_propostas.csv", [{"componente": c["titulo"], **m} for c in ri["cadeias"] for m in c["contingencia"]])
    grava_csv(p / "forum_de_grandes_usuarios.csv", ri["comite"]["composicao"])
    shutil.copy(src / "riscos.json", p / "riscos.json")
    fonte("12_riscos_e_contingencia", p / "pontos_de_atencao.csv", cat.get("riscos", {}), len(ri["cadeias"]), "riscos")
p = pasta("13_modelo_3d")
if (src / "modelo_sitio.glb").exists():
    shutil.copy(src / "modelo_sitio.glb", p / "modelo_sitio.glb")
shutil.copy(src / "catalogo.json", dst / "00_catalogo_de_proveniencia.json")
cap = ROOT / "docs" / "capturas"
if cap.exists():
    shutil.copytree(cap, dst / "figuras", ignore=shutil.ignore_patterns("teste*", "saida*"))

grava_csv(dst / "00_fontes.csv", sorted(fontes, key=lambda x: x["arquivo"]))
grava_csv(dst / "00_dicionario_de_variaveis.csv", dic[:])
n_arq = sum(1 for _ in dst.rglob("*") if _.is_file())
tam = sum(p.stat().st_size for p in dst.rglob("*") if p.is_file()) / 1e6
linhas_tema = "\n".join(f"| `{t}/` | {TEMAS[t]} | {len(list((dst / t).glob('*')))} |" for t in TEMAS if (dst / t).exists())
(dst / "LEIA-ME.md").write_text(f"""# Dados secundários — {f['empresa']}, {f['municipio']} ({f['uf']})

Gerado em {dt.date.today().strftime('%d/%m/%Y')} por `pipeline/s99_exportar_tese.py`. Reúne todos os dados secundários usados na plataforma Território 3D para o raio de {max(f['raios_km'])} km ({len(muns)} municípios). {n_arq} arquivos, {tam:.0f} MB.

## Como está organizado

| Pasta | Conteúdo | Arquivos |
|---|---|---|
{linhas_tema}
| `figuras/` | Capturas da plataforma | — |

Na raiz:

- `00_fontes.csv` — um registro por arquivo: fonte, URL, data de acesso, ano de referência, escala, método, limitações e uma referência gerada automaticamente (ajustar à ABNT NBR 6023).
- `00_indicadores_metadados.csv` — os indicadores municipais, com fonte, tabela, método e limitações.
- `00_indicadores_cenarios_futuros.csv` — cenários (AdaptaBrasil 2030/2040/2050).
- `00_dicionario_de_variaveis.csv` — todas as colunas de todos os CSV, com exemplo de valor.
- `00_lacunas_de_dados.csv` — o que não foi possível obter e como obter.
- `00_catalogo_de_proveniencia.json` — o catálogo usado pela plataforma.

## Formatos

- **CSV**: separador ponto e vírgula, UTF-8 com BOM (abre direto no Excel). Decimal com ponto.
- **GeoJSON**: WGS 84 (EPSG:4326); abre no QGIS. Cada camada tem um CSV de atributos com `longitude` e `latitude` de referência.
- `indicadores_municipais.csv` de cada tema está em formato longo: uma linha por indicador, município e ano.

## Cuidados ao usar na tese

- Proximidade não é causalidade: distâncias e contagens por raio são triagem.
- Vazão outorgada é teto autorizado, não consumo medido. A Q95 das sub-bacias é estimada.
- Classificações automáticas (leis por palavra-chave; temas "territorialmente mediados"; níveis de atenção) são do pesquisador e da plataforma, não das fontes.
- Contingências e composição do fórum são proposta a validar com os atores; não são planos oficiais.
- Alturas do modelo 3D são estimadas.
- Cadastros com CPF (outorgas de pessoa física) não estão aqui; usuários pessoa física aparecem anonimizados. Empresários individuais entram só em contagens.
- Dados de mão de obra de obra vêm de documentos de empresa e de imprensa, com valores divergentes: ver a coluna de observação.
- Confira a data de acesso em `00_fontes.csv`: cadastros (outorgas, licenças, CNPJ) mudam.
""")
print(n_arq, "arquivos |", round(tam), "MB |", len(fontes), "fontes |", len(meta_i), "indicadores |", len(dic), "variáveis")
for t in TEMAS:
    if (dst / t).exists():
        print("  ", t, len(list((dst / t).glob("*"))))
