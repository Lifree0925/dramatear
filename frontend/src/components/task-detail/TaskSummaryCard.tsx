/** 任务详情顶部概览：阶段、进度、错误与报告入口。 */

import { FileText } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import type { TaskDetail } from "../../api/artifacts";
import type { TaskStage } from "../../api/tasks";
import { Tag, type TagTone } from "../Tag";
import { ErrorNotice } from "../States";

const ACTIVE_META: { tone: TagTone; bar: string } = {
  tone: "info",
  bar: "bg-(--color-info)",
};

const STAGE_META: Partial<Record<TaskStage, { tone: TagTone; bar: string }>> = {
  awaiting_report_review: { tone: "warning", bar: "bg-(--color-warning)" },
  awaiting_review: { tone: "warning", bar: "bg-(--color-warning)" },
  done: { tone: "success", bar: "bg-(--color-success)" },
  failed: { tone: "danger", bar: "bg-(--color-danger)" },
  canceled: { tone: "neutral", bar: "bg-(--color-border-strong)" },
};

function stageMeta(stage: TaskStage) {
  return STAGE_META[stage] ?? ACTIVE_META;
}

export function TaskSummaryCard({ detail }: { detail: TaskDetail }) {
  const meta = stageMeta(detail.stage);
  const percent = Number.isFinite(detail.progress)
    ? Math.min(100, Math.max(0, Math.round(detail.progress)))
    : 0;
  const progressText = detail.progress_detail?.message || detail.stage_label;

  return (
    <Card className="gap-4 p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="min-w-0 flex-1 truncate text-[17px] font-semibold tracking-[-0.01em]">
          {detail.video_title || "未命名视频"}
        </h2>
        <Tag tone={meta.tone}>{detail.stage_label}</Tag>
        {detail.archived && <Badge variant="outline">已归档</Badge>}
        {detail.stage === "awaiting_report_review" && (
          <Button size="sm" asChild>
            <Link to={`/tasks/${detail.id}/review`}>审核卡片</Link>
          </Button>
        )}
        {detail.stage === "done" && detail.show_id != null && (
          <Button variant="outline" size="sm" asChild>
            <Link to={`/reports/${detail.show_id}`}>
              <FileText />
              查看报告
            </Link>
          </Button>
        )}
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-3">
          <span
            className="min-w-0 truncate text-[11px] text-(--color-muted)"
            title={progressText}
          >
            {progressText}
          </span>
          <span className="shrink-0 text-[13px] font-semibold tabular-nums">
            {percent}%
          </span>
        </div>
        <Progress
          value={percent}
          className="h-1.5 bg-(--color-panel2)"
          indicatorClassName={meta.bar}
        />
      </div>

      {detail.error && <ErrorNotice message={detail.error} />}
    </Card>
  );
}
