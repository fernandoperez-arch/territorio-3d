"use client";
import { useEffect, useRef } from "react";

/** Infográfico declarativo (AntV Infographic), renderizado em SVG no tema escuro da plataforma. */
export default function InfographicView({ syntax, height = 250 }: { syntax: string; height?: number }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    type Inst = { render: (s: string) => void; destroy?: () => void };
    const ref: { inst: Inst | null } = { inst: null };
    let vivo = true;
    import("@antv/infographic").then(({ Infographic }) => {
      if (!vivo || !el.current) return;
      el.current.innerHTML = "";
      ref.inst = new Infographic({ container: el.current, width: "100%", height, theme: "dark",
        themeConfig: { colorPrimary: "#34d399", colorBg: "#0b1220", palette: ["#34d399", "#38bdf8", "#facc15", "#fb923c", "#e879f9", "#f87171"] },
        svg: { background: false } } as never) as unknown as Inst;
      try { ref.inst.render(syntax); } catch (e) { console.warn("infográfico", e); }
    });
    return () => { vivo = false; try { ref.inst?.destroy?.(); } catch { /* instância já removida */ } };
  }, [syntax, height]);
  return <div ref={el} className="w-full overflow-hidden rounded-xl bg-[#0b1220] [&_svg]:h-auto [&_svg]:w-full" style={{ minHeight: height }} />;
}
