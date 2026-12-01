/** 爆款库页：展示已入库（approved）报告，详情复用报告视图，支持硬删除。 */

import { useEffect, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { Library, Search, SearchX, Trash2, X } from "lucide-react";
import { useRejectShow, useShows, type ShowListItem } from "../api/reports";
import { ShowDetailView, ShowListCard } from "../components/ShowViews";
import { PageShell } from "../components/PageShell";
import { EmptyState, ErrorNotice, ListSkeleton, Spinner } from "../components/States";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { errorMessage } from "../lib/format";

const DANGER_OUTLINE =
  "border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700";

export default function LibraryPage() {
  const { showId } = useParams<{ showId: string }>();

  if (showId !== undefined) {
    const id = Number(showId);
    if (!Number.isInteger(id) || id <= 0) return <Navigate to="/library" replace />;
    return <ShowDetailView showId={id} backTo="/library" />;
  }

  return <LibraryList />;
}

function LibraryList() {
  const [input, setInput] = useState("");
  const [keyword, setKeyword] = useState("");
  // 显式声明 approved：审核操作只发生在报告页，这里保持只读
  const showsQuery = useShows(keyword, "approved");
  const shows = showsQuery.data ?? [];

  useEffect(() => {
    const timer = window.setTimeout(() => setKeyword(input.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [input]);

  return (
    <PageShell
      title="爆款库"
      description={shows.length > 0 ? `${shows.length} 份报告` : undefined}
    >
      <div className="space-y-4">
        <div className="relative">
          <Search
            size={16}
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-(--color-muted)"
          />
          <Input
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="搜索标题或关键词"
            aria-label="搜索爆款库"
            autoComplete="off"
            spellCheck={false}
            className="h-9 pr-9 pl-9"
          />
          {input && (
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-xs"
                  onClick={() => setInput("")}
                  aria-label="清空搜索"
                  className="absolute top-1/2 right-1 -translate-y-1/2 text-(--color-muted) hover:text-(--color-text)"
                >
                  <X />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">清空搜索</TooltipContent>
            </Tooltip>
          )}
        </div>

        {showsQuery.isPending ? (
          <ListSkeleton rows={3} />
        ) : showsQuery.isError ? (
          <ErrorNotice
            message={errorMessage(showsQuery.error)}
            onRetry={() => void showsQuery.refetch()}
          />
        ) : shows.length === 0 ? (
          <EmptyState
            icon={keyword ? SearchX : Library}
            title={keyword ? "没有匹配结果" : "爆款库为空"}
            action={
              keyword ? (
                <Button variant="outline" onClick={() => setInput("")}>
                  清空搜索
                </Button>
              ) : (
                <Button variant="outline" asChild>
                  <Link to="/">去工作台拆解</Link>
                </Button>
              )
            }
          />
        ) : (
          <div className="space-y-4">
            {shows.map((show) => (
              <LibraryShowRow key={show.id} show={show} />
            ))}
          </div>
        )}
      </div>
    </PageShell>
  );
}

function LibraryShowRow({ show }: { show: ShowListItem }) {
  const remove = useRejectShow();
  const [deleteOpen, setDeleteOpen] = useState(false);

  return (
    <div className="flex items-center gap-2">
      <div className="min-w-0 flex-1">
        <ShowListCard show={show} to={`/library/${show.id}`} />
      </div>
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => {
          remove.reset();
          setDeleteOpen(true);
        }}
        disabled={remove.isPending}
        className={DANGER_OUTLINE}
      >
        {remove.isPending ? <Spinner /> : <Trash2 />}
        删除
      </Button>

      <Dialog
        open={deleteOpen}
        onOpenChange={(open) => {
          if (!remove.isPending) setDeleteOpen(open);
        }}
      >
        <DialogContent showCloseButton={!remove.isPending}>
          <DialogHeader>
            <DialogTitle>删除报告？</DialogTitle>
            <DialogDescription>
              {`《${show.title}》删除后不可恢复。`}
            </DialogDescription>
          </DialogHeader>
          {remove.isError && <ErrorNotice message={errorMessage(remove.error)} />}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setDeleteOpen(false)}
              disabled={remove.isPending}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() =>
                remove.mutate(show.id, { onSuccess: () => setDeleteOpen(false) })
              }
              disabled={remove.isPending}
              className="bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-600/20"
            >
              {remove.isPending ? <Spinner /> : <Trash2 />}
              确认删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
