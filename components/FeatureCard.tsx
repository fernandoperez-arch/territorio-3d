"use client";
import { LAYERS, ROTULOS } from "@/lib/layers";
import type { Picked } from "@/lib/globe";
import type { AppState } from "./Platform";
import { fmt } from "@/lib/data";

const vazio = (v: unknown) => v === null || v === undefined || v === "" || v === "None" || (typeof v === "number" && Number.isNaN(v));
const mostra = (v: unknown) => (typeof v === "number" ? fmt(v, Math.abs(v) < 100 && !Number.isInteger(v) ? 2 : 0) : typeof v === "boolean" ? (v ? "sim" : "não") : String(v).trim());

export default function FeatureCard({ picked, app, onClose, esq }: { picked: Picked; app: AppState; onClose: () => void; esq: boolean }) {
  const def = LAYERS.find((l) => l.id === picked.layerId);
  const meta = app.cat[picked.layerId];
  const p = picked.props;
  const linhas: [string, unknown][] = def?.campos
    ? def.campos.map(([r, k]) => [r, p[k]] as [string, unknown])
    : Object.entries(p).filter(([k]) => !/^(objectid|id|fid|gid|geometry)$/i.test(k)).map(([k, v]) => [ROTULOS[k] ?? k.replace(/_/g, " "), v] as [string, unknown]);
  if (typeof p.dist_km === "number" && !linhas.some(([r]) => /Distância/.test(r))) linhas.push(["Distância à unidade (km)", p.dist_km]);
  return (
    <div className={`glass rise absolute top-[76px] z-40 w-[340px] overflow-hidden rounded-2xl ${esq ? "left-[354px]" : "left-3"}`}>
      <div className="flex items-start gap-2 border-b border-white/[0.07] p-3.5">
        <div className="min-w-0 flex-1">
          <div className="text-[10.5px] font-semibold uppercase tracking-wider text-emerald-300">{picked.titulo}</div>
          <div className="text-[14px] font-bold leading-snug text-white">{picked.nome}</div>
        </div>
        <button type="button" onClick={onClose} aria-label="Fechar" className="grid h-7 w-7 shrink-0 place-items-center rounded-lg text-slate-400 hover:bg-white/10 hover:text-white">✕</button>
      </div>
      <dl className="scroll max-h-[46vh] overflow-y-auto px-3.5 py-2">
        {linhas.filter(([, v]) => !vazio(v)).map(([r, v]) => (
          <div key={r} className="flex gap-3 border-b border-white/[0.05] py-1.5 text-[12px] last:border-0">
            <dt className="w-[42%] shrink-0 text-slate-400">{r}</dt>
            <dd className="min-w-0 flex-1 break-words font-medium text-slate-100">{mostra(v)}</dd>
          </div>
        ))}
      </dl>
      <div className="border-t border-white/[0.07] p-3 text-[10.5px] leading-snug text-slate-400">
        {meta?.fonte && <div><b className="text-slate-300">Fonte:</b> {meta.fonte}{meta.data_acesso && ` · acesso em ${meta.data_acesso}`}</div>}
        {meta?.limitacoes && <div className="mt-0.5"><b className="text-slate-300">Limitação:</b> {meta.limitacoes}</div>}
        {picked.lat !== undefined && picked.lon !== undefined && (
          <button type="button" onClick={() => app.globe.flyTo(picked.lat!, picked.lon!)} className="mt-2 rounded-lg bg-emerald-400 px-2.5 py-1 text-[11.5px] font-bold text-emerald-950">Aproximar na cena 3D</button>
        )}
      </div>
    </div>
  );
}
