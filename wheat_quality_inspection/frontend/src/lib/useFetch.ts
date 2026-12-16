import { useCallback, useEffect, useRef, useState } from "react";
import { api, cleanParams, errorMessage } from "./api";

/** GET with loading/error state. Re-fetches when `path` or the serialised params change. */
export function useFetch<T>(path: string | null, params?: Record<string, unknown>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!path);
  const key = JSON.stringify(params ?? {});
  const seq = useRef(0);

  const load = useCallback(async () => {
    if (!path) return;
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const r = await api.get<T>(path, { params: cleanParams(JSON.parse(key)) });
      if (id === seq.current) setData(r.data);
    } catch (e) {
      if (id === seq.current) setError(errorMessage(e, "Could not load data."));
    } finally {
      if (id === seq.current) setLoading(false);
    }
  }, [path, key]);

  useEffect(() => {
    void load();
  }, [load]);

  return { data, error, loading, reload: load, setData };
}
