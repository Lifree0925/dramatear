import { ArrowLeft, Scissors, Sparkles } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useCreateTask, useTasks, isActiveTask } from "../api/tasks";
import { usePreprocess, useVideo } from "../api/videos";
import { PageShell } from "../components/PageShell";
import { VideoStatusTag } from "../components/ProjectStatus";
import { DetailSkeleton, ErrorNotice, Spinner } from "../components/States";
import { VideoPlayerCard } from "../components/task-detail/VideoPlayerCard";
import { Button } from "@/components/ui/button";
import { errorMessage } from "../lib/format";
import { formatDuration, latestTaskFor } from "../lib/media";
import { WorkRuns } from "./TasksPage";

export default function VideoPage() {
  const { id } = useParams();
  const videoId = Number(id);
  const valid = Number.isInteger(videoId) && videoId > 0;
  const videoQuery = useVideo(videoId, valid);
  const tasksQuery = useTasks();
  const preprocess = usePreprocess(videoId);
  const createTask = useCreateTask(videoId);
  const navigate = useNavigate();
  const video = videoQuery.data;
  const latest = latestTaskFor(tasksQuery.data ?? [], videoId);
  const active = latest != null && isActiveTask(latest);
  const backButton = (
    <Button variant="ghost" size="icon-sm" asChild>
      <Link to="/" aria-label="返回工作台"><ArrowLeft /></Link>
    </Button>
  );

  return (
    <PageShell title={video?.title ?? "视频详情"} leading={backButton}
      actions={video && (
        <>
          <Button variant="outline" disabled={preprocess.isPending || active}
            onClick={() => preprocess.mutate({ force: video.status === "failed" })}>
            {preprocess.isPending ? <Spinner /> : <Scissors />}预处理
          </Button>
          {video.status === "preprocessed" && (
            <Button disabled={createTask.isPending || active}
              onClick={() => createTask.mutate(undefined, {
                onSuccess: ({ task_id }) => navigate(`/videos/${videoId}?task=${task_id}#work-runs`),
              })}>
              {createTask.isPending ? <Spinner /> : <Sparkles />}拆解
            </Button>
          )}
        </>
      )}>
      {!valid ? <ErrorNotice message="视频不存在" />
        : videoQuery.isPending ? <DetailSkeleton />
        : videoQuery.isError ? <ErrorNotice message={errorMessage(videoQuery.error)} onRetry={() => void videoQuery.refetch()} />
        : video && (
          <>
            <div className="mb-6 max-w-2xl space-y-3">
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <VideoStatusTag status={video.status} />
                <span>{formatDuration(video.duration_s)}</span>
              </div>
              <VideoPlayerCard key={video.id} video={{ id: video.id, title: video.title, ep_no: null }} />
              {preprocess.error && <ErrorNotice message={errorMessage(preprocess.error)} />}
              {createTask.error && <ErrorNotice message={errorMessage(createTask.error)} />}
            </div>
            <WorkRuns videoIds={[videoId]} />
          </>
        )}
    </PageShell>
  );
}
