"use client";
import dynamic from "next/dynamic";

const Platform = dynamic(() => import("@/components/Platform"), {
  ssr: false,
  loading: () => <div className="grid h-screen place-items-center text-sm text-slate-400">Carregando a cena 3D…</div>,
});

export default function Page() {
  return <Platform />;
}
