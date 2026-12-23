"use client";
import { useEffect, useState, type ReactNode } from "react";
import { useFloating, offset, flip, shift, useHover, useFocus, useDismiss, useRole, useInteractions, FloatingPortal, autoUpdate } from "@floating-ui/react";

/** Dica flutuante (floating-ui) para botões e rótulos. */
export function Tip({ label, children, side = "top" }: { label: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  const [open, setOpen] = useState(false);
  const { refs, floatingStyles, context } = useFloating({ open, onOpenChange: setOpen, placement: side, whileElementsMounted: autoUpdate, middleware: [offset(8), flip(), shift({ padding: 8 })] });
  const { getReferenceProps, getFloatingProps } = useInteractions([useHover(context, { delay: { open: 250 } }), useFocus(context), useDismiss(context), useRole(context, { role: "tooltip" })]);
  return (
    <>
      <span ref={refs.setReference} {...getReferenceProps()} className="inline-flex">{children}</span>
      {open && (
        <FloatingPortal>
          <div ref={refs.setFloating} style={floatingStyles} {...getFloatingProps()} className="glass z-[80] max-w-xs rounded-lg px-2.5 py-1.5 text-xs leading-snug text-slate-100">{label}</div>
        </FloatingPortal>
      )}
    </>
  );
}

/** Dica que segue o cursor sobre a cena 3D (elemento virtual do floating-ui). */
export function CursorTip({ x, y, title, subtitle }: { x: number; y: number; title: string; subtitle: string }) {
  const { refs, floatingStyles } = useFloating({ open: true, placement: "right-start", middleware: [offset(14), flip(), shift({ padding: 10 })] });
  useEffect(() => {
    refs.setPositionReference({ getBoundingClientRect: () => ({ x, y, left: x, top: y, right: x, bottom: y, width: 0, height: 0, toJSON: () => ({}) }) as DOMRect });
  }, [refs, x, y]);
  return (
    <FloatingPortal>
      <div ref={refs.setFloating} style={floatingStyles} className="glass pointer-events-none z-[70] max-w-[280px] rounded-lg px-3 py-2">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-300/90">{subtitle}</div>
        <div className="text-[13px] font-medium leading-snug text-white">{title}</div>
      </div>
    </FloatingPortal>
  );
}

export function Switch({ on, onChange, cor = "#34d399", label }: { on: boolean; onChange: (v: boolean) => void; cor?: string; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={() => onChange(!on)}
      className="relative h-[18px] w-8 shrink-0 rounded-full transition-colors" style={{ background: on ? cor : "rgba(255,255,255,.14)" }}>
      <span className="absolute top-[2px] h-[14px] w-[14px] rounded-full bg-white shadow transition-all" style={{ left: on ? 16 : 2 }} />
    </button>
  );
}

export function Seg<T extends string | number>({ value, options, onChange, size = "md" }: { value: T; options: { v: T; l: ReactNode; tip?: string }[]; onChange: (v: T) => void; size?: "sm" | "md" }) {
  return (
    <div className="inline-flex rounded-lg bg-white/[0.06] p-0.5">
      {options.map((o) => (
        <button key={String(o.v)} type="button" title={o.tip} onClick={() => onChange(o.v)}
          className={`rounded-md font-semibold transition ${size === "sm" ? "px-2 py-0.5 text-[11px]" : "px-2.5 py-1 text-xs"} ${o.v === value ? "bg-emerald-400 text-emerald-950" : "text-slate-300 hover:bg-white/10"}`}>{o.l}</button>
      ))}
    </div>
  );
}

export function Section({ title, hint, right, defaultOpen = true, children, cor }: { title: ReactNode; hint?: ReactNode; right?: ReactNode; defaultOpen?: boolean; children: ReactNode; cor?: string }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="border-b border-white/[0.07] last:border-0">
      <div className="flex items-center gap-2 px-3.5 py-2.5">
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex min-w-0 flex-1 items-center gap-2 text-left">
          {cor && <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: cor }} />}
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-semibold text-slate-100">{title}</span>
            {hint && <span className="block truncate text-[11px] text-slate-400">{hint}</span>}
          </span>
          <svg width="10" height="10" viewBox="0 0 10 10" className={`shrink-0 text-slate-500 transition-transform ${open ? "rotate-90" : ""}`}><path d="M3 1l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
        </button>
        {right}
      </div>
      {open && <div className="px-3.5 pb-3">{children}</div>}
    </section>
  );
}

export function Stat({ label, value, unit, tone, hint }: { label: string; value: ReactNode; unit?: string; tone?: "ok" | "warn" | "bad"; hint?: string }) {
  const c = tone === "bad" ? "text-red-400" : tone === "warn" ? "text-amber-300" : tone === "ok" ? "text-emerald-300" : "text-white";
  return (
    <div className="rounded-xl bg-white/[0.045] p-2.5" title={hint}>
      <div className="text-[10.5px] font-medium uppercase tracking-wide text-slate-400">{label}</div>
      <div className={`mt-0.5 text-lg font-bold leading-tight ${c}`}>{value}{unit && <span className="ml-1 text-[11px] font-medium text-slate-400">{unit}</span>}</div>
    </div>
  );
}

export function Bars({ items, unit, max: mx }: { items: { label: string; value: number; cor?: string; sub?: string }[]; unit?: (v: number) => string; max?: number }) {
  const max = mx ?? Math.max(1e-9, ...items.map((i) => i.value));
  return (
    <div className="space-y-1.5">
      {items.map((i) => (
        <div key={i.label}>
          <div className="flex items-baseline justify-between gap-2 text-[11.5px]">
            <span className="truncate text-slate-200">{i.label}{i.sub && <span className="ml-1 text-slate-500">{i.sub}</span>}</span>
            <span className="shrink-0 font-semibold tabular-nums text-slate-100">{unit ? unit(i.value) : i.value}</span>
          </div>
          <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-white/[0.07]"><div className="h-full rounded-full transition-all duration-500" style={{ width: `${Math.min(100, (i.value / max) * 100)}%`, background: i.cor ?? "#34d399" }} /></div>
        </div>
      ))}
    </div>
  );
}

export type Serie = { nome: string; cor: string; pontos: [number, number][]; tracejada?: boolean };
/** Gráfico de linhas em SVG com leitura por passagem do mouse. */
export function LineChart({ series, height = 150, faixas, yLabel, yMax, marcador, fmtY = (v) => String(Math.round(v)) }:
  { series: Serie[]; height?: number; faixas?: { y: number; cor: string; rotulo: string }[]; yLabel?: string; yMax?: number; marcador?: number; fmtY?: (v: number) => string }) {
  const [hx, setHx] = useState<number | null>(null);
  const W = 320, H = height, L = 38, R = 8, T = 10, B = 20;
  const all = series.flatMap((s) => s.pontos);
  if (!all.length) return <div className="py-6 text-center text-xs text-slate-500">Sem dados para o gráfico.</div>;
  const x0 = Math.min(...all.map((p) => p[0])), x1 = Math.max(...all.map((p) => p[0]));
  const y1 = (yMax ?? Math.max(...all.map((p) => p[1]), ...(faixas ?? []).map((f) => f.y))) * 1.08 || 1;
  const X = (v: number) => L + ((v - x0) / Math.max(1e-9, x1 - x0)) * (W - L - R);
  const Y = (v: number) => H - B - (Math.min(v, y1) / y1) * (H - T - B);
  const anos = [...new Set(all.map((p) => p[0]))].sort((a, b) => a - b);
  const near = hx === null ? null : anos.reduce((a, b) => (Math.abs(b - hx) < Math.abs(a - hx) ? b : a));
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={yLabel}
        onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setHx(x0 + (((e.clientX - r.left) / r.width) * W - L) / (W - L - R) * (x1 - x0)); }} onMouseLeave={() => setHx(null)}>
        {[0, 0.25, 0.5, 0.75, 1].map((f) => (
          <g key={f}><line x1={L} x2={W - R} y1={Y(y1 * f / 1.08)} y2={Y(y1 * f / 1.08)} stroke="rgba(255,255,255,.07)" />
            <text x={L - 5} y={Y(y1 * f / 1.08) + 3} textAnchor="end" fontSize="9" fill="#94a3b8">{fmtY(y1 * f / 1.08)}</text></g>
        ))}
        {faixas?.map((f) => (<g key={f.rotulo}><line x1={L} x2={W - R} y1={Y(f.y)} y2={Y(f.y)} stroke={f.cor} strokeDasharray="4 3" strokeWidth="1" />
          <text x={W - R} y={Y(f.y) - 3} textAnchor="end" fontSize="8.5" fill={f.cor}>{f.rotulo}</text></g>))}
        {[x0, Math.round((x0 + x1) / 2), x1].map((v) => <text key={v} x={X(v)} y={H - 5} textAnchor="middle" fontSize="9" fill="#94a3b8">{v}</text>)}
        {marcador !== undefined && marcador >= x0 && marcador <= x1 && <line x1={X(marcador)} x2={X(marcador)} y1={T} y2={H - B} stroke="#34d399" strokeWidth="1" strokeDasharray="2 3" />}
        {series.map((s) => (<path key={s.nome} d={s.pontos.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("")} fill="none" stroke={s.cor} strokeWidth="2" strokeDasharray={s.tracejada ? "5 4" : undefined} strokeLinejoin="round" />))}
        {near !== null && <line x1={X(near)} x2={X(near)} y1={T} y2={H - B} stroke="rgba(255,255,255,.35)" />}
        {near !== null && series.map((s) => { const p = s.pontos.find((q) => q[0] === near); return p ? <circle key={s.nome} cx={X(p[0])} cy={Y(p[1])} r="3.2" fill={s.cor} stroke="#0b1220" /> : null; })}
      </svg>
      {near !== null && (
        <div className="glass pointer-events-none absolute right-1 top-1 rounded-md px-2 py-1 text-[10.5px]">
          <div className="font-bold text-white">{near}</div>
          {series.map((s) => { const p = s.pontos.find((q) => q[0] === near); return p ? <div key={s.nome} className="flex items-center gap-1.5 text-slate-200"><i className="h-1.5 w-1.5 rounded-full" style={{ background: s.cor }} />{s.nome}: <b>{fmtY(p[1])}</b></div> : null; })}
        </div>
      )}
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5">{series.map((s) => <span key={s.nome} className="flex items-center gap-1 text-[10.5px] text-slate-300"><i className="h-0.5 w-3" style={{ background: s.cor }} />{s.nome}</span>)}</div>
    </div>
  );
}

export const Badge = ({ children, cor = "#94a3b8" }: { children: ReactNode; cor?: string }) => (
  <span className="inline-flex items-center rounded-full px-1.5 py-[1px] text-[10px] font-semibold" style={{ background: cor + "26", color: cor }}>{children}</span>
);

export function Fonte({ children }: { children: ReactNode }) {
  return <p className="mt-2 text-[10.5px] leading-snug text-slate-500">{children}</p>;
}
