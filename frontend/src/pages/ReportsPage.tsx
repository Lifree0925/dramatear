/** 报告页：待审核报告入库/删除，已入库报告查看，详情复用共用视图。 */

import { useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
import { Check, FileText, Library, Trash2 } from "lucide-react";
import {
  useApproveShow,
  useRejectShow,
  useShows,
  type ShowListItem,
} from "../api/reports";
import { ShowDetailView, ShowListCard } from "../components/ShowViews";
import { PageShell } from "../components/PageShell";
import { Tag } from "../components/Tag";
import { EmptyState, ErrorNotice, ListSkeleton, Spinner } from "../components/States";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { errorMessage, formatDateTime } from "../lib/format";

type ReportsTab = "pending" | "approved";

export default function ReportsPage() {
  const { showId } = useParams<{ showId: string }>();

  if (showId !== undefined) {
    const id = Number(showId);
    if (!Number.isInteger(id) || id <= 0) return <Navigate to="/reports" replace />;
    return <ShowDetailView showId={id} backTo="/reports" />;
  }

  return <ReportsList />;
}

function ReportsList() {
  const [searchParams, setSearchParams] = useSearchParams();
  const tab: ReportsTab =
    searchParams.get("tab") === "approved" ? "approved" : "pending";
  const setTab = (value: string) => {
    setSearchParams(value === "approved" ? { tab: "approved" } : {}, {
      replace: true,
    });
  };
  const showsQuery = useShows("", tab);
  const shows = showsQuery.data ?? [];

  const description =
    shows.length === 0
      ? undefined
      : tab === "pending"
        ? `${shows.length} 份待审核报告`
        : `${shows.length} 份已入库报告`;

  return (
    <PageShell title="报告" description={description}>
      <div className="mb-5">
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList variant="line">
            <TabsTrigger value="pending">待审核</TabsTrigger>
            <TabsTrigger value="approved">已入库</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {showsQuery.isPending ? (
        <ListSkeleton rows={3} />
      ) : showsQuery.isError ? (
        <ErrorNotice
          message={errorMessage(showsQuery.error)}
          onRetry={() => void showsQuery.refetch()}
        />
      ) : shows.length === 0 ? (
        tab === "pending" ? (
          <EmptyState
            icon={FileText}
            title="暂无待审核报告"
            action={
              <Button variant="outline" asChild>
                <Link to="/">去工作台拆解</Link>
              </Button>
            }
          />
        ) : (
          <EmptyState icon={Library} title="暂无已入库报告" />
        )
      ) : (
        <div className="space-y-4">
          {shows.map((show) =>
            tab === "pending" ? (
              <PendingShowRow key={show.id} show={show} />
            ) : (
              <ShowListCard key={show.id} show={show} to={`/reports/${show.id}`} />
            ),
          )}
        </div>
      )}
    </PageShell>
  );
}

function PendingShowRow({ show }: { show: ShowListItem }) {
  const approve = useApproveShow();
  const reject = useRejectShow();
  const [rejectOpen, setRejectOpen] = useState(false);
  const busy = approve.isPending || reject.isPending;

  const openRejectDialog = () => {
    reject.reset();
    setRejectOpen(true);
  };

  const confirmReject = () => {
    reject.mutate(show.id, { onSuccess: () => setRejectOpen(false) });
  };

  return (
    <Card className="gap-3 p-4">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <Link
            to={`/reports/${show.id}`}
            className="block truncate text-sm font-medium hover:underline"
          >
            {show.title}
          </Link>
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
        </div>

        <span className="shrink-0 text-xs text-(--color-muted)">
          {formatDateTime(show.created_at)}
        </span>

        <div className="flex shrink-0 items-center gap-2">
          <Button
            type="button"
            size="sm"
            onClick={() => approve.mutate(show.id)}
            disabled={busy}
            className="bg-emerald-600 text-white hover:bg-emerald-700 focus-visible:ring-emerald-600/20"
          >
            {approve.isPending ? <Spinner /> : <Check />}
            入库
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={openRejectDialog}
            disabled={busy}
            className="border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700"
          >
            <Trash2 />
            删除
          </Button>
        </div>
      </div>

      {approve.isError && <ErrorNotice message={errorMessage(approve.error)} />}

      <Dialog
        open={rejectOpen}
        onOpenChange={(open) => {
          if (!reject.isPending) setRejectOpen(open);
        }}
      >
        <DialogContent showCloseButton={!reject.isPending}>
          <DialogHeader>
            <DialogTitle>删除待审核报告？</DialogTitle>
            <DialogDescription>
              {`《${show.title}》删除后不可恢复。`}
            </DialogDescription>
          </DialogHeader>
          {reject.isError && <ErrorNotice message={errorMessage(reject.error)} />}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setRejectOpen(false)}
              disabled={reject.isPending}
            >
              保留报告
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={confirmReject}
              disabled={reject.isPending}
              className="bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-600/20"
            >
              {reject.isPending ? <Spinner /> : <Trash2 />}
              确认删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
