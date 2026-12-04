/** L2 集卡：节拍、钩子、债糖净值与反转位置。 */

import { Badge } from "@/components/ui/badge";
import type { EpisodeCard, TaskDetailVideo } from "../../api/artifacts";
import { useVideoCards } from "../../api/artifacts";
import { errorMessage } from "../../lib/format";
import { ErrorNotice, Spinner } from "../States";
import { Tag, type TagTone } from "../Tag";
import { formatSeconds } from "./helpers";

function debtSugarMeta(type?: string): { label: string; tone: TagTone } {
  if (type === "debt") return { label: "加债", tone: "danger" };
  if (type === "sugar") return { label: "发糖", tone: "success" };
  return { label: "持平", tone: "neutral" };
}

export function L2Card({ video }: { video: TaskDetailVideo }) {
  const enabled = video.has_l2 === true;
  const cardsQuery = useVideoCards(video.id, "l2", enabled);
  const card = cardsQuery.data;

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
      ) : card ? (
        <L2CardBody card={card} />
      ) : null}
    </>
  );
}

function L2CardBody({ card }: { card: EpisodeCard }) {
  const hookStats = Object.entries(card.hook_stats ?? {}).filter(
    ([, count]) => count > 0,
  );
  const endingHook = card.ending_hook;
  const net = card.debt_sugar_net;
  const netMeta = debtSugarMeta(net?.type);
  const beats = card.beats ?? [];
  const reversalPositions = card.reversal_positions ?? [];

  return (
    <>
      <div className="flex flex-wrap items-center gap-1.5">
        {card.ep != null && <Badge variant="secondary">EP{card.ep}</Badge>}
        {card.ep_function && <Tag tone="info">{card.ep_function}</Tag>}
        {endingHook?.category && (
          <Tag tone="warning">
            结尾钩子 {endingHook.category}
            {endingHook.strength != null ? ` · ${endingHook.strength}` : ""}
          </Tag>
        )}
        {(card.reversal_count ?? 0) > 0 && (
          <Badge variant="secondary">反转 {card.reversal_count}</Badge>
        )}
        {card.conflict && <Tag tone="danger">简介冲突</Tag>}
      </div>

      {hookStats.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-(--color-muted)">钩子</span>
          {hookStats.map(([category, count]) => (
            <Badge key={category} variant="outline">
              {category} ×{count}
            </Badge>
          ))}
        </div>
      )}

      {net && (
        <div className="rounded-lg border border-(--color-border) px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-(--color-muted)">债/糖</span>
            <Tag tone={netMeta.tone}>{netMeta.label}</Tag>
            {net.public_witness && <Badge variant="outline">公开见证</Badge>}
          </div>
          <p className="mt-1 leading-relaxed break-words">{net.content || "—"}</p>
        </div>
      )}

      {beats.length > 0 && (
        <div className="space-y-1.5">
          {beats.map((beat, index) => {
            const hook =
              beat.hook_category ??
              (typeof beat.hook === "string" ? beat.hook : null);
            const reversed = reversalPositions.includes(beat.seq ?? -1);

            return (
              <div
                key={`${beat.seq ?? index}`}
                className="flex items-start gap-2 rounded-lg border border-(--color-border) px-2.5 py-2 text-xs"
              >
                <span className="shrink-0 font-mono text-(--color-muted)">
                  {beat.seq ?? index + 1}
                </span>
                <span className="shrink-0 tabular-nums text-(--color-muted)">
                  {formatSeconds(beat.t?.[0])}–{formatSeconds(beat.t?.[1])}s
                </span>
                <span className="min-w-0 flex-1 break-words">{beat.summary}</span>
                {hook && <Tag tone="warning" className="shrink-0">{hook}</Tag>}
                {reversed && (
                  <Tag tone="accent" className="shrink-0">
                    反转
                  </Tag>
                )}
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
