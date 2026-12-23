"use client";
import { useEffect, useState } from "react";
import { getJson, dataUrl, type FC } from "./data";

/** propriedades das feições de uma camada (sem geometria) */
export function useProps<P = Record<string, unknown>>(fid: string, layer: string, enabled = true): P[] | null {
  const [v, setV] = useState<P[] | null>(null);
  useEffect(() => {
    let ok = true;
    if (!enabled) return;
    getJson<FC<P>>(dataUrl(fid, `${layer}.geojson`)).then((fc) => ok && setV(fc ? fc.features.map((f) => f.properties) : []));
    return () => { ok = false; };
  }, [fid, layer, enabled]);
  return v;
}

export function useJson<T>(fid: string, file: string): T | null {
  const [v, setV] = useState<T | null>(null);
  useEffect(() => {
    let ok = true;
    getJson<T>(dataUrl(fid, file)).then((d) => ok && setV(d));
    return () => { ok = false; };
  }, [fid, file]);
  return v;
}
