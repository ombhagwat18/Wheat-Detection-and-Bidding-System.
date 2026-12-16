import { ImageOff } from "lucide-react";
import { useEffect, useState } from "react";
import { api, apiPath } from "@/lib/api";
import { cn } from "@/lib/utils";

/** Images are protected by the API, so they are fetched with the bearer token and shown from a blob URL. */
export function AuthImage({ src, alt, className }: { src: string | null; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!src) return;
    let revoked = false;
    let objectUrl: string | null = null;
    setFailed(false);
    setUrl(null);
    api
      .get(apiPath(src), { responseType: "blob" })
      .then((r) => {
        if (revoked) return;
        objectUrl = URL.createObjectURL(r.data as Blob);
        setUrl(objectUrl);
      })
      .catch(() => !revoked && setFailed(true));
    return () => {
      revoked = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src]);

  if (!src || failed)
    return (
      <div className={cn("flex items-center justify-center bg-muted text-muted-foreground", className)} role="img" aria-label={`${alt} (unavailable)`}>
        <ImageOff className="size-5" aria-hidden />
      </div>
    );
  if (!url) return <div className={cn("animate-pulse bg-muted", className)} aria-label={`${alt} (loading)`} role="img" />;
  return <img src={url} alt={alt} className={cn("object-contain", className)} />;
}
