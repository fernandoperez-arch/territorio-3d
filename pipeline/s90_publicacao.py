"""Etapa 90 — saneamento e verificação antes de publicar na internet. Rodar depois de qualquer etapa que gere dados.

  python3 pipeline/s90_publicacao.py            corrige public/data e verifica
  python3 pipeline/s90_publicacao.py verificar  só verifica (é o que o GitHub executa; falha se achar dado pessoal)

Omite nomes de pessoas físicas e textos livres com contatos, e troca caminhos do computador por referências relativas."""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PUB = ROOT / "public" / "data"
PJ = re.compile(r"\bLTDA\b|\bS\.? ?/?A\b\.?|\bEIRELI\b|\bCIA\b|COMPANHIA|MINERA[CÇ]|MINERADORA|CER[AÂ]MICA|EXTRA[CÇ][AÃ]O|EXTRATORA|PREFEITURA|MUNIC[IÍ]PIO|DEPARTAMENTO|SERVI[CÇ]O AUT|CONSTRUTORA|ENGENHARIA|COM[EÉ]RCIO|IND[UÚ]STRIA|AGROPECU|AGR[IÍ]COLA|TRANSPORTES|TERRAPLEN|PEDREIRA|ASSOCIA[CÇ]|COOPERATIVA|FUNDA[CÇ]|SINDICATO|CONS[OÓ]RCIO|CONDOM[IÍ]NIO|EMPRE(SA|END)|PARTICIPA|HOLDING|USINA|ENERG|SOLAR|AUTO POSTO|\bPOSTO\b|SUPERMERCADO|INSTITUTO|UNIVERSIDADE|HOSPITAL|DADO N[AÃ]O|N[AÃ]O INFORMADO|BRACELL|SECRETARIA|FAZENDA P[UÚ]BLICA|\bSPE\b", re.I)
OMITIDO = "Pessoa física (nome omitido)"
NOMES = {"mineracao_anm.geojson": ["NOME"], "areas_contaminadas.geojson": ["Razao_Social"], "usinas_aneel.geojson": ["PROPRIETAR"]}
REMOVE = {"emergencias_quimicas.geojson": ["Descricao"]}                # relato livre do plantão: traz nomes e telefones
NOTAS = {"emergencias_quimicas": "O relato livre de cada ocorrência foi omitido porque traz nomes e telefones; consultar o SIEQ/CETESB pelo código.",
         "mineracao_anm": "Titulares pessoas físicas tiveram o nome omitido; o número do processo permite a consulta na ANM.",
         "areas_contaminadas": "Responsáveis pessoas físicas tiveram o nome omitido."}
PROIBIDO = {"CPF": r"(?<![\d.])\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)", "nome seguido de CPF": r"[A-Z]{3,} \d{11}(?!\d)", "telefone": r"\(\d{2}\) ?9?\d{4}-\d{4}", "e-mail": r"[\w.+-]+@[\w-]+\.[a-z]{2,}",
            "caminho do computador": r"/(?:Users|Volumes)/[^\"\s]+", "chave de acesso": r"sk-[A-Za-z0-9]{20,}|AIza[\w-]{30,}|gh[pousr]_\w{20,}"}
ISENTO = {("telefone", "leis_"), ("e-mail", "leis_"), ("e-mail", "relato_empresa")}   # texto oficial de lei e canal institucional publicado pela empresa


def sanear():
    for d in (x for x in PUB.iterdir() if x.is_dir()):
        for arq, campos in {**NOMES, **REMOVE}.items():
            p = d / arq
            if not p.exists(): continue
            fc = json.loads(p.read_text()); n = 0
            for f in fc["features"]:
                for c in campos:
                    v = f["properties"].get(c)
                    if arq in REMOVE: n += f["properties"].pop(c, None) is not None
                    elif v and v != OMITIDO and not PJ.search(str(v)): f["properties"][c] = OMITIDO; n += 1
            if n: p.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")))
            print(f"{d.name}/{arq}: {n} campos omitidos")
        cat = d / "catalogo.json"; c = json.loads(cat.read_text()); antes = json.dumps(c)
        for k, nota in NOTAS.items():
            if k in c and nota not in (c[k].get("limitacoes") or ""): c[k]["limitacoes"] = f"{c[k].get('limitacoes') or ''} {nota}".strip()
        if json.dumps(c) != antes: cat.write_text(json.dumps(c, ensure_ascii=False, indent=1))
        for p in d.rglob("*.json"):
            t = p.read_text(); u = re.sub(r"/(?:Users|Volumes)/[^\"]*?/(?=(?:data/(?:raw|processed|cache|modelos|licencas)|Dados Secundários|ISH_ANA|dados_coletados)/)", "", t)
            u = re.sub(r"/(?:Users|Volumes)/[^/\"]+/", "", u)
            if u != t: p.write_text(u); print(f"{d.name}/{p.name}: caminhos locais trocados por relativos")


def verificar():
    achados = []; alvos = [p for r in ("public/data", "app", "components", "lib", "pipeline", "scripts", "docs", ".github") for p in (ROOT / r).rglob("*") if p.is_file() and p.suffix in (".json", ".geojson", ".csv", ".ts", ".tsx", ".py", ".R", ".md", ".mjs", ".yml", ".txt")] + [ROOT / "README.md"]
    for p in alvos:
        if p.name in ("caminhos_locais.json", Path(__file__).name) or "__pycache__" in p.parts: continue
        t = p.read_text(errors="ignore")
        for nome, x in PROIBIDO.items():
            if any(nome == k and p.name.startswith(pre) for k, pre in ISENTO): continue
            n = len(re.findall(x, t))
            if n: achados.append(f"{nome}: {n} em {p.relative_to(ROOT)}")
        if p.name in NOMES:
            n = sum(1 for f in json.loads(t)["features"] for c in NOMES[p.name] if (v := f["properties"].get(c)) and v != OMITIDO and not PJ.search(str(v)))
            if n: achados.append(f"nome de pessoa física: {n} em {p.relative_to(ROOT)}")
        if p.name in REMOVE and any(c in f["properties"] for f in json.loads(t)["features"] for c in REMOVE[p.name]): achados.append(f"relato com contatos em {p.relative_to(ROOT)}")
    print(f"{len(alvos)} arquivos verificados")
    if achados: raise SystemExit("NÃO PUBLICAR:\n  " + "\n  ".join(achados))
    print("ok: nenhum dado pessoal, caminho local ou chave encontrado")


if __name__ == "__main__":
    if "verificar" not in sys.argv: sanear()
    verificar()
