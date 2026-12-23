"""Etapa 11 — fluxos intermunicipais de resíduos (origem → destino) para a vista analítica (deck.gl).

Quem envia para onde: CETESB, Inventário Estadual de Resíduos Sólidos Urbanos (ano mais recente no cadastro).
Quanto: SINISA 2023, soma das rotas de coleta declaradas pelo município. Quando o destino declarado no SINISA difere do
destino da CETESB, a tonelagem é a gerada em 2023 e a divergência fica escrita no registro — nada é corrigido em silêncio."""
import json
from common import *

f = facility(); out = out_dir(f)
cad = json.loads((out / "saneamento_cadastro.json").read_text())["municipios"]
muns = {m["codigo_ibge"]: m for m in json.loads((out / "municipios.json").read_text())}
por_nome = {m["nome"]: c for c, m in muns.items()}
aterros = [a for a in json.loads((out / "aterros_etes.geojson").read_text())["features"] if a["properties"]["tipo"] == "Aterro sanitário"]


def ponto_aterro(cod):
    """Aterro sanitário com maior recebimento no município de destino."""
    c = [a for a in aterros if a["properties"]["codigo_ibge"] == cod]
    return max(c, key=lambda a: a["properties"]["t_ano_recebida"] or 0) if c else None


fluxos, locais, sem_ponto = [], [], []
for cod, m in cad.items():
    hist = [x for x in (m.get("destino_residuos") or []) if x["ano"] >= 2024]
    if not hist:
        continue
    d = max(hist, key=lambda x: x["ano"])
    rotas = m.get("rotas_destino_sinisa_2023") or []
    fora = [r for r in rotas if r["envia_para_outro_municipio"] == "Sim" and "Aterro" in (r["tipo_unidade_destino"] or "")]
    destino = (d["dispoe_em"] or "").replace(" - A.P.", "").strip() or None
    cod_dest = por_nome.get(destino) if destino else None
    base = {"origem": m["nome"], "codigo_ibge": cod, "ano_destino": d["ano"], "iqr": d["iqr"], "enquadramento": d["enquadramento"]}
    if not destino or cod_dest == cod:
        t = sum(r["t_ano"] or 0 for r in rotas if r["envia_para_outro_municipio"] == "Não" and any(k in (r["tipo_unidade_destino"] or "") for k in ("Aterro sanitário", "Aterro controlado", "Lixão")))
        locais.append({**base, "t_ano": round(t, 1) or None, "tipo_unidade": next((r["tipo_unidade_destino"] for r in rotas if "indiferenciada" in r["tipo_coleta"]), None)})
        continue
    a = ponto_aterro(cod_dest) if cod_dest else None
    if not a:
        sem_ponto.append((m["nome"], destino)); continue
    mesmos = [r for r in fora if r["codigo_ibge_destino"] == cod_dest]
    if mesmos:
        t, nota = sum(r["t_ano"] or 0 for r in mesmos), None
    else:
        indif = [r for r in rotas if "indiferenciada" in r["tipo_coleta"]]
        t = sum(r["t_ano"] or 0 for r in indif)
        nota = f"Em 2023 o município declarou ao SINISA outro destino ({', '.join(sorted({r['municipio_destino'] for r in indif}))}); a tonelagem é a de 2023 e o destino, o da CETESB em {d['ano']}."
    o = muns[cod]; dx, dy = a["geometry"]["coordinates"]
    fluxos.append({**base, "destino": destino, "unidade_destino": a["properties"]["nome"].title(), "de": [o["lon_ref"], o["lat_ref"]], "para": [dx, dy],
                   "t_ano": round(t, 1), "ano_t": 2023, "km_reta": round(dist_km(o["lat_ref"], o["lon_ref"], dy, dx), 1), "nota": nota})
fluxos.sort(key=lambda x: -x["t_ano"])
(out / "fluxos_residuos.json").write_text(json.dumps({"gerado_em": HOJE, "fluxos": fluxos, "disposicao_local": locais}, ensure_ascii=False, indent=1))
register(f, "fluxos_residuos", {"titulo": "Fluxos intermunicipais de resíduos sólidos urbanos", "dimensao": "conformidade", "n_feicoes": len(fluxos), "ano_referencia": 2025,
    "fonte": "CETESB — Inventário Estadual de Resíduos Sólidos Urbanos (destino e IQR) e Ministério das Cidades — SINISA 2023 (toneladas e coordenada do aterro)",
    "metodo": "Origem no ponto de referência do município (IBGE), destino no aterro sanitário de maior recebimento do município indicado pela CETESB; toneladas = soma das rotas de coleta declaradas ao SINISA.",
    "limitacoes": "Dados declarados pelos municípios, sem auditoria. O arco liga origem e destino em linha reta e não representa a rota rodoviária. Destino (2025) e tonelagem (2023) são de anos diferentes.",
    "script": "pipeline/s11_fluxos.py"})
print(len(fluxos), "fluxos,", len(locais), "dispõem no próprio município; sem ponto:", sem_ponto)
for x in fluxos:
    print(f"  {x['origem']:24s} → {x['destino']:12s} {x['t_ano']:>10.1f} t/ano  {x['km_reta']:.0f} km  {'* ' + x['nota'] if x['nota'] else ''}")
