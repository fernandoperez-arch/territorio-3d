// Capturas de tela da plataforma em alta resolução, via Chrome DevTools Protocol (sem dependências).
// uso: node scripts/captura.mjs <saida.png> "<url>" [espera_ms] ["js a executar antes da captura"]
import { spawn } from "node:child_process";
import { writeFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [out, url, espera = "14000", js = ""] = process.argv.slice(2);
const perfil = mkdtempSync(join(tmpdir(), "captura-"));
const porta = 9300 + Math.floor(Math.random() * 500);
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", `--remote-debugging-port=${porta}`, "--window-size=1680,980", "--hide-scrollbars", "--no-first-run", "--enable-unsafe-swiftshader",
  "--ignore-gpu-blocklist", `--user-data-dir=${perfil}`, "about:blank"], { stdio: "ignore" });
const dorme = (ms) => new Promise((r) => setTimeout(r, ms));
try {
  let alvo;
  for (let i = 0; i < 40 && !alvo; i++) {
    await dorme(250);
    try { alvo = (await (await fetch(`http://127.0.0.1:${porta}/json`)).json()).find((t) => t.type === "page"); } catch { /* aguardando o Chrome */ }
  }
  const ws = new WebSocket(alvo.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0; const pend = new Map();
  ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pend.has(d.id)) { pend.get(d.id)(d.result ?? d); pend.delete(d.id); } };
  const cdp = (method, params = {}) => new Promise((r) => { pend.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
  await cdp("Emulation.setDeviceMetricsOverride", { width: 1680, height: 980, deviceScaleFactor: 1, mobile: false });
  await cdp("Page.enable");
  await cdp("Page.navigate", { url });
  await dorme(Number(espera));
  if (js) { const r = await cdp("Runtime.evaluate", { expression: `(async()=>{${js}})()`, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) console.error("erro js:", r.exceptionDetails.text, r.exceptionDetails.exception?.description ?? ""); else if (r.result?.value !== undefined) console.log("retorno:", JSON.stringify(r.result.value)); await dorme(3500); }
  const shot = await cdp("Page.captureScreenshot", { format: "jpeg", quality: 88 });
  writeFileSync(out, Buffer.from(shot.data, "base64"));
  console.log("ok", out);
} finally {
  const fim = new Promise((r) => chrome.once("exit", r)); chrome.kill(); await Promise.race([fim, dorme(4000)]);
  try { rmSync(perfil, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* o sistema limpa depois */ }
}
