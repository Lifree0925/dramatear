/** 锚点确认暂停态：展示待确认角色，并提供继续/取消操作。 */

import { Play, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import type { TaskDetail } from "../../api/artifacts";
import { useCancelTask, useContinueTask } from "../../api/tasks";
import { mediaUrl } from "../../lib/media";
import { errorMessage } from "../../lib/format";
import { ErrorNotice, Spinner } from "../States";

export function AwaitingReviewCard({ detail }: { detail: TaskDetail }) {
  const continueTask = useContinueTask();
  const cancelTask = useCancelTask();
  const anchors = detail.progress_detail?.anchors ?? [];
  const pending = continueTask.isPending || cancelTask.isPending;
  const actionError = continueTask.error ?? cancelTask.error;

  return (
    <Card className="gap-3 border border-(--color-warning-border) bg-(--color-warning-soft)/60 p-4 ring-(--color-warning-border)">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold text-(--color-warning)">锚点确认</h2>
        {detail.progress_detail?.message && (
          <span className="text-xs text-(--color-warning)">
            {detail.progress_detail.message}
          </span>
        )}
        <div className="ml-auto flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => cancelTask.mutate(detail.id)}
            disabled={pending}
            className="border-(--color-danger-border) text-(--color-danger) hover:bg-(--color-danger-soft) hover:text-(--color-danger)"
          >
            {cancelTask.isPending ? <Spinner /> : <X />}
            取消任务
          </Button>
          <Button
            type="button"
            size="sm"
            onClick={() => continueTask.mutate(detail.id)}
            disabled={pending}
          >
            {continueTask.isPending ? <Spinner /> : <Play />}
            继续拆解
          </Button>
        </div>
      </div>

      {actionError && <ErrorNotice message={errorMessage(actionError)} />}

      {anchors.length > 0 && (
        <div className="grid gap-2 sm:grid-cols-2">
          {anchors.map((anchor, index) => {
            const frameVideoId = anchor.video_id ?? detail.video_id;
            return (
              <div
                key={`${anchor.char_key}-${index}`}
                className="flex items-start gap-3 rounded-lg border border-(--color-warning-border) bg-(--color-surface) p-2.5"
              >
                <div className="min-w-0 flex-1">
                  <Badge
                    variant="outline"
                    className="border-(--color-warning-border) bg-(--color-warning-soft) text-(--color-warning)"
                  >
                    {anchor.char_key}
                  </Badge>
                  <p className="mt-1.5 text-xs leading-relaxed break-words text-(--color-muted)">
                    {anchor.desc}
                  </p>
                </div>
                {anchor.ref_frame && frameVideoId != null && (
                  <img
                    src={mediaUrl(
                      `/videos/${frameVideoId}/frames/${anchor.ref_frame}`,
                    )}
                    alt={anchor.char_key}
                    title={anchor.ref_frame}
                    width={80}
                    height={80}
                    className="size-20 shrink-0 rounded-md object-cover"
                    onError={(event) => {
                      event.currentTarget.style.display = "none";
                    }}
                  />
                )}
              </div>
            );
          })}
        </div>
      )}
    </Card>
  );
}
