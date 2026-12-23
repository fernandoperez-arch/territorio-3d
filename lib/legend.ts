/* Legenda do mapa: montada a partir das camadas ativas, da imagem de fundo e das camadas temáticas. */
import { DIMENSOES, LAYERS, type LayerDef } from "./layers";
import { BASES, TEMATICAS } from "./imagery";
import type { Catalogo } from "./data";

export type Simbolo = LayerDef["tipo"] | "imagem" | "raio" | "unidade";
export type ItemLegenda = { id: string; rotulo: string; cor: string; simbolo: Simbolo; classes?: { cor: string; rotulo: string }[]; nota?: string; fonte?: string };
export type GrupoLegenda = { titulo: string; cor: string; itens: ItemLegenda[] };

export function montarLegenda(ativos: Set<string>, cat: Catalogo, base: string, overlays: Record<string, number>, raio: number, anoS2: number | null, temEdificios: boolean): GrupoLegenda[] {
  const grupos: GrupoLegenda[] = [];
  grupos.push({ titulo: "Unidade e recorte", cor: "#34d399", itens: [
    { id: "unidade", rotulo: temEdificios ? "Limite do sítio industrial" : "Unidade em análise (volume)", cor: "#34d399", simbolo: "unidade" },
    { id: "raio", rotulo: `Raio selecionado (${raio} km)`, cor: "#34d399", simbolo: "raio" },
    { id: "raios", rotulo: "Demais raios de análise", cor: "#e2e8f0", simbolo: "raio" },
  ] });
  for (const d of DIMENSOES) {
    const itens = LAYERS.filter((l) => l.dimensao === d.id && ativos.has(l.id) && cat[l.id]).map((l): ItemLegenda => ({
      id: l.id, rotulo: l.titulo, cor: l.cor, simbolo: l.tipo, classes: l.legenda, nota: l.nota, fonte: cat[l.id]?.fonte }));
    if (itens.length) grupos.push({ titulo: d.titulo, cor: d.cor, itens });
  }
  const b = BASES.find((x) => x.id === base);
  const imgs: ItemLegenda[] = [];
  if (b) imgs.push({ id: "base", rotulo: b.id === "s2" && anoS2 ? `${b.titulo} — ${anoS2}` : b.titulo, cor: "#64748b", simbolo: "imagem", fonte: b.credito });
  for (const t of TEMATICAS) if (overlays[t.id] !== undefined) imgs.push({ id: t.id, rotulo: t.titulo, cor: t.grupo === "Copernicus" ? "#60a5fa" : "#f59e0b", simbolo: "imagem", nota: t.legenda, fonte: t.credito });
  if (imgs.length) grupos.push({ titulo: "Imagens de satélite", cor: "#94a3b8", itens: imgs });
  return grupos;
}

/** Compõe a imagem exportada: mapa + título + legenda + fontes. */
export async function comporFigura(dataUrl: string, titulo: string, subtitulo: string, grupos: GrupoLegenda[]): Promise<string> {
  const img = new Image();
  await new Promise<void>((ok, erro) => { img.onload = () => ok(); img.onerror = () => erro(new Error("imagem")); img.src = dataUrl; });
  const c = document.createElement("canvas");
  c.width = img.width; c.height = img.height;
  const x = c.getContext("2d")!;
  x.drawImage(img, 0, 0);
  const k = Math.max(1, img.width / 1500);
  const F = (peso: number, tam: number) => `${peso} ${Math.round(tam * k)}px Figtree, sans-serif`;
  const caixa = (px: number, py: number, w: number, h: number) => { x.fillStyle = "rgba(9,14,26,0.86)"; x.beginPath(); x.roundRect(px, py, w, h, 12 * k); x.fill(); };
  // título
  x.font = F(800, 20); const wt = Math.max(x.measureText(titulo).width, (x.font = F(500, 13), x.measureText(subtitulo).width)) + 32 * k;
  caixa(16 * k, 16 * k, wt, 62 * k);
  x.fillStyle = "#fff"; x.font = F(800, 20); x.fillText(titulo, 32 * k, 42 * k);
  x.fillStyle = "#cbd5e1"; x.font = F(500, 13); x.fillText(subtitulo, 32 * k, 64 * k);
  // legenda
  const linhas: { tipo: "g" | "i" | "c"; texto: string; cor: string }[] = [];
  for (const g of grupos) { linhas.push({ tipo: "g", texto: g.titulo, cor: g.cor }); for (const i of g.itens) { linhas.push({ tipo: "i", texto: i.rotulo, cor: i.cor }); (i.classes ?? []).forEach((cl) => linhas.push({ tipo: "c", texto: cl.rotulo, cor: cl.cor })); } }
  const lh = 17 * k; x.font = F(500, 12);
  const wl = Math.min(img.width * 0.34, Math.max(...linhas.map((l) => x.measureText(l.texto).width)) + 60 * k);
  const max = Math.floor((img.height - 150 * k) / lh);
  const vis = linhas.slice(0, max);
  while (vis.length && vis[vis.length - 1].tipo === "g") vis.pop();   // não termina em título de grupo sem itens
  const hl = vis.length * lh + 44 * k;
  const ly = img.height - hl - 16 * k;
  caixa(16 * k, ly, wl, hl);
  x.fillStyle = "#fff"; x.font = F(700, 13); x.fillText("Legenda", 30 * k, ly + 24 * k);
  vis.forEach((l, n) => {
    const y = ly + 44 * k + n * lh;
    if (l.tipo === "g") { x.fillStyle = l.cor; x.font = F(700, 11); x.fillText(l.texto.toUpperCase(), 30 * k, y); return; }
    const dx = l.tipo === "c" ? 44 * k : 30 * k;
    x.fillStyle = l.cor; x.beginPath(); x.arc(dx + 5 * k, y - 4 * k, (l.tipo === "c" ? 4 : 5) * k, 0, Math.PI * 2); x.fill();
    x.fillStyle = l.tipo === "c" ? "#cbd5e1" : "#f1f5f9"; x.font = F(l.tipo === "c" ? 400 : 500, l.tipo === "c" ? 11 : 12);
    let t = l.texto; while (x.measureText(t).width > wl - dx - 30 * k && t.length > 8) t = t.slice(0, -2); if (t !== l.texto) t += "…";
    x.fillText(t, dx + 16 * k, y);
  });
  // fontes
  const fontes = [...new Set(grupos.flatMap((g) => g.itens.map((i) => i.fonte).filter(Boolean) as string[]).map((f) => f.split(" — ")[0].split(",")[0].trim()))].join("; ");
  x.font = F(400, 10.5);
  const texto = `Fontes: ${fontes}. Elaboração: plataforma Território 3D. Alertas são triagem territorial, não comprovam causalidade.`;
  const largura = img.width - wl - 64 * k; const palavras = texto.split(" "); const lin: string[] = []; let atual = "";
  for (const p of palavras) { if (x.measureText(atual + " " + p).width > largura) { lin.push(atual); atual = p; } else atual = atual ? atual + " " + p : p; }
  lin.push(atual);
  const hf = lin.length * 14 * k + 16 * k;
  caixa(wl + 32 * k, img.height - hf - 16 * k, largura + 24 * k, hf);
  x.fillStyle = "#cbd5e1"; lin.forEach((t, n) => x.fillText(t, wl + 44 * k, img.height - hf - 16 * k + 20 * k + n * 14 * k));
  return c.toDataURL("image/png");
}
