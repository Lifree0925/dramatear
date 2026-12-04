/** 预处理产物：场景切分、时长区间与场景帧。 */

import { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { EpisodeScene, TaskDetailVideo } from "../../api/artifacts";
import { useVideoEpisodes } from "../../api/artifacts";
import { errorMessage } from "../../lib/format";
import { ErrorNotice, Spinner } from "../States";
import { Tag } from "../Tag";
import { FrameThumb } from "./common";
import { formatSeconds, hasPreprocessOutput } from "./helpers";

/** 浮层顶栏统计：字幕来源只有场景接口才有，和卡片共用同一查询缓存。 */
export function PreprocessHeader({ video }: { video: TaskDetailVideo }) {
  const ready = hasPreprocessOutput(video);
  const episodesQuery = useVideoEpisodes(video.id, ready);

  if (!ready) return <Tag tone="neutral">未预处理</Tag>;

  const scenes = episodesQuery.data?.scenes ?? [];
  const subtitleSources = episodesQuery.data?.subtitle_sources ?? [];
  const sceneCount = video.scene_count ?? scenes.length;
  const frameCount =
    video.frame_count ??
    scenes.reduce((total, scene) => total + (scene.frames?.length ?? 0), 0);

  return (
    <>
      <Badge variant="secondary">场景 {sceneCount}</Badge>
      <Badge variant="secondary">帧 {frameCount}</Badge>
      <Badge variant="secondary">
        {subtitleSources.length > 0 ? subtitleSources.join("+") : "无字幕"}
      </Badge>
    </>
  );
}

export function PreprocessCard({ video }: { video: TaskDetailVideo }) {
  const ready = hasPreprocessOutput(video);
  const episodesQuery = useVideoEpisodes(video.id, ready);
  const scenes = episodesQuery.data?.scenes ?? [];

  if (!ready) return null;

  return (
    <>
      {episodesQuery.isPending ? (
        <p className="flex items-center gap-2 text-xs text-(--color-muted)">
          <Spinner />
          加载中
        </p>
      ) : episodesQuery.isError ? (
        <ErrorNotice
          message={errorMessage(episodesQuery.error)}
          onRetry={() => void episodesQuery.refetch()}
        />
      ) : scenes.length === 0 ? (
        <p className="text-xs text-(--color-muted)">无场景</p>
      ) : (
        <div className="space-y-2">
          {scenes.map((scene, index) => (
            <SceneRow
              key={`${video.id}-${scene.id}`}
              videoId={video.id}
              scene={scene}
              defaultOpen={index === 0}
            />
          ))}
        </div>
      )}
    </>
  );
}

function SceneRow({
  videoId,
  scene,
  defaultOpen,
}: {
  videoId: number;
  scene: EpisodeScene;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const frames = scene.frames ?? [];
  const expandable = frames.length > 0;

  // 整行可点，用户不需要精确点中右侧箭头才能展开场景帧
  const row = (
    <>
      <span className="font-mono text-xs font-medium">{scene.id}</span>
      <span className="text-xs tabular-nums text-(--color-muted)">
        {formatSeconds(scene.start)}s – {formatSeconds(scene.end)}s
      </span>
      <span className="text-xs text-(--color-muted)">{frames.length} 帧</span>
      {expandable && (
        <span className="ml-auto text-(--color-muted)">
          {open ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
        </span>
      )}
    </>
  );

  return (
    <div className="rounded-lg border border-(--color-border) p-2.5">
      {expandable ? (
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          aria-expanded={open}
          className="flex w-full flex-wrap items-center gap-2 text-left"
        >
          {row}
        </button>
      ) : (
        <div className="flex flex-wrap items-center gap-2">{row}</div>
      )}

      {open && expandable && (
        <div className="mt-2 flex gap-2 overflow-x-auto pb-1">
          {frames.map((frame) => (
            <FrameThumb key={frame} videoId={videoId} name={frame} size={64} />
          ))}
        </div>
      )}
    </div>
  );
}
