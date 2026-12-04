/** 报告与爆款库共用视图：列表卡片、详情信息行与 markdown 正文。 */

import type { ReactNode } from "react";
import { Link, Navigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { ApiError } from "../api/client";
import { useShow, type ShowListItem } from "../api/reports";
import { ReportMarkdown } from "./ReportMarkdown";
import { Tag } from "./Tag";
import { PageShell } from "./PageShell";
import { DetailSkeleton, ErrorNotice } from "./States";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { errorMessage, formatDateTime } from "../lib/format";

export function ShowListCard({
  show,
  to,
  actions,
}: {
  show: ShowListItem;
  to: string;
  actions?: ReactNode;
}) {
  const hasTags =
    show.partial || show.hook_categories.length > 0 || show.engines.length > 0;

  return (
    <Link
      to={to}
      className="block rounded-xl focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      <Card className="min-h-20 justify-center gap-0 p-4 transition-colors hover:bg-(--color-panel) hover:ring-foreground/20">
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-sm font-medium">{show.title}</h3>
            {hasTags && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5">
                {show.partial && <Tag tone="warning">单集样本</Tag>}
                {show.hook_categories.map((category) => (
                  <Tag key={`hook-${category}`} tone="info">
                    {category}
                  </Tag>
                ))}
                {show.engines.map((engine) => (
                  <Tag key={`engine-${engine}`} tone="accent">
                    {engine}
                  </Tag>
                ))}
              </div>
            )}
          </div>
          <div className="flex shrink-0 items-start gap-1">
            <div className="text-right text-xs text-(--color-muted)">
              {show.account && <div className="max-w-32 truncate">{show.account}</div>}
              <div className="whitespace-nowrap">{formatDateTime(show.created_at)}</div>
            </div>
            {actions && (
              // 操作区在整卡 Link 内，拦截点击避免触发详情跳转
              <div
                className="shrink-0"
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                }}
              >
                {actions}
              </div>
            )}
          </div>
        </div>
      </Card>
    </Link>
  );
}

function BackButton({ to }: { to: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon" asChild aria-label="返回列表">
          <Link to={to}>
            <ArrowLeft />
          </Link>
        </Button>
      </TooltipTrigger>
      <TooltipContent side="bottom">返回列表</TooltipContent>
    </Tooltip>
  );
}

export function ShowDetailView({ showId, backTo, preferTaskBack = false }: { showId: number; backTo: string; preferTaskBack?: boolean }) {
  const showQuery = useShow(showId);
  const error = showQuery.error;
  if (error instanceof ApiError && error.status === 409 && error.detail &&
    typeof error.detail === "object" && "task_id" in error.detail &&
    typeof error.detail.task_id === "number" && Number.isInteger(error.detail.task_id) &&
    error.detail.task_id > 0
  ) {
    return <Navigate to={`/tasks/${error.detail.task_id}/review`} replace />;
  }

  const show = showQuery.data;
  const reportBack = show?.project_id != null ? `/projects/${show.project_id}?view=reports`
    : show?.video_id != null ? `/videos/${show.video_id}?view=reports` : backTo;
  return (
    <PageShell title="拆解报告" leading={<BackButton to={preferTaskBack ? reportBack : backTo} />}>
      {showQuery.isPending ? (
        <DetailSkeleton />
      ) : showQuery.isError ? (
        <ErrorNotice
          message={errorMessage(showQuery.error)}
          onRetry={() => void showQuery.refetch()}
        />
      ) : (
        <>
          <div className="mb-5 min-w-0">
            <h2 className="text-xl font-semibold tracking-tight break-words">
              {showQuery.data.title}
            </h2>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-(--color-muted)">
              {showQuery.data.account && (
                <span className="max-w-56 truncate">{showQuery.data.account}</span>
              )}
              {showQuery.data.account && <span aria-hidden="true">·</span>}
              <span>{formatDateTime(showQuery.data.created_at)}</span>
              {showQuery.data.partial && <Tag tone="warning">单集样本</Tag>}
            </div>
          </div>


          <Card className="gap-0 p-6">
            <article className="report-prose">
              {showQuery.data.report.trim() ? (
                // 切换报告时重新挂载，避免复用上一份报告的折叠状态
                <ReportMarkdown
                  key={showQuery.data.id}
                  markdown={showQuery.data.report}
                />
              ) : (
                <p className="text-sm text-(--color-muted)">报告内容为空</p>
              )}
            </article>
          </Card>
        </>
      )}
    </PageShell>
  );
}
