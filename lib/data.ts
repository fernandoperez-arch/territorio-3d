import { BASE } from "@/lib/base";
export type Catalogo = Record<string, { titulo?: string; fonte?: string; url?: string; data_acesso?: string; n_feicoes?: number; escala?: string; ano_referencia?: number;
  metodo?: string; limitacoes?: string; cobertura?: string; dimensao?: string; dist_min_km?: number; unidade?: string }>;
export type Municipio = { codigo_ibge: string; nome: string; uf: string; dist_km: number; menor_raio_km: number; area_km2: number; lat_ref: number; lon_ref: number; sede_do_caso: boolean };
export type FC<P = Record<string, unknown>> = { type: "FeatureCollection"; features: { type: "Feature"; properties: P; geometry: { type: string; coordinates: never } }[] };
export type AguaResumo = {
  n_interferencias: number; n_captacoes_vigentes_com_volume: number;
  por_finalidade: { finalidade: string; fonte: string; n: number; vazao_m3h: number; volume_anual_m3: number }[];
  por_municipio: { municipio: string; fonte: string; n: number; volume_anual_m3: number }[];
  por_sub_ugrhi: { sub_ugrhi: string; fonte: string; n: number; vazao_m3h: number; volume_anual_m3: number }[];
  por_ano_validade: { ano_validade: string; fonte: string; n: number; vazao_m3h: number; volume_anual_m3: number }[];
  maiores_usuarios_pj: { usuario: string; cnpj: string; n: number; vazao_m3h: number; volume_anual_m3: number; dist_km: number }[];
  por_raio: { raio_km: number; n: number; vazao_m3h: number; volume_anual_m3: number }[];
};

const cache = new Map<string, Promise<unknown>>();
export function getJson<T>(url: string): Promise<T | null> {
  if (!cache.has(url)) cache.set(url, fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null));
  return cache.get(url) as Promise<T | null>;
}
export const dataUrl = (fid: string, file: string) => `${BASE}/data/${fid}/${file}`;

const nf0 = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 });
export const fmt = (v: number, d = 0) => (Number.isFinite(v) ? (d === 0 ? nf0 : d === 1 ? nf1 : nf2).format(v) : "—");
export const fmtVol = (m3: number) => (m3 >= 1e6 ? `${fmt(m3 / 1e6, 1)} milhões m³` : `${fmt(m3 / 1e3, 0)} mil m³`);
