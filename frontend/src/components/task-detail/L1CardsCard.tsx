/** L1 场景卡：证据帧、可见人物、地点动作与复核标记。 */

import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type {
  AnchorItem,
  EpisodeScene,
  SceneCard,
  TaskDetailVideo,
} from "../../api/artifacts";
import { useVideoCards, useVideoEpisodes } from "../../api/artifacts";
import { errorMessage } from "../../lib/format";
import { ErrorNotice, Spinner } from "../States";
import { Tag } from "../Tag";
import { FrameThumb } from "./common";
import { anchorRefFrame } from "./helpers";

export function L1CardsCard({
  video,
  anchors,
}: {
  video: TaskDetailVideo;
  anchors: AnchorItem[];
}) {
  const enabled = video.has_l1 === true;
  const cardsQuery = useVideoCards(video.id, "l1", enabled);
  const episodesQuery = useVideoEpisodes(video.id, enabled);
  const payload = cardsQuery.data;
  const cards = payload?.cards ?? [];
  const warnings = (payload?.warnings ?? [])
    .map((item) => (typeof item === "string" ? item : JSON.stringify(item)))
    .filter((item) => Boolean(item));

  return (
    <>
      {!enabled ? null : cardsQuery.isPending ? (
        <p className="flex items-center gap-2 text-xs text-(--color-muted)">
          <Spinner />
          加载中
        </p>
      ) : cardsQuery.isError ? (
        <ErrorNotice
          message={errorMessage(cardsQuery.error)}
          onRetry={() => void cardsQuery.refetch()}
        />
      ) : payload?.skipped ? (
        <p className="rounded-lg border border-(--color-warning-border) bg-(--color-warning-soft) px-3 py-2 text-xs text-(--color-warning)">
          {payload.skip_reason || "L1 已跳过"}
        </p>
      ) : cards.length === 0 ? (
        <p className="text-xs text-(--color-muted)">无场景卡</p>
      ) : (
        <div className="space-y-2">
          {cards.map((card) => (
            <L1CardRow
              key={card.scene_id}
              card={card}
              videoId={video.id}
              scenes={episodesQuery.data?.scenes ?? []}
              anchors={anchors}
            />
          ))}
        </div>
      )}

      {warnings.length > 0 && (
        <p className="rounded-lg border border-(--color-warning-border) bg-(--color-warning-soft) px-3 py-2 text-xs text-(--color-warning)">
          {warnings.join("；")}
        </p>
      )}
    </>
  );
}

function L1CardRow({
  card,
  videoId,
  scenes,
  anchors,
}: {
  card: SceneCard;
  videoId: number;
  scenes: EpisodeScene[];
  anchors: AnchorItem[];
}) {
  const evidenceFrames = card.evidence?.frames ?? [];
  const sceneFrames =
    evidenceFrames.length > 0
      ? evidenceFrames
      : (scenes.find((scene) => scene.id === card.scene_id)?.frames ?? []);
  const who = card.who ?? [];
  const emotion = card.emotion ?? [];
  const burnedSubtitle = card.on_screen_text?.burned_subtitle?.trim();

  return (
    <div
      className={cn(
        "flex gap-3 rounded-lg border border-(--color-border) p-3",
        card.review && "border-danger/50 ring-2 ring-danger/15",
      )}
    >
      <div className="flex w-14 shrink-0 flex-col gap-1.5">
        {sceneFrames.map((frame) => (
          <FrameThumb key={frame} videoId={videoId} name={frame} size={56} />
        ))}
      </div>

      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="secondary" className="font-mono text-[11px]">
            {card.scene_id}
          </Badge>
          {card.shot_type && <Badge variant="outline">{card.shot_type}</Badge>}
          {card.review && <Tag tone="danger">待复核</Tag>}
        </div>

        {who.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {who.map((name) => (
              <WhoBadge
                key={name}
                name={name}
                anchors={anchors}
                videoId={videoId}
              />
            ))}
          </div>
        )}

        <dl className="grid gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
          <div className="flex min-w-0 gap-1.5">
            <dt className="shrink-0 text-(--color-muted)">地点</dt>
            <dd className="min-w-0 break-words">{card.location || "—"}</dd>
          </div>
          <div className="flex min-w-0 gap-1.5">
            <dt className="shrink-0 text-(--color-muted)">动作</dt>
            <dd className="min-w-0 break-words">{card.physical_action || "—"}</dd>
          </div>
        </dl>

        {emotion.length > 0 && (
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-xs text-(--color-muted)">情绪</span>
            {emotion.map((item) => (
              <Badge key={item} variant="secondary">
                {item}
              </Badge>
            ))}
          </div>
        )}

        {burnedSubtitle && (
          <p className="text-xs break-words">字幕：{burnedSubtitle}</p>
        )}
      </div>
    </div>
  );
}

function WhoBadge({
  name,
  anchors,
  videoId,
}: {
  name: string;
  anchors: AnchorItem[];
  videoId: number;
}) {
  const reference = anchorRefFrame(anchors, name, videoId);

  return (
    <span className="inline-flex items-center gap-1">
      <Tag tone="accent">{name}</Tag>
      {reference && (
        <FrameThumb
          key={reference.frame}
          videoId={reference.videoId}
          name={reference.frame}
          size={24}
        />
      )}
    </span>
  );
}
