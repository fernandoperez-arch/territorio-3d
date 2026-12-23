"""Utilidades compartilhadas do pipeline territorial.

Todas as etapas são parametrizadas por unidade (facility): qualquer ponto do
Brasil pode ser processado acrescentando um registro em facilities.json.
"""
from __future__ import annotations
import json, os, sys, time, hashlib, datetime as dt
from pathlib import Path
import urllib.request, urllib.parse

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CACHE = ROOT / "data" / "cache"
PUBLIC = ROOT / "public" / "data"
_loc = ROOT / "pipeline" / "caminhos_locais.json"          # fora do Git: onde ficam os acervos neste computador
EXT = Path(os.environ.get("TESG_DADOS_EXT") or (json.loads(_loc.read_text())["acervo"] if _loc.exists() else ROOT / "data" / "acervo"))
UA = "territorial-esg-research/0.1 (pesquisa academica)"
HOJE = dt.date.today().isoformat()


def facility(fid: str | None = None) -> dict:
    fs = json.loads((ROOT / "pipeline" / "facilities.json").read_text())
    if fid is None:
        fid = sys.argv[1] if len(sys.argv) > 1 else fs[0]["id"]
    for f in fs:
        if f["id"] == fid:
            return f
    raise SystemExit(f"unidade não encontrada: {fid}")


def out_dir(f: dict) -> Path:
    d = PUBLIC / f["id"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def fetch(url: str, *, data: bytes | None = None, headers: dict | None = None,
          timeout: int = 120, cache: bool = True, tries: int = 3) -> bytes:
    """GET/POST com cache em disco (chave = hash da URL + corpo)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1((url + (data or b"").decode("utf-8", "ignore")).encode()).hexdigest()
    p = CACHE / key
    if cache and p.exists() and p.stat().st_size > 0:
        return p.read_bytes()
    import subprocess, tempfile
    last = None
    for i in range(tries):
        # curl usa o repositório de certificados do sistema (o Python local não o tem configurado)
        cmd = ["curl", "-sS", "-L", "--fail", "-m", str(timeout), "-A", UA]
        for k, v in (headers or {}).items():
            cmd += ["-H", f"{k}: {v}"]
        if data is not None:
            cmd += ["--data-binary", "@-"]
        cmd.append(url)
        r = subprocess.run(cmd, input=data, capture_output=True)
        if r.returncode == 0 and r.stdout:
            if cache:
                p.write_bytes(r.stdout)
            return r.stdout
        last = r.stderr.decode("utf-8", "ignore").strip()[:200]
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"falha ao obter {url[:120]}: {last}")


def fetch_json(url: str, **kw):
    return json.loads(fetch(url, **kw))


def bbox_of(f: dict, km: float | None = None) -> tuple[float, float, float, float]:
    """bbox (minx, miny, maxx, maxy) em graus que contém o maior raio."""
    import math
    km = km or max(f["raios_km"])
    dlat = km / 110.574
    dlon = km / (111.320 * math.cos(math.radians(f["lat"])))
    return (f["lon"] - dlon, f["lat"] - dlat, f["lon"] + dlon, f["lat"] + dlat)


def geodesic_buffer(lat: float, lon: float, km: float, n: int = 180):
    """Círculo geodésico (WGS84) como polígono shapely."""
    from pyproj import Geod
    from shapely.geometry import Polygon
    g = Geod(ellps="WGS84")
    az = [i * 360 / n for i in range(n)]
    lons, lats, _ = g.fwd([lon] * n, [lat] * n, az, [km * 1000] * n)
    return Polygon(zip(lons, lats))


def dist_km(lat1, lon1, lat2, lon2) -> float:
    from pyproj import Geod
    return Geod(ellps="WGS84").inv(lon1, lat1, lon2, lat2)[2] / 1000


def write_geojson(path: Path, gdf_or_fc, *, precision: int = 5) -> int:
    """Grava GeoJSON compacto (EPSG:4326), com coordenadas arredondadas."""
    import geopandas as gpd
    from shapely import set_precision
    if isinstance(gdf_or_fc, gpd.GeoDataFrame):
        g = gdf_or_fc.copy()
        if g.crs is not None and g.crs.to_epsg() != 4326:
            g = g.to_crs(4326)
        g["geometry"] = set_precision(g.geometry.values, 10 ** -precision)
        g = g[~g.geometry.is_empty & g.geometry.notna()]
        fc = json.loads(g.to_json(drop_id=True))
    else:
        fc = gdf_or_fc
    path.write_text(json.dumps(fc, ensure_ascii=False, separators=(",", ":")))
    return len(fc["features"])


def register(f: dict, layer_id: str, meta: dict) -> None:
    """Registra metadados de proveniência da camada no catálogo da unidade."""
    p = out_dir(f) / "catalogo.json"
    cat = json.loads(p.read_text()) if p.exists() else {}
    meta = {"data_acesso": HOJE, **meta}
    cat[layer_id] = meta
    p.write_text(json.dumps(cat, ensure_ascii=False, indent=1))
    print(f"  [{layer_id}] {meta.get('n_feicoes', '')} feições — {meta.get('fonte', '')}")
