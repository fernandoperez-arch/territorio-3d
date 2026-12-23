import type { Metadata } from "next";
import { Figtree } from "next/font/google";
import "./globals.css";

const figtree = Figtree({ variable: "--font-figtree", subsets: ["latin"], weight: ["300", "400", "500", "600", "700", "800"] });

export const metadata: Metadata = {
  title: "Território 3D — inteligência territorial e impactos cumulativos",
  description: "Plataforma 3D de análise territorial, ESG e avaliação de impactos cumulativos de unidades industriais no Brasil.",
  robots: { index: false, follow: false },   // versão em avaliação: abre pelo link, mas fica fora dos buscadores
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className={`${figtree.variable} h-full antialiased`}>
      <body className="h-full overflow-hidden">{children}</body>
    </html>
  );
}
