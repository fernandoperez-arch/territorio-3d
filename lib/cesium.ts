import { BASE } from "@/lib/base";
/* Carrega o CesiumJS pré-compilado de /public/cesium (cópia de node_modules/cesium/Build/Cesium).
   Evita empacotar o motor 3D no bundle e funciona em exportação estática. */
export type CesiumNS = typeof import("cesium");

declare global {
  interface Window {
    Cesium?: CesiumNS;
    CESIUM_BASE_URL?: string;
  }
}

let pending: Promise<CesiumNS> | null = null;

export function loadCesium(): Promise<CesiumNS> {
  if (typeof window === "undefined") return Promise.reject(new Error("somente no navegador"));
  if (window.Cesium) return Promise.resolve(window.Cesium);
  if (pending) return pending;
  pending = new Promise((resolve, reject) => {
    window.CESIUM_BASE_URL = `${BASE}/cesium/`;
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = `${BASE}/cesium/Widgets/widgets.css`;
    document.head.appendChild(css);
    const s = document.createElement("script");
    s.src = `${BASE}/cesium/Cesium.js`;
    s.async = true;
    s.onload = () => (window.Cesium ? resolve(window.Cesium) : reject(new Error("Cesium não inicializou")));
    s.onerror = () => reject(new Error("falha ao carregar /cesium/Cesium.js"));
    document.head.appendChild(s);
  });
  return pending;
}

/* Relevo sem chave de API: Terrain Tiles (Mapzen/AWS Open Data, formato Terrarium).
   No Brasil a origem é o SRTM (NASA/USGS, ~30 m). altura = R*256 + G + B/256 − 32768. */
const TERRARIUM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium";
const MAX_Z = 12;
const N = 65;

type Tile = { data: Uint8ClampedArray; size: number };
const cache = new Map<string, Promise<Tile | null>>();

function loadTile(z: number, x: number, y: number): Promise<Tile | null> {
  const key = `${z}/${x}/${y}`;
  let p = cache.get(key);
  if (!p) {
    p = fetch(`${TERRARIUM}/${key}.png`)
      .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then((b) => createImageBitmap(b))
      .then((bmp) => {
        const c = document.createElement("canvas");
        c.width = bmp.width;
        c.height = bmp.height;
        const ctx = c.getContext("2d", { willReadFrequently: true })!;
        ctx.drawImage(bmp, 0, 0);
        return { data: ctx.getImageData(0, 0, bmp.width, bmp.height).data, size: bmp.width };
      })
      .catch(() => null);
    cache.set(key, p);
    if (cache.size > 400) cache.delete(cache.keys().next().value as string);
  }
  return p;
}

function h(t: Tile, px: number, py: number): number {
  const s = t.size - 1;
  const x0 = Math.min(s, Math.max(0, Math.floor(px)));
  const y0 = Math.min(s, Math.max(0, Math.floor(py)));
  const x1 = Math.min(s, x0 + 1);
  const y1 = Math.min(s, y0 + 1);
  const fx = Math.min(1, Math.max(0, px - x0));
  const fy = Math.min(1, Math.max(0, py - y0));
  const v = (x: number, y: number) => {
    const i = (y * t.size + x) * 4;
    return t.data[i] * 256 + t.data[i + 1] + t.data[i + 2] / 256 - 32768;
  };
  return (v(x0, y0) * (1 - fx) + v(x1, y0) * fx) * (1 - fy) + (v(x0, y1) * (1 - fx) + v(x1, y1) * fx) * fy;
}

export function createTerrain(Cesium: CesiumNS) {
  return new Cesium.CustomHeightmapTerrainProvider({
    width: N,
    height: N,
    tilingScheme: new Cesium.WebMercatorTilingScheme(),
    credit: "Relevo: Terrain Tiles (Mapzen/AWS Open Data) — SRTM, NASA/USGS",
    callback: async (x: number, y: number, level: number) => {
      // acima do zoom máximo, reamostra o azulejo ancestral
      const dz = Math.max(0, level - MAX_Z);
      const z = level - dz;
      const scale = 1 << dz;
      const t = await loadTile(z, x >> dz, y >> dz);
      const out = new Float32Array(N * N);
      if (!t) return out;
      const ox = (x - ((x >> dz) << dz)) / scale;
      const oy = (y - ((y >> dz) << dz)) / scale;
      const span = (t.size - 1) / scale;
      for (let j = 0; j < N; j++) {
        for (let i = 0; i < N; i++) {
          const v = h(t, ox * (t.size - 1) + (i / (N - 1)) * span, oy * (t.size - 1) + (j / (N - 1)) * span);
          out[j * N + i] = v < -500 ? 0 : v;
        }
      }
      return out;
    },
  });
}
