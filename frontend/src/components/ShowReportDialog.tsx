/** 拆解报告浮层：任务详情、人工终审与爆款库共用，查看报告时不离开当前上下文。 */

import { useShow } from "../api/reports";
import { errorMessage } from "../lib/format";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ReportMarkdown } from "./ReportMarkdown";
import { ErrorNotice, Spinner } from "./States";

interface ShowReportDialogProps {
  showId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title?: string;
}

export function ShowReportDialog({
  showId,
  open,
  onOpenChange,
  title = "拆解报告",
}: ShowReportDialogProps) {
  // 关闭时把 id 归零触发 useShow 的 enabled 判定，避免一挂载就预取所有报告
  const showQuery = useShow(open && showId > 0 ? showId : 0);
  const show = showQuery.data;
  const heading = show?.title.trim() || title;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="flex max-h-[80vh] flex-col sm:max-w-3xl"
        aria-describedby={undefined}
      >
        <DialogHeader className="shrink-0 pr-8">
          <DialogTitle className="text-[17px] leading-snug tracking-[-0.01em] break-words">
            {heading}
          </DialogTitle>
        </DialogHeader>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {showQuery.isPending ? (
            <div className="flex items-center justify-center gap-2 py-16 text-xs text-(--color-muted)">
              <Spinner size={18} />
              读取报告…
            </div>
          ) : showQuery.isError ? (
            <ErrorNotice
              message={errorMessage(showQuery.error)}
              onRetry={() => void showQuery.refetch()}
            />
          ) : show === undefined ? (
            <p className="text-sm text-(--color-muted)">报告内容为空</p>
          ) : show.report.trim() ? (
            <article className="report-prose report-prose-detail">
              {/* 切换报告时重新挂载，避免复用上一份报告的折叠状态 */}
              <ReportMarkdown key={show.id} markdown={show.report} />
            </article>
          ) : (
            <p className="text-sm text-(--color-muted)">报告内容为空</p>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
