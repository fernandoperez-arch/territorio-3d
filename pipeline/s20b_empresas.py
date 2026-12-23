"""Etapa 20b — empresas do entorno: junta estabelecimentos ativos (RFB) às empresas, classifica por CNAE,
gera estatísticas (todas as naturezas, agregadas) e a lista nominal de pessoas jurídicas em atividades
potencialmente poluidoras ou de grande pressão sobre recursos. Geocodifica as de maior porte nos municípios
do raio de 10 km (Nominatim/OpenStreetMap, 1 requisição por segundo)."""
import csv, json, re, sys, time, urllib.parse, collections
from common import *

f = facility(); out = out_dir(f)
proc = ROOT / "data" / "processed"
emp = json.loads((proc / f"empresas_{f['id']}.json").read_text())
cnaes = json.loads((proc / "rfb_cnaes.json").read_text())
nat = json.loads((proc / "rfb_naturezas.json").read_text())
muns = {m["codigo_ibge"]: m for m in json.loads((out / "municipios.json").read_text())}
SECOES = [(1, 3, "A", "Agropecuária e produção florestal"), (5, 9, "B", "Indústrias extrativas"), (10, 33, "C", "Indústrias de transformação"), (35, 35, "D", "Eletricidade e gás"),
          (36, 39, "E", "Água, esgoto e resíduos"), (41, 43, "F", "Construção"), (45, 47, "G", "Comércio"), (49, 53, "H", "Transporte e armazenagem"), (55, 56, "I", "Alojamento e alimentação"),
          (58, 63, "J", "Informação e comunicação"), (64, 66, "K", "Finanças"), (68, 68, "L", "Imobiliárias"), (69, 75, "M", "Profissionais e técnicas"), (77, 82, "N", "Administrativas"),
          (84, 84, "O", "Administração pública"), (85, 85, "P", "Educação"), (86, 88, "Q", "Saúde e serviços sociais"), (90, 93, "R", "Artes e esportes"), (94, 96, "S", "Outros serviços"), (97, 99, "T", "Outros")]
PORTE = {"00": "Não informado", "01": "Microempresa", "03": "Pequeno porte", "05": "Demais (médio e grande)"}


def secao(cnae):
    try:
        d = int(cnae[:2])
    except Exception:  # noqa: BLE001
        return "?", "Não classificado"
    for a, b, s, n in SECOES:
        if a <= d <= b:
            return s, n
    return "?", "Não classificado"


def pressao(cnae):
    s, _ = secao(cnae)
    return s in "BCDE" or (s == "A" and cnae[:2] in ("01", "02")) or (s == "H" and cnae[:2] in ("49", "50", "52")) or cnae[:4] in ("4731", "4681", "4682", "4684", "4687")


cont_sec = collections.Counter(); cont_mun = collections.defaultdict(collections.Counter); aberturas = collections.defaultdict(collections.Counter)
lista = []; total = 0
with (proc / f"estabelecimentos_{f['id']}.csv").open(encoding="utf-8", newline="") as fh:
    for r in csv.DictReader(fh):
        total += 1
        s, sn = secao(r["cnae_principal"])
        cont_sec[s] += 1; cont_mun[r["codigo_ibge"]][s] += 1
        ano = r["data_inicio"][:4]
        if s in "BCDE" and ano.isdigit() and 1950 <= int(ano) <= 2026:
            aberturas[int(ano)][s] += 1
        e = emp.get(r["cnpj_basico"])
        if not e or not pressao(r["cnae_principal"]):
            continue
        if e["natureza"] in ("2135", "4081", "4090", "4120") or e["natureza"].startswith("4"):   # empresário individual / pessoa física: fora da lista nominal
            continue
        c = r["cnpj"]
        lista.append({"cnpj": f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}", "razao_social": e["razao_social"].title(), "nome_fantasia": r["nome_fantasia"].title() or None,
                      "estabelecimento": r["matriz_filial"], "cnae": r["cnae_principal"], "atividade": cnaes.get(r["cnae_principal"], ""), "secao": s, "secao_nome": sn,
                      "natureza": nat.get(e["natureza"], e["natureza"]), "porte": PORTE.get(e["porte"], e["porte"]),
                      "capital_social": float(e["capital_social"].replace(",", ".") or 0), "inicio": f"{r['data_inicio'][:4]}-{r['data_inicio'][4:6]}-{r['data_inicio'][6:]}" if len(r["data_inicio"]) == 8 else None,
                      "endereco": ", ".join(x for x in (r["logradouro"].title(), r["numero"], r["bairro"].title()) if x and x != "Sn"), "cep": r["cep"],
                      "municipio": r["municipio"], "codigo_ibge": r["codigo_ibge"], "dist_municipio_km": muns[r["codigo_ibge"]]["dist_km"], "_log": r["logradouro"], "_num": r["numero"]})

# geocodificação: médio/grande porte das seções B, C, D, E nos municípios até 10 km
alvo = [x for x in lista if x["porte"].startswith("Demais") and x["secao"] in "BCDE" and x["dist_municipio_km"] <= 10]
alvo.sort(key=lambda x: -x["capital_social"])
print(f"{total} estabelecimentos ativos | {len(lista)} PJ em atividades de pressão | geocodificar {len(alvo)}", flush=True)
ok = 0
for i, x in enumerate(alvo[:320]):
    rua = re.sub(r"\s+", " ", f"{x['_num'] if x['_num'].isdigit() else ''} {x['_log']}").strip()
    if not rua:
        continue
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({"street": rua, "city": x["municipio"], "state": "São Paulo", "country": "Brasil", "format": "jsonv2", "limit": 1})
    cached = (CACHE / __import__("hashlib").sha1(url.encode()).hexdigest()).exists()
    try:
        res = fetch_json(url, timeout=30, tries=2)
    except Exception:  # noqa: BLE001
        res = []
    if not cached:
        time.sleep(1.05)
    if res:
        lat, lon = float(res[0]["lat"]), float(res[0]["lon"])
        d = dist_km(f["lat"], f["lon"], lat, lon)
        if d <= 80:
            x.update({"lat": round(lat, 5), "lon": round(lon, 5), "dist_km": round(d, 2), "precisao": "endereço aproximado (Nominatim/OpenStreetMap)"}); ok += 1
    if i % 40 == 0:
        print(f"   geocodificação {i}/{min(320, len(alvo))} — {ok} localizadas", flush=True)
for x in lista:
    x.pop("_log", None); x.pop("_num", None)

feats = [{"type": "Feature", "properties": {k: v for k, v in x.items() if k not in ("lat", "lon")}, "geometry": {"type": "Point", "coordinates": [x["lon"], x["lat"]]}} for x in lista if "lat" in x]
(out / "empresas.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False, separators=(",", ":")))
lista.sort(key=lambda x: (-x["capital_social"]))
resumo = {"gerado_em": HOJE, "referencia": "2026-10", "total_estabelecimentos_ativos": total, "n_lista_nominal": len(lista), "n_geocodificadas": len(feats),
          "secoes": {s: n for _, _, s, n in SECOES}, "por_secao": dict(cont_sec),
          "por_municipio": [{"codigo_ibge": c, "nome": muns[c]["nome"], "dist_km": muns[c]["dist_km"], "total": sum(v.values()), **{s: v.get(s, 0) for s in "ABCDEFH"}} for c, v in sorted(cont_mun.items(), key=lambda kv: muns[kv[0]]["dist_km"])],
          "aberturas_industria_por_ano": [[a, sum(v.values()), v.get("C", 0)] for a, v in sorted(aberturas.items())],
          "empresas": lista[:2500]}
(out / "empresas.json").write_text(json.dumps(resumo, ensure_ascii=False, separators=(",", ":")))
register(f, "empresas", {"titulo": "Empresas ativas do entorno (CNPJ)", "dimensao": "economico", "n_feicoes": len(feats), "cobertura": "Brasil", "ano_referencia": 2026,
                         "fonte": "Receita Federal — Dados Abertos do CNPJ, referência outubro/2026", "url": "https://arquivos.receitafederal.gov.br",
                         "metodo": "Estabelecimentos com situação cadastral ativa nos municípios interceptados pelo raio de 50 km; classificação por seção da CNAE; lista nominal restrita a pessoas jurídicas em atividades das seções A (parte), B, C, D, E, transporte de carga e combustíveis.",
                         "limitacoes": "Endereço fiscal pode diferir do local da operação. Só estabelecimentos de médio e grande porte dos municípios até 10 km foram geocodificados, por endereço aproximado. Empresários individuais entram apenas nas contagens."})
print("lista nominal:", len(lista), "| no mapa:", len(feats)); print("por seção:", dict(cont_sec.most_common(8)))
print("top capital:", [(x["razao_social"][:30], x["municipio"], round(x["capital_social"] / 1e6)) for x in lista[:12]])
