"use client";
import { useState } from "react";
import type { GrupoLegenda, Simbolo } from "@/lib/legend";

function Marca({ s, cor, prisma }: { s: Simbolo; cor: string; prisma?: boolean }) {
  if (s === "linha") return <span className="inline-block h-[3px] w-4 rounded" style={{ background: cor }} />;
  if (s === "raio") return <span className="inline-block h-3 w-3 rounded-full border-2 border-dashed" style={{ borderColor: cor }} />;
  if (s === "contorno") return <span className="inline-block h-3 w-3.5 rounded-sm border-2" style={{ borderColor: cor }} />;
  if (s === "poligono") return <span className="inline-block h-3 w-3.5 rounded-sm" style={{ background: cor + "99", outline: `1px solid ${cor}` }} />;
  if (s === "coluna") return prisma ? <span className="inline-block h-3.5 w-2.5" style={{ background: cor }} /> : <span className="inline-block h-3.5 w-2 rounded-t-full" style={{ background: cor }} />;
  if (s === "edificio" || s === "unidade") return <span className="inline-block h-3 w-3.5" style={{ background: cor, boxShadow: `2px -2px 0 ${cor}88` }} />;
  if (s === "imagem") return <span className="inline-block h-3 w-3.5 rounded-sm" style={{ background: `linear-gradient(135deg, ${cor}, #0f172a)` }} />;
  return <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: cor }} />;
}

export default function Legend({ grupos, esq, dir }: { grupos: GrupoLegenda[]; esq: boolean; dir: boolean }) {
  const [aberta, setAberta] = useState(true);
  const n = grupos.reduce((a, g) => a + g.itens.length, 0);
  return (
    <div className={`glass absolute bottom-[84px] z-20 w-[268px] overflow-hidden rounded-2xl transition-all ${esq ? "left-[354px]" : "left-3"} ${dir ? "" : ""}`}>
      <button type="button" onClick={() => setAberta(!aberta)} aria-expanded={aberta} className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left">
        <span className="text-[12.5px] font-bold text-white">Legenda <span className="font-medium text-slate-400">· {n} itens</span></span>
        <svg width="10" height="10" viewBox="0 0 10 10" className={`text-slate-400 transition-transform ${aberta ? "rotate-90" : ""}`}><path d="M3 1l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
      </button>
      {aberta && (
        <div className="scroll max-h-[30vh] overflow-y-auto border-t border-white/[0.07] px-3 pb-2.5 pt-1.5">
          {grupos.map((g) => (
            <div key={g.titulo} className="mb-2 last:mb-0">
              <div className="mb-1 text-[9.5px] font-bold uppercase tracking-wider" style={{ color: g.cor }}>{g.titulo}</div>
              {g.itens.map((i) => (
                <div key={i.id} className="mb-1">
                  <div className="flex items-center gap-2 text-[11.5px] leading-tight text-slate-100"><span className="grid w-4 shrink-0 place-items-center"><Marca s={i.simbolo} cor={i.cor} prisma={i.id === "previstos"} /></span>{i.rotulo}</div>
                  {i.classes && <div className="ml-6 mt-0.5 space-y-0.5">{i.classes.map((c) => <div key={c.rotulo} className="flex items-center gap-1.5 text-[10.5px] text-slate-300"><i className="h-2 w-2 shrink-0 rounded-full" style={{ background: c.cor }} />{c.rotulo}</div>)}</div>}
                  {i.nota && <div className="ml-6 text-[10px] leading-snug text-slate-500">{i.nota}</div>}
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
