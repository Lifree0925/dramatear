import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Pencil,
  Plus,
  RotateCw,
  Scissors,
  Sparkles,
  Trash2,
  UserMinus,
  WandSparkles,
} from "lucide-react";
import { PageShell } from "../components/PageShell";
import { ProjectStatusTag, VideoStatusTag } from "../components/ProjectStatus";
import { DetailSkeleton, EmptyState, ErrorNotice, Spinner } from "../components/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { isActiveTask, useCreateTask, useTasks, type Task } from "../api/tasks";
import { usePreprocess } from "../api/videos";
import {
  PROJECT_CAPACITY,
  projectKeys,
  useAddVideoToProject,
  useCreateProjectTask,
  useDeleteProject,
  useProject,
  useRenameProject,
  useUnassignedVideos,
  useUpdateVideoEpNo,
  type ProjectVideo,
} from "../api/projects";
import { errorMessage, formatDateTime } from "../lib/format";
import { formatDuration, latestTaskFor } from "../lib/media";

export default function ProjectPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const projectId = Number(id);
  const validId = Number.isInteger(projectId) && projectId > 0;
  const projectQuery = useProject(projectId, validId);
  const project = projectQuery.data;
  const tasksQuery = useTasks();
  const unassigned = useUnassignedVideos();
  const renameProject = useRenameProject(projectId);
  const deleteProject = useDeleteProject(projectId);
  const addVideo = useAddVideoToProject();
  const moveEpisodes = useUpdateVideoEpNo();
  const createProjectTask = useCreateProjectTask(projectId);

  const [renameOpen, setRenameOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);

  const tasks = tasksQuery.data ?? [];
  const videos = useMemo(
    () =>
      [...(project?.videos ?? [])].sort(
        (a, b) =>
          (a.ep_no ?? Number.MAX_SAFE_INTEGER) -
          (b.ep_no ?? Number.MAX_SAFE_INTEGER),
      ),
    [project?.videos],
  );

  const refreshProject = () => {
    // 项目详情聚合了集状态，单集操作后一并失效，避免等轮询才更新
    void queryClient.invalidateQueries({ queryKey: projectKeys.list });
  };

  const openRename = () => {
    renameProject.reset();
    setTitle(project?.title ?? "");
    setRenameOpen(true);
  };

  const openAdd = () => {
    addVideo.reset();
    setAddOpen(true);
  };

  const handleRename = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = title.trim();
    if (!value || value === project?.title || renameProject.isPending) return;
    renameProject.mutate(value, { onSuccess: () => setRenameOpen(false) });
  };

  const handleDelete = () => {
    deleteProject.mutate(undefined, {
      onSuccess: () => {
        setDeleteOpen(false);
        navigate("/");
      },
    });
  };

  const handleAdd = (videoId: number) => {
    addVideo.mutate(
      { projectId, videoId },
      {
        onSuccess: () => {
          setAddOpen(false);
          refreshProject();
        },
      },
    );
  };

  const moveVideo = (index: number, direction: -1 | 1) => {
    const current = videos[index];
    const target = videos[index + direction];
    if (!current || !target || current.ep_no == null || target.ep_no == null) {
      return;
    }
    // 集号在项目内唯一，直接交换会撞唯一校验；先清空当前集号腾出位置再补号
    moveEpisodes.mutate([
      { videoId: current.id, epNo: null },
      { videoId: target.id, epNo: current.ep_no },
      { videoId: current.id, epNo: target.ep_no },
    ]);
  };

  return (
    <PageShell
      title={project?.title ?? "项目"}
      leading={
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          asChild
          aria-label="返回工作台"
        >
          <Link to="/">
            <ArrowLeft />
          </Link>
        </Button>
      }
      description={
        project ? (
          <span className="flex flex-wrap items-center gap-2">
            <ProjectStatusTag status={project.status} />
            <span>
              {videos.length}/{PROJECT_CAPACITY} 集
            </span>
            <span>{formatDateTime(project.created_at)}</span>
          </span>
        ) : undefined
      }
      actions={
        <>
          <Button
            type="button"
            variant="outline"
            disabled={!project || project.videos.length === 0 || createProjectTask.isPending}
            title={project && project.videos.length === 0 ? "请先添加集" : undefined}
            onClick={() =>
              createProjectTask.mutate(undefined, {
                onSuccess: () => navigate("/tasks"),
              })
            }
          >
            <WandSparkles />
            {createProjectTask.isPending ? "提交中…" : "整剧拆解"}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={openRename}
            disabled={!project}
            aria-label="重命名项目"
            title="重命名项目"
          >
            <Pencil />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={() => {
              deleteProject.reset();
              setDeleteOpen(true);
            }}
            disabled={!project}
            aria-label="删除项目"
            title="删除项目"
            className="text-red-600 hover:bg-red-50 hover:text-red-700"
          >
            <Trash2 />
          </Button>
        </>
      }
    >
      {!validId ? (
        <div className="space-y-4">
          <ErrorNotice message="项目不存在" />
          <Button type="button" variant="outline" size="sm" asChild>
            <Link to="/">
              <ArrowLeft />
              返回工作台
            </Link>
          </Button>
        </div>
      ) : projectQuery.isPending ? (
        <DetailSkeleton />
      ) : projectQuery.isError ? (
        <div className="space-y-4">
          <ErrorNotice
            message={errorMessage(projectQuery.error)}
            onRetry={() => void projectQuery.refetch()}
          />
          <Button type="button" variant="outline" size="sm" asChild>
            <Link to="/">
              <ArrowLeft />
              返回工作台
            </Link>
          </Button>
        </div>
      ) : project ? (
        <section className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-medium">集列表</h2>
            <Badge variant="secondary" className="text-(--color-muted)">
              {videos.length}/{PROJECT_CAPACITY}
            </Badge>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="ml-auto"
              onClick={openAdd}
              disabled={videos.length >= PROJECT_CAPACITY}
              title={
                videos.length >= PROJECT_CAPACITY ? "已满 10 集" : undefined
              }
            >
              <Plus />
              添加集
            </Button>
          </div>

          {moveEpisodes.error && (
            <ErrorNotice message={errorMessage(moveEpisodes.error)} />
          )}

          {videos.length === 0 ? (
            <EmptyState
              icon={Clapperboard}
              title="还没有集"
              action={
                <Button
                  type="button"
                  variant="outline"
                  onClick={openAdd}
                >
                  <Plus />
                  添加集
                </Button>
              }
            />
          ) : (
            <div className="space-y-3">
              {videos.map((video, index) => (
                <EpisodeRow
                  key={video.id}
                  video={video}
                  index={index}
                  total={videos.length}
                  tasks={tasks}
                  moving={moveEpisodes.isPending}
                  onMove={(direction) => moveVideo(index, direction)}
                  onChanged={refreshProject}
                />
              ))}
            </div>
          )}
        </section>
      ) : null}

      <Dialog
        open={renameOpen}
        onOpenChange={(open) => {
          if (!renameProject.isPending) setRenameOpen(open);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>重命名项目</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleRename} className="space-y-4">
            <Input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="项目名称"
              aria-label="项目名称"
              autoFocus
              maxLength={100}
              disabled={renameProject.isPending}
            />
            {renameProject.error && (
              <ErrorNotice message={errorMessage(renameProject.error)} />
            )}
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setRenameOpen(false)}
                disabled={renameProject.isPending}
              >
                取消
              </Button>
              <Button
                type="submit"
                disabled={
                  !title.trim() ||
                  title.trim() === project?.title ||
                  renameProject.isPending
                }
              >
                {renameProject.isPending ? <Spinner /> : <Pencil />}
                保存
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog
        open={deleteOpen}
        onOpenChange={(open) => {
          if (!deleteProject.isPending) setDeleteOpen(open);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>删除项目？</DialogTitle>
            <DialogDescription>
              《{project?.title}》将被删除，此操作无法撤销。
            </DialogDescription>
          </DialogHeader>
          {deleteProject.error && (
            <ErrorNotice message={errorMessage(deleteProject.error)} />
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setDeleteOpen(false)}
              disabled={deleteProject.isPending}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={handleDelete}
              disabled={deleteProject.isPending}
              className="bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-600/20"
            >
              {deleteProject.isPending ? <Spinner /> : <Trash2 />}
              删除项目
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={addOpen}
        onOpenChange={(open) => {
          if (!addVideo.isPending) setAddOpen(open);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>添加集</DialogTitle>
            <DialogDescription>
              {unassigned.isPending
                ? "加载中"
                : `${unassigned.videos.length} 个未归属视频`}
            </DialogDescription>
          </DialogHeader>

          {unassigned.isPending ? (
            <p className="flex items-center gap-2 text-xs text-(--color-muted)">
              <Spinner />
              加载中
            </p>
          ) : unassigned.error ? (
            <ErrorNotice
              message={errorMessage(unassigned.error)}
              onRetry={unassigned.refetch}
            />
          ) : unassigned.videos.length === 0 ? (
            <p className="text-sm text-(--color-muted)">没有未归属的视频</p>
          ) : (
            <div className="-mx-1 max-h-80 space-y-1 overflow-y-auto">
              {unassigned.videos.map((video) => {
                const adding =
                  addVideo.isPending &&
                  addVideo.variables?.videoId === video.id;
                return (
                  <div
                    key={video.id}
                    className="flex items-center gap-3 rounded-lg px-3 py-2 hover:bg-(--color-panel2)"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm" title={video.title}>
                        {video.title}
                      </p>
                      <div className="mt-1 flex items-center gap-2 text-xs text-(--color-muted)">
                        <VideoStatusTag status={video.status} />
                        <span>{formatDuration(video.duration_s)}</span>
                      </div>
                    </div>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => handleAdd(video.id)}
                      disabled={addVideo.isPending}
                    >
                      {adding ? <Spinner /> : <Plus />}
                      {adding ? "添加中" : "添加"}
                    </Button>
                  </div>
                );
              })}
            </div>
          )}

          {addVideo.error && (
            <ErrorNotice message={errorMessage(addVideo.error)} />
          )}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setAddOpen(false)}
              disabled={addVideo.isPending}
            >
              取消
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </PageShell>
  );
}

function EpisodeRow({
  video,
  index,
  total,
  tasks,
  moving,
  onMove,
  onChanged,
}: {
  video: ProjectVideo;
  index: number;
  total: number;
  tasks: Task[];
  moving: boolean;
  onMove: (direction: -1 | 1) => void;
  onChanged: () => void;
}) {
  const {
    mutate: runPreprocess,
    isPending: isProcessing,
    error: preprocessError,
  } = usePreprocess(video.id);
  const {
    mutate: createTask,
    isPending: isCreatingTask,
    error: createTaskError,
  } = useCreateTask(video.id);
  const latestTask = latestTaskFor(tasks, video.id);
  const taskActive = latestTask !== null && isActiveTask(latestTask);
  const isFailed = video.status === "failed";
  const canMove = video.ep_no != null;

  return (
    <Card className="gap-0 p-0">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <Badge
          variant="secondary"
          className="h-7 min-w-14 justify-center rounded-md px-2 font-mono text-xs"
        >
          {video.ep_no == null ? "未编号" : `EP${video.ep_no}`}
        </Badge>

        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={video.title}>
            {video.title}
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-(--color-muted)">
            <VideoStatusTag status={video.status} />
            <span>{formatDuration(video.duration_s)}</span>
            {latestTask?.stage === "done" && (
              <Link
                to="/reports"
                className="inline-flex items-center gap-1 text-emerald-700 hover:underline"
              >
                <CheckCircle2 size={12} />
                拆解完成 · 查看报告
              </Link>
            )}
            {taskActive && latestTask && (
              <span className="text-sky-700">{latestTask.stage_label}</span>
            )}
            {latestTask?.stage === "canceled" && <span>任务已取消</span>}
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1">
          {video.status === "preprocessed" && (
            <Button
              type="button"
              size="sm"
              onClick={() => createTask()}
              disabled={isCreatingTask || taskActive}
            >
              {isCreatingTask || taskActive ? <Spinner /> : <Sparkles />}
              {isCreatingTask || taskActive ? "拆解中" : "拆解"}
            </Button>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              runPreprocess({ force: isFailed }, { onSuccess: onChanged })
            }
            disabled={isProcessing}
          >
            {isProcessing ? <Spinner /> : isFailed ? <RotateCw /> : <Scissors />}
            {isProcessing ? "处理中…" : isFailed ? "重试" : "预处理"}
          </Button>

          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={() => onMove(-1)}
            disabled={index === 0 || !canMove || moving}
            aria-label="上移"
            title="上移"
          >
            <ChevronUp />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={() => onMove(1)}
            disabled={index === total - 1 || !canMove || moving}
            aria-label="下移"
            title="下移"
          >
            <ChevronDown />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled
            title="移出功能待集成"
            className="text-red-600 hover:bg-red-50 hover:text-red-700"
          >
            <UserMinus />
            移出
          </Button>
        </div>
      </div>

      {(preprocessError || createTaskError || latestTask?.stage === "failed") && (
        <div className="space-y-2 px-4 pb-3">
          {latestTask?.stage === "failed" && (
            <ErrorNotice
              message={latestTask.error ?? "拆解任务失败"}
              action={
                <Button
                  variant="link"
                  size="xs"
                  asChild
                  className="h-auto shrink-0 px-0 text-red-700 hover:text-red-800"
                >
                  <Link to="/tasks">任务中心</Link>
                </Button>
              }
            />
          )}
          {preprocessError && (
            <ErrorNotice message={errorMessage(preprocessError)} />
          )}
          {createTaskError && (
            <ErrorNotice
              message={errorMessage(createTaskError)}
              action={
                <Button
                  variant="link"
                  size="xs"
                  asChild
                  className="h-auto shrink-0 px-0 text-red-700 hover:text-red-800"
                >
                  <Link to="/tasks">任务中心</Link>
                </Button>
              }
            />
          )}
        </div>
      )}
    </Card>
  );
}
