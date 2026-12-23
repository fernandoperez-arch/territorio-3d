import type { NextConfig } from "next";

// Aplicação 100% estática (dados em /public/data): publica em Netlify ou qualquer servidor de arquivos.
const nextConfig: NextConfig = {
  output: "export",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,   // "/nome-do-repositorio" no GitHub Pages
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
};

export default nextConfig;
