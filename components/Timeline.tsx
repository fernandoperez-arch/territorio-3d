"use client";
import { useEffect, useState } from "react";

export default function Timeline({ ano, anos, onChange, base, anoS2, esq, dir }: { ano: number; anos: number[]; onChange: (y: number) => void; base: string; anoS2: number | null; esq: boolean; dir: boolean }) {
  const [play, setPlay] = useState(false);
  useEffect(() => {
    if (!play) return;
    const t = setInterval(() => onChange(ano >= anos[anos.length - 1] ? anos[0] : ano + 1), 1800);
    return () => clearInterval(t);
  }, [play, ano, anos, onChange]);
  return (
    <div className={`glass absolute bottom-3 z-20 rounded-2xl px-4 py-2.5 transition-all ${esq ? "left-[354px]" : "left-3"} ${dir ? "right-[432px]" : "right-3"}`}>
      <div className="flex items-center gap-3">
        <button type="button" onClick={() => setPlay(!play)} aria-label={play ? "Pausar" : "Reproduzir a linha do tempo"} className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-emerald-400 text-emerald-950">
          {play ? <svg width="12" height="12" viewBox="0 0 12 12"><rect x="1.5" y="1" width="3" height="10" fill="currentColor" /><rect x="7.5" y="1" width="3" height="10" fill="currentColor" /></svg>
                : <svg width="12" height="12" viewBox="0 0 12 12"><path d="M2.5 1l8 5-8 5z" fill="currentColor" /></svg>}
        </button>
        <div className="shrink-0 leading-none">
          <div className="text-xl font-extrabold tabular-nums text-white">{ano}</div>
          <div className="mt-0.5 text-[10px] text-slate-400">linha do tempo</div>
        </div>
        <div className="relative flex-1">
          <input type="range" min={anos[0]} max={anos[anos.length - 1]} step={1} value={ano} onChange={(e) => onChange(+e.target.value)} className="w-full" aria-label="Ano" />
          <div className="flex justify-between px-[2px]">
            {anos.map((a) => <button key={a} type="button" onClick={() => onChange(a)} className={`text-[9.5px] tabular-nums ${a === ano ? "font-bold text-emerald-300" : "text-slate-500 hover:text-slate-300"}`}>{String(a).slice(2)}</button>)}
          </div>
        </div>
        <div className="hidden w-[200px] shrink-0 text-[10.5px] leading-snug text-slate-400 xl:block">
          {anoS2 ? <>Imagem: <b className="text-slate-200">Sentinel-2 {anoS2}</b>{anoS2 !== ano && " (mosaico mais próximo)"}</> : <>Imagem: <b className="text-slate-200">{base}</b></>}
          <br />Queimadas, IQA e emergências: <b className="text-slate-200">{ano}</b>
        </div>
      </div>
    </div>
  );
}
