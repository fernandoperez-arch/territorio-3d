"""Etapa 6 — outras ações passadas, presentes e razoavelmente previsíveis (Sánchez, cap. 4, seção 4.3):
publica o registro de licenças, processos e projetos como camada e como tabela.
Registros sem coordenada exata são posicionados em espiral em torno da sede municipal e marcados como aproximados."""
import json, math, shutil
from common import *

f = facility(); out = out_dir(f)
src = ROOT / "data" / "licencas" / "empreendimentos.json"
regs = json.loads(src.read_text())
muns = {m["nome"]: m for m in json.loads((out / "municipios.json").read_text())}
cont = {}
feats = []
for r in regs:
    lat, lon, prec = r.get("lat"), r.get("lon"), r.get("coord_precisao")
    if r.get("associacao_ao_caso") == "direta" and prec != "exata" and "florest" not in (r.get("setor") or ""):
        lat, lon, prec = f["lat"], f["lon"], "sitio_da_unidade"
    if lat is None or lon is None:
        m = muns.get(r.get("municipio") or "")
        if not m:
            r["_sem_local"] = True
            continue
        lat, lon, prec = m["lat_ref"], m["lon_ref"], "aproximada_municipio"
    if prec != "exata":
        k = (round(lat, 3), round(lon, 3)); i = cont.get(k, 0); cont[k] = i + 1
        if i:  # espiral determinística para separar registros sobrepostos
            ang = i * 2.399963; raio = 0.004 * math.sqrt(i)
            lat += raio * math.cos(ang); lon += raio * math.sin(ang) / math.cos(math.radians(lat))
    r["lat_mapa"], r["lon_mapa"], r["precisao_mapa"] = round(lat, 5), round(lon, 5), prec
    r["dist_km"] = round(dist_km(f["lat"], f["lon"], lat, lon), 1)
    feats.append({"type": "Feature", "properties": {k: v for k, v in r.items() if k not in ("lat", "lon")}, "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]}})
(out / "previstos.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False, separators=(",", ":")))
(out / "empreendimentos.json").write_text(json.dumps(regs, ensure_ascii=False, separators=(",", ":")))
docs = ROOT / "docs"; docs.mkdir(exist_ok=True)
for n in ("marco_legal_prazos.md", "lacunas.md"):
    if (src.parent / n).exists():
        shutil.copy(src.parent / n, docs / f"licenciamento_{n}")
register(f, "previstos", {"titulo": "Licenças emitidas, processos em análise e projetos previstos", "dimensao": "cumulativo", "n_feicoes": len(feats),
                          "fonte": "CETESB (licenças e solicitações), CBH-TJ, ANEEL/EPE, ARTESP, RIMAs e imprensa — cada registro traz URL e nível de evidência",
                          "metodo": "Lista longa de outras ações, classificada pela escala de previsibilidade de World Bank (2012) citada por Sánchez (2023, Fig. 4.5).",
                          "limitacoes": "Licença futura não existe como registro: o horizonte de 20 anos combina validades e renovações de licenças vigentes, processos em análise, projetos anunciados e planos aprovados. Localização aproximada (sede municipal) quando a fonte não traz coordenada."})
print(len(feats), "no mapa de", len(regs))
