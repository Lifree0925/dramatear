import { useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  Clapperboard,
  Download,
  FolderKanban,
  FolderPlus,
  Plus,
  RotateCw,
  Scissors,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { PageShell } from "../components/PageShell";
import { CollapsibleSection } from "../components/CollapsibleSection";
import { ProjectStatusTag, VideoStatusTag } from "../components/ProjectStatus";
import { EmptyState, ErrorNotice, ListSkeleton, Spinner } from "../components/States";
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
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { isActiveTask, useCreateTask, useTasks, type Task } from "../api/tasks";
import {
  useDeleteVideo,
  useImport,
  useImportUpload,
  usePreprocess,
  type Video,
} from "../api/videos";
import {
  PROJECT_CAPACITY,
  useAddVideoToProject,
  useCreateProject,
  useProjects,
  useUnassignedVideos,
  type ProjectSummary,
} from "../api/projects";
import { errorMessage, formatDateTime } from "../lib/format";
import { formatDuration, latestTaskFor } from "../lib/media";

const DANGER_OUTLINE =
  "border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700";

export default function WorkbenchPage() {
  const navigate = useNavigate();
  const projectsQuery = useProjects();
  const unassigned = useUnassignedVideos();
  const tasksQuery = useTasks();
  const createProject = useCreateProject();
  const addVideoToProject = useAddVideoToProject();
  const importUrl = useImport();
  const importUpload = useImportUpload();

  const [createOpen, setCreateOpen] = useState(false);
  const [projectTitle, setProjectTitle] = useState("");
  const [importOpen, setImportOpen] = useState(false);
  const [url, setUrl] = useState("");
  const [addVideo, setAddVideo] = useState<Video | null>(null);
  const [unassignedOpen, setUnassignedOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const projects = projectsQuery.data ?? [];
  const tasks = tasksQuery.data ?? [];
  const activeTaskCount = tasks.filter(isActiveTask).length;
  const isImporting = importUrl.isPending || importUpload.isPending;
  const importError = importUrl.error ?? importUpload.error;
  const showEmpty =
    projectsQuery.isSuccess &&
    !unassigned.isPending &&
    unassigned.error == null &&
    projects.length === 0 &&
    unassigned.videos.length === 0;
  const description =
    projects.length > 0 || unassigned.videos.length > 0
      ? `${projects.length} 个项目 · ${unassigned.videos.length} 个未归属视频${
          activeTaskCount > 0 ? ` · ${activeTaskCount} 个任务进行中` : ""
        }`
      : undefined;

  const openCreate = () => {
    createProject.reset();
    setProjectTitle("");
    setCreateOpen(true);
  };

  const openImport = () => {
    importUrl.reset();
    importUpload.reset();
    setImportOpen(true);
  };

  const openAddToProject = (video: Video) => {
    addVideoToProject.reset();
    setAddVideo(video);
  };

  const handleCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const title = projectTitle.trim();
    if (!title || createProject.isPending) return;
    createProject.mutate(
      { title },
      {
        onSuccess: (project) => {
          setCreateOpen(false);
          setProjectTitle("");
          navigate(`/projects/${project.id}`);
        },
      },
    );
  };

  const handleUrlImport = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = url.trim();
    if (!value || isImporting) return;
    importUpload.reset();
    importUrl.mutate(
      { url: value },
      {
        onSuccess: () => {
          setUrl("");
          setImportOpen(false);
        },
      },
    );
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // 清空 value 才能让用户重新选择同一个文件
    event.target.value = "";
    if (!file) return;
    importUrl.reset();
    importUpload.mutate(
      { file },
      { onSuccess: () => setImportOpen(false) },
    );
  };

  const handleAddToProject = (project: ProjectSummary) => {
    if (!addVideo) return;
    addVideoToProject.mutate(
      { projectId: project.id, videoId: addVideo.id },
      { onSuccess: () => setAddVideo(null) },
    );
  };

  return (
    <PageShell
      title="工作台"
      description={description}
      actions={
        <>
          <Button type="button" variant="outline" onClick={openImport}>
            <Upload />
            导入视频
          </Button>
          <Button type="button" onClick={openCreate}>
            <Plus />
            新建项目
          </Button>
        </>
      }
    >
      {showEmpty ? (
        <EmptyState
          icon={FolderKanban}
          title="还没有项目和视频"
          action={
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button type="button" variant="outline" onClick={openImport}>
                <Upload />
                导入视频
              </Button>
              <Button type="button" onClick={openCreate}>
                <Plus />
                新建项目
              </Button>
            </div>
          }
        />
      ) : (
        <div className="space-y-8">
          <section className="space-y-4">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-medium">项目</h2>
              {projects.length > 0 && (
                <Badge variant="secondary" className="text-(--color-muted)">
                  {projects.length}
                </Badge>
              )}
            </div>

            {projectsQuery.isPending ? (
              <ProjectGridSkeleton />
            ) : projectsQuery.isError ? (
              <ErrorNotice
                message={errorMessage(projectsQuery.error)}
                onRetry={() => void projectsQuery.refetch()}
              />
            ) : projects.length === 0 ? (
              <EmptyState
                icon={FolderKanban}
                title="还没有项目"
                action={
                  <Button type="button" variant="outline" onClick={openCreate}>
                    <Plus />
                    新建项目
                  </Button>
                }
              />
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {projects.map((project) => (
                  <ProjectCard key={project.id} project={project} />
                ))}
              </div>
            )}
          </section>

          {unassigned.isPending ? (
            <section className="space-y-3">
              <h2 className="text-sm font-medium">未归属视频</h2>
              <ListSkeleton rows={2} />
            </section>
          ) : unassigned.error ? (
            <section className="space-y-3">
              <h2 className="text-sm font-medium">未归属视频</h2>
              <ErrorNotice
                message={errorMessage(unassigned.error)}
                onRetry={unassigned.refetch}
              />
            </section>
          ) : unassigned.videos.length > 0 ? (
            <CollapsibleSection
              title={`未归属视频 · ${unassigned.videos.length}`}
              open={unassignedOpen}
              onToggle={() => setUnassignedOpen((open) => !open)}
            >
              <div className="divide-y divide-(--color-border)">
                {unassigned.videos.map((video) => (
                  <UnassignedVideoRow
                    key={video.id}
                    video={video}
                    tasks={tasks}
                    onAddToProject={openAddToProject}
                  />
                ))}
              </div>
            </CollapsibleSection>
          ) : null}
        </div>
      )}

      <Dialog
        open={createOpen}
        onOpenChange={(open) => {
          if (!createProject.isPending) setCreateOpen(open);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>新建项目</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleCreate} className="space-y-4">
            <Input
              value={projectTitle}
              onChange={(event) => setProjectTitle(event.target.value)}
              placeholder="项目名称"
              aria-label="项目名称"
              autoFocus
              maxLength={100}
              disabled={createProject.isPending}
            />
            {createProject.error && (
              <ErrorNotice message={errorMessage(createProject.error)} />
            )}
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => setCreateOpen(false)}
                disabled={createProject.isPending}
              >
                取消
              </Button>
              <Button
                type="submit"
                disabled={!projectTitle.trim() || createProject.isPending}
              >
                {createProject.isPending ? <Spinner /> : <Plus />}
                新建项目
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog
        open={importOpen}
        onOpenChange={(open) => {
          if (!isImporting) setImportOpen(open);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>导入视频</DialogTitle>
          </DialogHeader>
          <form onSubmit={handleUrlImport} className="space-y-2">
            <Input
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="粘贴视频链接"
              aria-label="视频链接"
              autoComplete="off"
              spellCheck={false}
              autoFocus
              disabled={isImporting}
            />
            <Button
              type="submit"
              className="w-full"
              disabled={isImporting || url.trim() === ""}
            >
              {importUrl.isPending ? <Spinner /> : <Download />}
              {importUrl.isPending ? "下载中…" : "下载导入"}
            </Button>
          </form>
          <div className="flex items-center gap-3 text-[11px] text-(--color-muted)">
            <Separator className="flex-1" />
            或
            <Separator className="flex-1" />
          </div>
          <Button
            type="button"
            variant="outline"
            className="w-full"
            onClick={() => fileInputRef.current?.click()}
            disabled={isImporting}
          >
            {importUpload.isPending ? <Spinner /> : <Upload />}
            {importUpload.isPending ? "上传中…" : "选择本地文件"}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept="video/*"
            className="hidden"
            onChange={handleFileChange}
            disabled={isImporting}
          />
          {importError && <ErrorNotice message={errorMessage(importError)} />}
        </DialogContent>
      </Dialog>

      <Dialog
        open={addVideo !== null}
        onOpenChange={(open) => {
          if (!open && !addVideoToProject.isPending) setAddVideo(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>加入项目</DialogTitle>
            {addVideo && (
              <DialogDescription className="truncate">
                《{addVideo.title}》
              </DialogDescription>
            )}
          </DialogHeader>

          {projectsQuery.isPending ? (
            <p className="flex items-center gap-2 text-xs text-(--color-muted)">
              <Spinner />
              加载中
            </p>
          ) : projectsQuery.isError ? (
            <ErrorNotice
              message={errorMessage(projectsQuery.error)}
              onRetry={() => void projectsQuery.refetch()}
            />
          ) : projects.length === 0 ? (
            <div className="space-y-3">
              <p className="text-sm text-(--color-muted)">还没有项目</p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setAddVideo(null);
                  openCreate();
                }}
              >
                <Plus />
                新建项目
              </Button>
            </div>
          ) : (
            <div className="-mx-1 max-h-72 space-y-1 overflow-y-auto">
              {projects.map((project) => {
                const full = project.video_count >= PROJECT_CAPACITY;
                return (
                  <button
                    key={project.id}
                    type="button"
                    disabled={full || addVideoToProject.isPending}
                    onClick={() => handleAddToProject(project)}
                    className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm transition-colors hover:bg-(--color-panel2) disabled:pointer-events-none disabled:opacity-50"
                  >
                    <span className="min-w-0 flex-1 truncate">{project.title}</span>
                    <span className="shrink-0 text-xs text-(--color-muted)">
                      {project.video_count}/{PROJECT_CAPACITY} 集
                      {full ? " · 已满" : ""}
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {addVideoToProject.isPending && (
            <p className="flex items-center gap-2 text-xs text-(--color-muted)">
              <Spinner />
              加入中…
            </p>
          )}
          {addVideoToProject.error && (
            <ErrorNotice message={errorMessage(addVideoToProject.error)} />
          )}

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setAddVideo(null)}
              disabled={addVideoToProject.isPending}
            >
              取消
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </PageShell>
  );
}

function ProjectCard({ project }: { project: ProjectSummary }) {
  return (
    <Link
      to={`/projects/${project.id}`}
      className="group rounded-xl focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      <Card className="h-full gap-4 p-5 transition-shadow group-hover:shadow-sm hover:ring-foreground/20">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 flex-1">
            <h3 className="truncate text-sm font-medium">{project.title}</h3>
            <p className="mt-1 text-xs text-(--color-muted)">
              {formatDateTime(project.created_at)}
            </p>
          </div>
          <ProjectStatusTag status={project.status} />
        </div>
        <div className="flex items-center justify-between text-xs text-(--color-muted)">
          <span className="inline-flex items-center gap-1.5">
            <Clapperboard size={14} />
            {project.video_count}/{PROJECT_CAPACITY} 集
          </span>
          <ArrowRight
            size={14}
            className="transition-transform group-hover:translate-x-0.5"
          />
        </div>
      </Card>
    </Link>
  );
}

function ProjectGridSkeleton() {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-hidden="true">
      {Array.from({ length: 3 }, (_, index) => (
        <Card key={index} className="gap-4 p-5">
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0 flex-1 space-y-2">
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-3 w-1/3" />
            </div>
            <Skeleton className="h-5 w-14 rounded-full" />
          </div>
          <Skeleton className="h-3 w-1/2" />
        </Card>
      ))}
    </div>
  );
}

function UnassignedVideoRow({
  video,
  tasks,
  onAddToProject,
}: {
  video: Video;
  tasks: Task[];
  onAddToProject: (video: Video) => void;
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
  const removeVideo = useDeleteVideo();
  const [deleteOpen, setDeleteOpen] = useState(false);
  const latestTask = latestTaskFor(tasks, video.id);
  const taskActive = latestTask !== null && isActiveTask(latestTask);
  const isFailed = video.status === "failed";

  return (
    <div className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-3">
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
                拆解完成
              </Link>
            )}
            {taskActive && latestTask && (
              <span className="text-sky-700">{latestTask.stage_label}</span>
            )}
            {latestTask?.stage === "canceled" && (
              <span>任务已取消</span>
            )}
          </div>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-1.5">
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => onAddToProject(video)}
          >
            <FolderPlus />
            加入项目
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => runPreprocess({ force: isFailed })}
            disabled={isProcessing}
          >
            {isProcessing ? <Spinner /> : isFailed ? <RotateCw /> : <Scissors />}
            {isProcessing ? "处理中…" : isFailed ? "重试" : "预处理"}
          </Button>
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
            onClick={() => {
              removeVideo.reset();
              setDeleteOpen(true);
            }}
            disabled={removeVideo.isPending}
            className={DANGER_OUTLINE}
          >
            {removeVideo.isPending ? <Spinner /> : <Trash2 />}
            删除
          </Button>
        </div>
      </div>

      {(preprocessError || createTaskError || latestTask?.stage === "failed") && (
        <div className="mt-2 space-y-2">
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

      <Dialog
        open={deleteOpen}
        onOpenChange={(open) => {
          if (!removeVideo.isPending) setDeleteOpen(open);
        }}
      >
        <DialogContent showCloseButton={!removeVideo.isPending}>
          <DialogHeader>
            <DialogTitle>删除视频？</DialogTitle>
            <DialogDescription>
              {`《${video.title}》删除后不可恢复，将同时删除该视频的本地文件与拆解产物。`}
            </DialogDescription>
          </DialogHeader>
          {removeVideo.isError && (
            <ErrorNotice message={errorMessage(removeVideo.error)} />
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setDeleteOpen(false)}
              disabled={removeVideo.isPending}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() =>
                removeVideo.mutate(video.id, {
                  onSuccess: () => setDeleteOpen(false),
                })
              }
              disabled={removeVideo.isPending}
              className="bg-red-600 text-white hover:bg-red-700 focus-visible:ring-red-600/20"
            >
              {removeVideo.isPending ? <Spinner /> : <Trash2 />}
              确认删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
