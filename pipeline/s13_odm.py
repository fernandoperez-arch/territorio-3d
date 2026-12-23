"""Etapa 13 — levantamento por drone com OpenDroneMap (ODM, AGPL-3.0).

Uso (a partir da raiz do projeto):
  python3 pipeline/s13_odm.py plano     --projeto voo1 [--gsd 3] [--frente 80] [--lado 70]   planeja o voo sobre o sítio
  python3 pipeline/s13_odm.py processar --projeto voo1                                        roda o ODM em Docker
  python3 pipeline/s13_odm.py importar  --projeto voo1 --data-voo 2027-03-10 [--desloc 0] [--aplicar-alturas]

As fotos ficam em data/odm/<projeto>/images. O que entra na plataforma:
  3d_tiles/model             → modelo na vista "Sítio 3D"
  odm_dem/dsm.tif e dtm.tif  → altura MEDIDA das edificações (DSM − DTM), no lugar da estimada
Nada é importado sem data de voo. A altura estimada nunca é apagada: passa para altura_estimada_m."""
import argparse, datetime as dt, json, math, shutil, subprocess, sys
from pathlib import Path
import numpy as np
from common import *

IMAGEM = "opendronemap/odm"
RAM = [(40, 4), (250, 16), (500, 32), (1500, 64), (2500, 128), (3500, 192), (5000, 256)]   # docs.opendronemap.org/installation


def pasta(a):
    return ROOT / "data" / "odm" / a.projeto


def plano(f, out, a):
    import shapely
    from shapely.geometry import shape, mapping
    from shapely.ops import transform
    from pyproj import Transformer
    aeq = f"+proj=aeqd +lat_0={f['lat']} +lon_0={f['lon']} +datum=WGS84"
    ida, volta = Transformer.from_crs(4326, aeq, always_xy=True).transform, Transformer.from_crs(aeq, 4326, always_xy=True).transform
    area = transform(ida, shape(json.loads((out / "unidade.geojson").read_text())["features"][0]["geometry"])).buffer(a.margem)
    alt = a.gsd / 100 * a.focal / a.sensor_l * a.px_l                    # GSD = altura × largura do sensor ÷ (focal × pixels)
    larg, compr = a.gsd / 100 * a.px_l, a.gsd / 100 * a.px_a
    passo_l, passo_f = larg * (1 - a.lado / 100), compr * (1 - a.frente / 100)
    ret = np.array(area.minimum_rotated_rectangle.exterior.coords); e1, e2 = ret[1] - ret[0], ret[2] - ret[1]
    ang = math.degrees(math.atan2(*(e1 if np.hypot(*e1) >= np.hypot(*e2) else e2)[::-1]))   # linhas ao longo do lado maior
    g = shapely.affinity.rotate(area, -ang, origin=(0, 0)); x0, y0, x1, y1 = g.bounds; linhas, fotos = [], 0
    for y in np.arange(y0 + passo_l / 2, y1 + passo_l / 2, passo_l):
        for s in shapely.get_parts(g.intersection(shapely.LineString([(x0 - 1, y), (x1 + 1, y)]))):
            if s.length > 1:
                fotos += math.ceil(s.length / passo_f) + 1; linhas.append(shapely.affinity.rotate(s, ang, origin=(0, 0)))
    km = sum(s.length for s in linhas) / 1000 + max(0, len(linhas) - 1) * passo_l / 1000
    ram = next((r for n, r in RAM if fotos <= n), None)
    p = {"gerado_em": HOJE, "projeto": a.projeto, "area_ha": round(area.area / 1e4, 1), "gsd_cm": a.gsd, "altura_voo_m": round(alt, 1), "sobreposicao_frontal_pct": a.frente, "sobreposicao_lateral_pct": a.lado,
         "linhas": len(linhas), "fotos_estimadas": fotos, "percurso_km": round(km, 1), "ram_minima_odm_gb": ram, "camera": {"focal_mm": a.focal, "sensor_mm": a.sensor_l, "pixels": [a.px_l, a.px_a]},
         "avisos": ["Estimativa geométrica sobre terreno plano; o aplicativo de voo deve recalcular com a câmera e o relevo reais.",
                    "Voo sobre instalação industrial de terceiro: exige autorização da empresa, cadastro na ANAC e autorização de espaço aéreo no DECEA (SARPAS). Conferir as regras vigentes antes do voo.",
                    "Fotos podem registrar pessoas e veículos: definir base legal, finalidade e descarte (LGPD)."]}
    if alt > 120: p["avisos"].insert(0, f"Altura de voo de {alt:.0f} m, acima de 120 m: reduza o GSD ou confirme a autorização específica.")
    d = pasta(a); (d / "images").mkdir(parents=True, exist_ok=True)
    (d / "plano.json").write_text(json.dumps(p, ensure_ascii=False, indent=1))
    (d / "linhas_de_voo.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"linha": i + 1, "altura_m": round(alt, 1)}, "geometry": mapping(transform(volta, s))} for i, s in enumerate(linhas)]}))
    print(json.dumps(p, ensure_ascii=False, indent=1)); print("gravado em", d)


def comando(d):
    return ["docker", "run", "--rm", "-v", f"{d.parent}:/datasets", IMAGEM, "--project-path", "/datasets", d.name, "--3d-tiles", "--dsm", "--dtm", "--cog", "--dem-resolution", "5", "--orthophoto-resolution", "3"]


def processar(f, out, a):
    d = pasta(a); n = len([p for p in (d / "images").glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".tif", ".tiff", ".dng", ".png")]) if (d / "images").exists() else 0
    if n < 5: raise SystemExit(f"{n} fotos em {d / 'images'}: o ODM precisa de fotos com sobreposição (dezenas, no mínimo).")
    ram = next((r for m, r in RAM if n <= m), 256); tem = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout or 0) / 2 ** 30
    print(f"{n} fotos: o ODM recomenda {ram} GB de memória; este computador tem {tem:.0f} GB.")
    cmd = comando(d); print(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    if not shutil.which("docker"): raise SystemExit("Docker não está instalado. Instale-o, ou rode o comando acima em outra máquina e copie a pasta do projeto de volta.")
    if ram > tem and not a.forcar: raise SystemExit("Memória abaixo do recomendado. Use outra máquina, menos fotos, ou --forcar.")
    subprocess.run(cmd, check=True)


def alturas(eds, dsm, dtm):
    """Altura por pegada: percentil 90 de DSM − DTM dentro do polígono encolhido em 1 m (evita bordas e árvores vizinhas)."""
    import rasterio
    from rasterio.mask import mask
    from rasterio.vrt import WarpedVRT
    from rasterio.warp import transform_geom
    from shapely.geometry import shape, mapping
    n = 0
    with rasterio.open(dsm) as S, rasterio.open(dtm) as T0, WarpedVRT(T0, crs=S.crs, transform=S.transform, width=S.width, height=S.height, resampling=rasterio.enums.Resampling.bilinear) as T:
        if not S.crs or not S.crs.is_projected: raise SystemExit("O DSM precisa estar em sistema projetado (metros).")
        for e in eds:
            g = shape(transform_geom("EPSG:4326", S.crs, e["geometry"])); g = g.buffer(-1) if not g.buffer(-1).is_empty else g
            try: a, _ = mask(S, [mapping(g)], crop=True, filled=False); b, _ = mask(T, [mapping(g)], crop=True, filled=False)
            except ValueError: continue                       # pegada fora da área voada
            h = np.ma.masked_invalid(a[0].astype(float) - b[0].astype(float)).compressed()
            if len(h) * abs(S.transform.a * S.transform.e) < 0.6 * g.area or len(h) < 9: continue   # cobertura insuficiente
            v = float(np.percentile(h, 90))
            if 1.5 <= v <= 200: e["_h"] = round(v, 1); n += 1
    return n


def importar(f, out, a):
    d = pasta(a)
    try: dt.date.fromisoformat(a.data_voo or "")
    except ValueError: raise SystemExit("Informe --data-voo AAAA-MM-DD: sem data, o levantamento não tem proveniência.")
    mp = out / "tiles3d" / "manifesto.json"; man = json.loads(mp.read_text())
    src = d / "3d_tiles" / "model"
    if (src / "tileset.json").exists():
        pid = f"odm-{a.projeto}"; dst = out / "tiles3d" / pid; shutil.rmtree(dst, ignore_errors=True); shutil.copytree(src, dst)
        man["modelos"] = [m for m in man["modelos"] if m["id"] != pid] + [{"id": pid, "titulo": f"Levantamento por drone — {a.projeto}", "tipo": "drone", "url": f"{pid}/tileset.json", "fonte": "Fotos de drone processadas no OpenDroneMap", "gerado_em": HOJE, "data_voo": a.data_voo,
            "desloc_vertical_m": a.desloc, "limitacoes": "Altitude do GPS do drone pode diferir da do relevo SRTM; ajuste com --desloc."}]
        mp.write_text(json.dumps(man, ensure_ascii=False, indent=1)); print("modelo 3D importado:", dst)
        register(f, f"odm_{a.projeto}", {"titulo": f"Levantamento por drone — {a.projeto}", "dimensao": "economico", "fonte": "Levantamento próprio, OpenDroneMap", "ano_referencia": int(a.data_voo[:4]), "metodo": "Fotogrametria (SfM/MVS) no ODM, saída OGC 3D Tiles.", "limitacoes": "Precisão absoluta depende de pontos de controle em campo.", "script": "pipeline/s13_odm.py"})
    else: print("sem 3d_tiles/model/tileset.json: rode o ODM com --3d-tiles")
    dsm, dtm = d / "odm_dem" / "dsm.tif", d / "odm_dem" / "dtm.tif"
    if dsm.exists() and dtm.exists():
        pe = out / "edificios.geojson"; fc = json.loads(pe.read_text()); n = alturas(fc["features"], dsm, dtm); med = [e for e in fc["features"] if "_h" in e]
        dif = [e["_h"] - e["properties"].get("altura_estimada_m", e["properties"]["altura_m"]) for e in med]
        print(f"{n} de {len(fc['features'])} edificações com altura medida" + (f" | diferença mediana para a estimativa: {np.median(dif):+.1f} m, maior: {max(dif, key=abs):+.1f} m" if dif else ""))
        if a.aplicar_alturas and n:
            shutil.copy(pe, d / f"edificios_antes_{HOJE}.geojson")
            for e in med:
                p = e["properties"]; p.setdefault("altura_estimada_m", p["altura_m"]); p["altura_m"] = e.pop("_h"); p["altura_origem"] = f"medida por drone em {a.data_voo} (ODM, DSM − DTM)"
            pe.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":"))); print("alturas aplicadas; agora rode: python3 pipeline/s12_tiles3d.py")
        elif n: print("para gravar as alturas na plataforma, repita com --aplicar-alturas")
    else: print("sem odm_dem/dsm.tif e dtm.tif: alturas continuam estimadas")


if __name__ == "__main__":
    P = argparse.ArgumentParser(description="Levantamento por drone com OpenDroneMap"); P.add_argument("acao", choices=["plano", "processar", "importar"]); P.add_argument("--unidade"); P.add_argument("--projeto", required=True)
    P.add_argument("--gsd", type=float, default=3.0, help="cm por pixel"); P.add_argument("--frente", type=float, default=80); P.add_argument("--lado", type=float, default=70); P.add_argument("--margem", type=float, default=30, help="metros além do limite do sítio")
    P.add_argument("--focal", type=float, default=8.8); P.add_argument("--sensor-l", type=float, default=13.2); P.add_argument("--px-l", type=int, default=5472); P.add_argument("--px-a", type=int, default=3648)
    P.add_argument("--data-voo"); P.add_argument("--desloc", type=float, default=0.0, help="metros somados à altura do modelo"); P.add_argument("--aplicar-alturas", action="store_true"); P.add_argument("--forcar", action="store_true")
    A = P.parse_args()
    if not A.projeto.replace("-", "").replace("_", "").isalnum(): raise SystemExit("--projeto aceita só letras, números, hífen e sublinhado")
    F = facility(A.unidade or json.loads((ROOT / "pipeline" / "facilities.json").read_text())[0]["id"]); {"plano": plano, "processar": processar, "importar": importar}[A.acao](F, out_dir(F), A)
