"""Etapa 20 — cadastro de empresas do entorno (Receita Federal, Dados Abertos do CNPJ).

Baixa os arquivos mensais em fluxo, filtra os estabelecimentos ATIVOS dos
municípios interceptados pelo maior raio e apaga cada .zip após o uso.
Não guarda telefone nem e-mail. Empresário individual (natureza 213-5, que
inclui os MEI) entra apenas nas contagens, nunca na lista nominal.
"""
import csv, io, json, re, subprocess, sys, unicodedata, zipfile
from pathlib import Path
from common import *

MES = "2026-10"
BASE = f"https://arquivos.receitafederal.gov.br/public.php/webdav/Dados/Cadastros/CNPJ/{MES}/"
TOKEN = "gn672Ad4CF8N6TK:"  # token público do compartilhamento da RFB (sem senha)
f = facility()
tmp = RAW / "rfb"; tmp.mkdir(parents=True, exist_ok=True)
proc = ROOT / "data" / "processed"; proc.mkdir(parents=True, exist_ok=True)
csv.field_size_limit(10**9)


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z ]", " ", s).strip()


def baixar(nome):
    p = tmp / nome
    for i in range(6):
        r = subprocess.run(["curl", "-sS", "-L", "--fail", "-C", "-", "-u", TOKEN, "-o", str(p), BASE + nome])
        if r.returncode == 0 and p.exists() and zipfile.is_zipfile(p):
            return p
        print(f"   nova tentativa {nome} ({i+1})", flush=True)
    raise SystemExit(f"falha ao baixar {nome}")


def linhas(zp):
    with zipfile.ZipFile(zp) as z:
        for n in z.namelist():
            with z.open(n) as fh:
                yield from csv.reader(io.TextIOWrapper(fh, encoding="latin-1", newline=""), delimiter=";", quotechar='"')


def tabela(nome):
    return {r[0]: r[1] for r in linhas(baixar(nome)) if len(r) >= 2}


muns = json.loads((out_dir(f) / "municipios.json").read_text())
tom = tabela("Municipios.zip")              # código RFB (TOM) -> nome
cnaes = tabela("Cnaes.zip")
naturezas = tabela("Naturezas.zip")
por_nome = {}
for cod, nome in tom.items():
    por_nome.setdefault(norm(nome), []).append(cod)
alvo = {}                                    # código TOM -> código IBGE
for m in muns:
    cands = por_nome.get(norm(m["nome"]), [])
    if not cands:
        print("  ! município sem código RFB:", m["nome"])
    for c in cands:
        alvo[c] = m["codigo_ibge"]
ufs = {m["uf"] for m in muns}
ibge_nome = {m["codigo_ibge"]: m["nome"] for m in muns}
print(f"{len(muns)} municípios -> {len(alvo)} códigos RFB candidatos", flush=True)

est_csv = proc / f"estabelecimentos_{f['id']}.csv"
cols = ["cnpj", "cnpj_basico", "matriz_filial", "nome_fantasia", "data_inicio", "cnae_principal", "cnae_secundarias",
        "logradouro", "numero", "complemento", "bairro", "cep", "uf", "codigo_ibge", "municipio"]
basicos = set()
with est_csv.open("w", newline="", encoding="utf-8") as fo:
    w = csv.writer(fo); w.writerow(cols)
    for i in range(10):
        zp = baixar(f"Estabelecimentos{i}.zip"); n = 0
        for r in linhas(zp):
            if len(r) < 21 or r[5] != "02" or r[19] not in ufs or r[20] not in alvo:
                continue
            ib = alvo[r[20]]
            w.writerow([r[0] + r[1] + r[2], r[0], "matriz" if r[3] == "1" else "filial", r[4], r[10], r[11], r[12],
                        (r[13] + " " + r[14]).strip(), r[15], r[16], r[17], r[18], r[19], ib, ibge_nome[ib]])
            basicos.add(r[0]); n += 1
        zp.unlink()
        print(f"Estabelecimentos{i}: {n} ativos no recorte", flush=True)

emp = {}
for i in range(10):
    zp = baixar(f"Empresas{i}.zip")
    for r in linhas(zp):
        if r and r[0] in basicos:
            emp[r[0]] = {"razao_social": r[1], "natureza": r[2], "capital_social": r[4], "porte": r[5]}
    zp.unlink()
    print(f"Empresas{i}: {len(emp)}/{len(basicos)} casadas", flush=True)

(proc / f"empresas_{f['id']}.json").write_text(json.dumps(emp, ensure_ascii=False))
(proc / "rfb_cnaes.json").write_text(json.dumps(cnaes, ensure_ascii=False))
(proc / "rfb_naturezas.json").write_text(json.dumps(naturezas, ensure_ascii=False))
print("CONCLUIDO", MES, flush=True)
