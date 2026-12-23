"""Etapa 5 — marco legal: classifica as normas coletadas pelo pesquisador (federal, estadual e
municipais) por componente ambiental/social (VEC) e por tipo de instrumento.
A classificação é AUTOMÁTICA por palavras-chave na ementa — serve de triagem e deve ser revisada."""
import csv, json, re, sys, unicodedata, collections
from common import *

f = facility(); out = out_dir(f)
BASE = f"{EXT}/[2026] DOUTORADO/01. DADOS SECUNDÁRIOS/03. LEIS/dados_coletados"
csv.field_size_limit(10**9)


def norm(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


VEC = {
    "agua": r"\bagua|hidric|saneamento|esgot|mananci|bacia hidro|corrego|nascente|outorga|efluente|abastecimento|drenagem|\brio\b|aquifero|poco",
    "qualidade_ar": r"queima|atmosfer|poluicao do ar|emiss(ao|oes)|fumaca|odor|ruido|poluicao sonora|palha da cana",
    "biodiversidade": r"\bflora\b|\bfauna\b|vegeta|florest|arboriza|preservacao permanente|unidade de conservacao|area de protecao ambiental|\bapa\b|reflorest|eucalipt|silvicult|\bmata\b|animais silvestres|biodivers|cerrado",
    "uso_do_solo": r"plano diretor|zoneamento|uso e ocupacao|parcelamento do solo|loteamento|perimetro urbano|expansao urbana|uso do solo|zona (industrial|rural|urbana)",
    "malha_viaria": r"transito|rodovi|estrada|vicinal|transporte de carga|caminh|ferrovi|veiculos pesados|mobilidade|sistema viario",
    "comunidades": r"indigena|quilombol|assentamento|habitac|moradia|comunidades tradicionais|interesse social|vulnerab|agricultura familiar",
    "clima": r"clima|mudancas climaticas|carbono|efeito estufa|energia (renovavel|solar|limpa)|defesa civil|estiagem|enchente|inundac|desastre|queimadas|incendio",
    "residuos": r"residuo|\blixo\b|aterro|coleta seletiva|reciclag|logistica reversa|entulho",
}
INSTR = {
    "licenciamento_e_controle": r"licenciamento|licenca ambiental|impacto ambiental|estudo de impacto|impacto de vizinhanca|fiscalizacao ambiental|compensacao ambiental|infrac(ao|oes) ambienta|codigo (ambiental|de meio ambiente)|politica (municipal|estadual|nacional) d[eo] meio ambiente|conselho (municipal )?d[eo] (defesa do )?meio ambiente|comdema|condema",
    "inducao_industrial": r"distrito industrial|incentivo[s]? (fisca|a[os]? (industri|empresa)|economic|para (instalacao|implantacao))|doacao de (area|imovel|terreno)|concessao de direito real de uso|desenvolvimento (economico|industrial)|instalacao de (industria|empresa)|polo industrial|parque industrial|expansao (da )?(industria|fabrica)",
    "planejamento_territorial": r"plano diretor|zoneamento|perimetro urbano|plano (municipal|estadual) de (saneamento|recursos hidricos|mobilidade|habitacao|residuos|arborizacao)|plano de bacia",
    "tributacao_ambiental": r"iptu verde|icms ecologico|taxa de (controle|fiscalizacao) ambiental|pagamento por servicos ambientais|incentivo.*(ambienta|sustenta|energia solar)",
    "recursos_hidricos": r"recursos hidricos|comite de bacia|cobranca pelo uso|outorga|fehidro",
}
RX_V = {k: re.compile(v) for k, v in VEC.items()}
RX_I = {k: re.compile(v) for k, v in INSTR.items()}

rows = []
with open(f"{BASE}/indice_geral_leis.csv", encoding="utf-8-sig", newline="") as fh:
    for r in csv.DictReader(fh):
        e = norm(r["ementa"])
        vecs = [k for k, rx in RX_V.items() if rx.search(e)]
        ins = [k for k, rx in RX_I.items() if rx.search(e)]
        amb = "Ambiental" in (r["categorias"] or "")
        if not (vecs or ins) or (r["esfera"] != "Municipal" and not (amb or ins)):
            continue
        try:
            ano = int(float(r["ano"]))
        except Exception:  # noqa: BLE001
            ano = None
        em = re.sub(r"\s+", " ", r["ementa"] or "").strip()
        rows.append({"esfera": r["esfera"], "local": r["municipio"] or ("São Paulo (estado)" if r["esfera"] == "Estadual" else "Brasil"), "tipo": r["tipo"],
                     "numero": r["numero"], "data": r["data"], "ano": ano, "ementa": em[:260] + ("…" if len(em) > 260 else ""),
                     "situacao": r["situacao"], "url": r["fonte_url"], "vecs": vecs, "instrumentos": ins})
rows.sort(key=lambda x: (x["ano"] or 0, x["data"] or ""), reverse=True)
por_ano = collections.defaultdict(lambda: collections.Counter())
for r in rows:
    if r["ano"] and r["ano"] >= 1970:
        for v in r["vecs"] or ["outros"]:
            por_ano[r["ano"]][v] += 1
res = {"gerado_em": HOJE, "total_indexado": sum(1 for _ in open(f"{BASE}/indice_geral_leis.csv", encoding="utf-8-sig")) - 1, "n": len(rows),
       "metodo": "Classificação automática por palavras-chave na ementa (expressões regulares); cada norma pode receber mais de um componente.",
       "limitacoes": "Triagem: não substitui leitura jurídica; vigência conforme a coluna 'situação' da coleta original.",
       "por_local": dict(collections.Counter(r["local"] for r in rows)), "por_vec": dict(collections.Counter(v for r in rows for v in r["vecs"])),
       "por_instrumento": dict(collections.Counter(v for r in rows for v in r["instrumentos"])),
       "por_ano": {str(a): dict(c) for a, c in sorted(por_ano.items())}, "normas": rows}
(out / "leis.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
register(f, "leis", {"titulo": "Marco legal classificado por componente", "dimensao": "conformidade", "n_feicoes": len(rows),
                     "fonte": "Coleta do pesquisador: câmaras e prefeituras municipais, ALESP e Senado/Planalto (índice geral de 5.559 normas)",
                     "metodo": res["metodo"], "limitacoes": res["limitacoes"]})
print("normas classificadas:", len(rows), "de", res["total_indexado"])
print("por local:", res["por_local"]); print("por VEC:", res["por_vec"]); print("instrumentos:", res["por_instrumento"])
ind = [r for r in rows if "inducao_industrial" in r["instrumentos"] and r["esfera"] == "Municipal" and (r["ano"] or 0) >= 2022]
print("indução industrial municipal desde 2022:", len(ind))
for r in ind[:12]:
    print("  ", r["local"], r["data"], "|", r["ementa"][:150])
