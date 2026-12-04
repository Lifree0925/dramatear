/** 角色锚点库：固定角色键、稳定特征与参照帧。 */

import type { TaskDetailVideo } from "../../api/artifacts";
import { useVideoAnchors } from "../../api/artifacts";
import { errorMessage } from "../../lib/format";
import { ErrorNotice, Spinner } from "../States";
import { Tag } from "../Tag";
import { FrameThumb } from "./common";
import { latestAppearance } from "./helpers";

export function AnchorLibraryCard({ video }: { video: TaskDetailVideo }) {
  // L1 已开始就意味着锚点提取尝试过；未开始时不必请求，直接展示未生成
  const expected = video.has_anchors === true || video.has_l1 === true;
  const anchorsQuery = useVideoAnchors(video.id, expected);
  const anchors = anchorsQuery.data?.anchors ?? [];

  if (!expected) return null;

  return (
    <>
      {anchorsQuery.isPending ? (
        <p className="flex items-center gap-2 text-xs text-(--color-muted)">
          <Spinner />
          加载中
        </p>
      ) : anchorsQuery.isError ? (
        <ErrorNotice
          message={errorMessage(anchorsQuery.error)}
          onRetry={() => void anchorsQuery.refetch()}
        />
      ) : anchors.length === 0 ? null : (
        <div className="space-y-2">
          {anchors.map((anchor) => {
            const appearance = latestAppearance(anchor.appearances);
            const frame = appearance?.ref_frame ?? anchor.ref_frame;
            const frameVideoId =
              appearance?.video_id ?? anchor.video_id ?? video.id;

            return (
              <div
                key={anchor.char_key}
                className="flex items-start gap-3 rounded-lg border border-(--color-border) p-2.5"
              >
                <div className="min-w-0 flex-1">
                  <Tag tone="accent">{anchor.char_key}</Tag>
                  <p className="mt-1.5 text-xs leading-relaxed break-words text-(--color-muted)">
                    {anchor.desc}
                  </p>
                </div>
                {frame && (
                  <FrameThumb key={frame} videoId={frameVideoId} name={frame} size={96} />
                )}
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
