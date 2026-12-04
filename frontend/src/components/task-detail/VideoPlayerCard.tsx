/** 视频播放器：置于统一浮层内播放。 */

import { useState } from "react";
import type { TaskDetailVideo } from "../../api/artifacts";
import { mediaUrl } from "../../lib/media";

export function VideoPlayerCard({ video }: { video: TaskDetailVideo }) {
  const [failed, setFailed] = useState(false);

  if (failed) {
    return <p className="text-sm text-(--color-muted)">视频加载失败</p>;
  }

  return (
    <video
      controls
      preload="metadata"
      className="mx-auto max-h-[60vh] w-full rounded-lg bg-black object-contain"
      src={mediaUrl(`/videos/${video.id}/file`)}
      onError={() => setFailed(true)}
    />
  );
}
