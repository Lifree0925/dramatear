/** 任务详情共享的小部件：帧缩略图。 */

import { useState } from "react";
import { cn } from "@/lib/utils";
import { mediaUrl } from "../../lib/media";

export function FrameThumb({
  videoId,
  name,
  size = 64,
  className,
}: {
  videoId: number;
  name: string;
  size?: number;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);

  if (failed) {
    return (
      <div
        aria-hidden="true"
        className={cn("shrink-0 rounded-md bg-(--color-panel2)", className)}
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <button
      type="button"
      onClick={() =>
        window.open(
          mediaUrl(`/videos/${videoId}/frames/${name}`),
          "_blank",
          "noopener,noreferrer",
        )
      }
      aria-label={`查看原图 ${name}`}
      title={name}
      className={cn(
        "shrink-0 overflow-hidden rounded-md bg-(--color-panel2) ring-1 ring-foreground/5 transition-opacity hover:opacity-80",
        className,
      )}
      style={{ width: size, height: size }}
    >
      <img
        src={mediaUrl(`/videos/${videoId}/frames/${name}`)}
        alt={name}
        width={size}
        height={size}
        loading="lazy"
        className="size-full object-cover"
        onError={() => setFailed(true)}
      />
    </button>
  );
}
