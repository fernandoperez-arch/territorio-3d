"""Etapa 14 — relevo sombreado e figuras 3D para a tese, com rayshader (R).

Uso: python3 pipeline/s14_relevo.py mapa    camada drapeada no globo (EPSG:3857, 50 km de raio)
     python3 pipeline/s14_relevo.py cena    figura 3D do entorno de 10 km, com rios, limites e sítio
Requer R com o pacote rayshader (biblioteca em ~/Library/R/territorio3d ou R_LIBS_USER)."""
import gzip, io, json, math, os, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import map_coordinates
passo = sys.argv.pop(1) if len(sys.argv) > 1 and sys.argv[1] in ("mapa", "cena") else "mapa"
from common import *

f = facility(); out = out_dir(f); K = 20037508.342789244
CFG = {"mapa": {"km": 50, "px": 2600, "z": 11, "exagero": 3.0, "paleta": "imhof4"}, "cena": {"km": 10, "px": 620, "z": 12, "exagero": 4.0, "paleta": "imhof1"}}[passo]
mx = lambda lon: lon / 180 * K
my = lambda lat: math.asinh(math.tan(math.radians(lat))) / math.pi * K
cx, cy = mx(f["lon"]), my(f["lat"]); fator = 1 / math.cos(math.radians(f["lat"])); R = CFG["km"] * 1000 * fator * 1.02    # metros Mercator
x0, x1, y0, y1 = cx - R, cx + R, cy - R, cy + R; n = CFG["px"]


def dem():
    z = CFG["z"]; W = 256 * 2 ** z; px = lambda x: (x + K) / (2 * K) * W; py = lambda y: (K - y) / (2 * K) * W
    tx0, tx1, ty0, ty1 = int(px(x0) // 256), int(px(x1) // 256), int(py(y1) // 256), int(py(y0) // 256)
    M = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256))
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            a = np.asarray(Image.open(io.BytesIO(fetch(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png"))).convert("RGB")).astype(float)
            M[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    c = (np.arange(n) + 0.5) / n; X, Y = np.meshgrid(px(x0 + c * (x1 - x0)) - tx0 * 256 - 0.5, py(y1 - c * (y1 - y0)) - ty0 * 256 - 0.5)
    return map_coordinates(M, [Y, X], order=1, mode="nearest")


def desenha(camadas, esc=4):
    im = Image.new("RGBA", (n * esc, n * esc), (0, 0, 0, 0)); d = ImageDraw.Draw(im); P = lambda c: ((mx(c[0]) - x0) / (x1 - x0) * n * esc, (y1 - my(c[1])) / (y1 - y0) * n * esc)
    for arq, cor, larg, preenche in camadas:
        for ft in json.loads((out / arq).read_text())["features"]:
            g = ft["geometry"]; t, C = g["type"], g["coordinates"]
            ls = {"LineString": [C], "MultiLineString": C, "Polygon": C, "MultiPolygon": [r for p in C for r in p]}.get(t, []) if t != "Polygon" else C
            for l in ls:
                pts = [P(c) for c in l]
                if len(pts) < 2: continue
                if preenche and len(pts) > 2: d.polygon(pts, fill=cor)
                else: d.line(pts, fill=cor, width=int(larg * esc), joint="curve")
    return im.resize((n, n), Image.LANCZOS)


rs = shutil.which("Rscript") or sys.exit("R não encontrado: instale com 'brew install r'")
env = {**os.environ, "RGL_USE_NULL": "TRUE", "R_LIBS_USER": os.environ.get("R_LIBS_USER", str(Path.home() / "Library/R/territorio3d"))}
with tempfile.TemporaryDirectory() as t:
    t = Path(t); H = dem()
    with gzip.open(t / f"dem_{passo}.csv.gz", "wt", compresslevel=1) as fh: np.savetxt(fh, H, fmt="%.1f", delimiter=",")
    (t / f"params_{passo}.csv").write_text(f"celula_m,exagero,sol_altura,sol_azimute,theta,paleta\n{(x1 - x0) / n / fator},{CFG['exagero']},38,45,-28,{CFG['paleta']}\n")   # sol a nordeste: iluminação possível a 22° S
    desenha([("hidrografia.geojson", (56, 130, 190, 255), 1.1, False), ("massas_dagua.geojson", (56, 130, 190, 255), 0, True)] if passo == "cena" else [("massas_dagua.geojson", (56, 130, 190, 255), 0, True)]).save(t / f"agua_{passo}.png")
    if passo == "cena": desenha([("municipios.geojson", (40, 40, 40, 255), 1.2, False), ("rodovias.geojson", (255, 255, 255, 255), 1.0, False), ("unidade.geojson", (225, 29, 72, 255), 0, True)]).save(t / "linhas_cena.png")
    r = subprocess.run([rs, "--vanilla", str(ROOT / "pipeline" / "s14_relevo.R"), str(t), passo, passo], env=env, capture_output=True, text=True); print(r.stdout[-400:])
    if r.returncode: sys.exit("rayshader falhou:\n" + r.stderr[-1500:])
    if passo == "mapa":
        Image.open(t / "mapa_mapa.png").convert("RGB").save(out / "relevo_rayshader.webp", quality=84, method=5)
        lon = lambda x: x / K * 180; lat = lambda y: math.degrees(math.atan(math.sinh(y / K * math.pi)))
        register(f, "relevo_rayshader", {"titulo": "Relevo sombreado (rayshader)", "arquivo": "relevo_rayshader.webp", "limites": [round(lon(x0), 6), round(lat(y0), 6), round(lon(x1), 6), round(lat(y1), 6)], "escala": f"{(x1 - x0) / n / fator:.0f} m por pixel",
            "fonte": "SRTM (NASA/USGS) via Terrain Tiles; sombreamento no R com rayshader", "url": "https://github.com/tylermorganwall/rayshader", "metodo": f"Sombreamento esférico (paleta {CFG['paleta']}), sombra projetada por traçado de raios e oclusão ambiente; corpos d'água sobrepostos; exagero vertical {CFG['exagero']:.0f}×; sol a nordeste, 38° de altura.",
            "limitacoes": "Cores e sombras são recurso de leitura do relevo: não representam altitude em classes, uso do solo nem insolação real.", "script": "pipeline/s14_relevo.py"})
        print("camada:", out / "relevo_rayshader.webp", round((out / "relevo_rayshader.webp").stat().st_size / 1e6, 1), "MB")
    else:
        fig = ROOT / "docs" / "capturas" / "20_relevo_rayshader_10km.png"; shutil.copy(t / "cena_cena.png", fig); print("figura:", fig)
