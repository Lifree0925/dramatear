/** 任务中心：任务阶段、进度、重试/取消，以及归档与记录删除。 */

import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Archive, FileText, ListChecks, RotateCw, Trash2, X } from "lucide-react";
import {
  isActiveTask,
  useArchiveTask,
  useCancelTask,
  useDeleteTask,
  useRetryTask,
  useTasks,
  type Task,
  type TaskStage,
} from "../api/tasks";
import { PageShell } from "../components/PageShell";
import { Tag, type TagTone } from "../components/Tag";
import { EmptyState, ErrorNotice, ListSkeleton, Spinner } from "../components/States";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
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

type TaskTab = "active" | "archived";

const ACTIVE_META: { tone: TagTone; bar: string } = {
  tone: "info",
  bar: "bg-sky-500",
};

const TERMINAL_META: Record<
  Extract<TaskStage, "done" | "failed" | "canceled">,
  { tone: TagTone; bar: string }
> = {
  done: { tone: "success", bar: "bg-emerald-500" },
  failed: { tone: "danger", bar: "bg-red-500" },
  canceled: { tone: "neutral", bar: "bg-neutral-400" },
};

const DANGER_OUTLINE =
  "border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700";

function stageMeta(stage: TaskStage) {
  if (stage === "done" || stage === "failed" || stage === "canceled") {
    return TERMINAL_META[stage];
  }
  return ACTIVE_META;
}

export default function TasksPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  // tab 写入 URL，刷新或直接打开归档列表时不会跳回默认态
  const tab: TaskTab = searchParams.get("tab") === "archived" ? "archived" : "active";
  const setTab = (value: string) => {
    setSearchParams(value === "archived" ? { tab: "archived" } : {}, { replace: true });
  };
  const archivedView = tab === "archived";
  const tasksQuery = useTasks(archivedView);
  // 新任务排在前面；id 单调递增，比由字符串时间兜底排序更稳
  const tasks = [...(tasksQuery.data ?? [])].sort((a, b) => b.id - a.id);
  const activeCount = tasks.filter(isActiveTask).length;

  const description =
    tasks.length === 0
      ? undefined
      : archivedView
        ? `${tasks.length} 个已归档任务`
        : `${activeCount} 个进行中 · 共 ${tasks.length} 个任务`;

  return (
    <PageShell title="任务中心" description={description}>
      <div className="mb-5">
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList variant="line">
            <TabsTrigger value="active">进行中 / 全部</TabsTrigger>
            <TabsTrigger value="archived">已归档</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      {tasksQuery.isPending ? (
        <ListSkeleton rows={3} />
      ) : tasksQuery.isError ? (
        <ErrorNotice
          message={errorMessage(tasksQuery.error)}
          onRetry={() => void tasksQuery.refetch()}
        />
      ) : tasks.length === 0 ? (
        archivedView ? (
          <EmptyState icon={Archive} title="暂无归档任务" />
        ) : (
          <EmptyState
            icon={ListChecks}
            title="暂无拆解任务"
            action={
              <Button variant="outline" asChild>
                <Link to="/">去工作台</Link>
              </Button>
            }
          />
        )
      ) : (
        <div className="space-y-4">
          {tasks.map((task) => (
            <TaskRow key={task.id} task={task} archivedView={archivedView} />
          ))}
        </div>
      )}
    </PageShell>
  );
}

function TaskRow({ task, archivedView }: { task: Task; archivedView: boolean }) {
  const retry = useRetryTask();
  const cancel = useCancelTask();
  const archive = useArchiveTask();
  const remove = useDeleteTask();
  const [cancelOpen, setCancelOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);

  const meta = stageMeta(task.stage);
  const active = isActiveTask(task);
  const percent = Number.isFinite(task.progress)
    ? Math.min(100, Math.max(0, Math.round(task.progress)))
    : 0;
  const actionError = retry.error ?? cancel.error ?? archive.error;
  const errorText = actionError ? errorMessage(actionError) : task.error;

  const openCancelDialog = () => {
    cancel.reset();
    setCancelOpen(true);
  };

  const confirmCancel = () => {
    cancel.mutate(task.id, { onSuccess: () => setCancelOpen(false) });
  };

  const openDeleteDialog = () => {
    remove.reset();
    setDeleteOpen(true);
  };

  const confirmDelete = () => {
    remove.mutate(task.id, { onSuccess: () => setDeleteOpen(false) });
  };

  return (
    <Card className="gap-3 p-4">
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-medium">{task.video_title}</h3>
          <div className="mt-2 flex items-center gap-2">
            <Tag tone={meta.tone}>{task.stage_label}</Tag>
            <span className="text-xs tabular-nums text-(--color-muted)">{percent}%</span>
            <span className="ml-auto shrink-0 text-xs whitespace-nowrap text-(--color-muted)">
              {formatDateTime(task.created_at)}
            </span>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {task.stage === "done" && (
            <Button variant="outline" size="sm" asChild>
              <Link to={task.show_id != null ? `/reports/${task.show_id}` : "/reports"}>
                <FileText />
                查看报告
              </Link>
            </Button>
          )}
          {!archivedView && (task.stage === "failed" || task.stage === "canceled") && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => retry.mutate(task.id)}
              disabled={retry.isPending}
            >
              {retry.isPending ? <Spinner /> : <RotateCw />}
              重试
            </Button>
          )}
          {!archivedView && active && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={openCancelDialog}
              disabled={cancel.isPending}
              className={DANGER_OUTLINE}
            >
              {cancel.isPending ? <Spinner /> : <X />}
              取消
            </Button>
          )}
          {!archivedView && task.stage === "done" && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => archive.mutate(task.id)}
              disabled={archive.isPending}
            >
              {archive.isPending ? <Spinner /> : <Archive />}
              归档
            </Button>
          )}
          {!archivedView && (task.stage === "failed" || task.stage === "canceled") && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={openDeleteDialog}
              disabled={remove.isPending}
              className={DANGER_OUTLINE}
            >
              {remove.isPending ? <Spinner /> : <Trash2 />}
              删除
            </Button>
          )}
          {archivedView && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={openDeleteDialog}
              disabled={remove.isPending}
              className={DANGER_OUTLINE}
            >
              {remove.isPending ? <Spinner /> : <Trash2 />}
              删除
            </Button>
          )}
        </div>
      </div>

      <Progress
        value={percent}
        className="h-1.5 bg-(--color-panel2)"
        indicatorClassName={meta.bar}
      />

      {errorText && <ErrorNotice message={errorText} />}

      <Dialog
        open={cancelOpen}
        onOpenChange={(open) => {
          // 请求进行中不允许关闭，避免用户在结果未定时误以为任务已取消
          if (!cancel.isPending) setCancelOpen(open);
        }}
      >
        <DialogContent showCloseButton={!cancel.isPending}>
          <DialogHeader>
            <DialogTitle>取消拆解任务？</DialogTitle>
            <DialogDescription>
              《{task.video_title}》将停止处理，已完成的进度不会保留。
            </DialogDescription>
          </DialogHeader>
          {cancel.isError && <ErrorNotice message={errorMessage(cancel.error)} />}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setCancelOpen(false)}
              disabled={cancel.isPending}
            >
              保留任务
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={confirmCancel}
              disabled={cancel.isPending}
              className="bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-600/20"
            >
              {cancel.isPending ? <Spinner /> : <X />}
              确认取消
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={deleteOpen}
        onOpenChange={(open) => {
          if (!remove.isPending) setDeleteOpen(open);
        }}
      >
        <DialogContent showCloseButton={!remove.isPending}>
          <DialogHeader>
            <DialogTitle>删除任务记录？</DialogTitle>
            <DialogDescription>
              {`《${task.video_title}》${
                archivedView
                  ? "删除后不可恢复，已生成的报告不受影响。"
                  : "删除后不可恢复。"
              }`}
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
              保留记录
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={confirmDelete}
              disabled={remove.isPending}
              className="bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-600/20"
            >
              {remove.isPending ? <Spinner /> : <Trash2 />}
              确认删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
