/** 报告与爆款库共用视图：列表卡片、详情信息行与 markdown 正文。 */

import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useShow, type ShowListItem } from "../api/reports";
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

export function ShowListCard({ show, to }: { show: ShowListItem; to: string }) {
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
          <div className="shrink-0 text-right text-xs text-(--color-muted)">
            {show.account && <div className="max-w-32 truncate">{show.account}</div>}
            <div className="whitespace-nowrap">{formatDateTime(show.created_at)}</div>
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

export function ShowDetailView({ showId, backTo }: { showId: number; backTo: string }) {
  const showQuery = useShow(showId);

  return (
    <PageShell title="拆解报告" leading={<BackButton to={backTo} />}>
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
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  components={{
                    // 宽表格在窄窗口内横向滚动，避免撑破报告卡片
                    table: ({ children }) => (
                      <div className="my-3 overflow-x-auto">
                        <table>{children}</table>
                      </div>
                    ),
                  }}
                >
                  {showQuery.data.report}
                </ReactMarkdown>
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
