import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { ArrowRight, Clapperboard, FolderKanban, Plus } from "lucide-react";
import { PageShell } from "../components/PageShell";
import { ProjectStatusTag } from "../components/ProjectStatus";
import { EmptyState, ErrorNotice, Spinner } from "../components/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  PROJECT_CAPACITY,
  useCreateProject,
  useProjects,
  type ProjectSummary,
} from "../api/projects";
import { errorMessage, formatDateTime } from "../lib/format";

export default function WorkbenchPage() {
  const navigate = useNavigate();
  const projectsQuery = useProjects();
  const createProject = useCreateProject();

  const [createOpen, setCreateOpen] = useState(false);
  const [projectTitle, setProjectTitle] = useState("");

  const projects = projectsQuery.data ?? [];
  const showEmpty = projectsQuery.isSuccess && projects.length === 0;
  useEffect(() => {
    if (projectsQuery.isSuccess && isTauri()) {
      void invoke("mark_workbench_ready").catch(() => {});
    }
  }, [projectsQuery.isSuccess]);
  const description =
    projects.length > 0 ? `${projects.length} 个项目` : undefined;

  const openCreate = () => {
    createProject.reset();
    setProjectTitle("");
    setCreateOpen(true);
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

  return (
    <PageShell
      title="工作台"
      description={description}
      actions={
        <Button type="button" onClick={openCreate}>
          <Plus />
          新建项目
        </Button>
      }
    >
      {showEmpty ? (
        <EmptyState
          icon={FolderKanban}
          title="先新建项目，再在项目内导入视频"
          action={
            <Button type="button" onClick={openCreate}>
              <Plus />
              新建项目
            </Button>
          }
        />
      ) : (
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
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {projects.map((project) => (
                <ProjectCard key={project.id} project={project} />
              ))}
            </div>
          )}
        </section>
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
    </PageShell>
  );
}

function ProjectCard({ project }: { project: ProjectSummary }) {
  return (
    <Card className="group relative h-full gap-4 p-5 transition-shadow hover:shadow-sm hover:ring-foreground/20">
      <Link
        to={`/projects/${project.id}`}
        aria-label={`打开项目 ${project.title}`}
        className="absolute inset-0 rounded-xl focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
      />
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
        <div className="flex items-center gap-1.5">
          <ArrowRight
            size={14}
            className="transition-transform group-hover:translate-x-0.5"
          />
        </div>
      </div>
    </Card>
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
