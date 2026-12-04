import type { ProjectSummary } from "../../api/projects";
import type { ShowListItem } from "../../api/reports";
import { isAwaitingTaskReview, type Task, type TaskStage } from "../../api/tasks";

export interface ReviewItem {
  id: string;
  kind: "task" | "show";
  title: string;
  meta: string;
  date: string;
  to: string;
  task?: Task;
  show?: ShowListItem;
}

export interface ActivityEvent {
  id: string;
  time: string;
  label: string;
  meta: string;
  to: string;
  tone: string;
}

const TASK_EVENT_TONE: Partial<Record<TaskStage, string>> = {
  awaiting_review: "var(--color-warning)",
  awaiting_report_review: "var(--color-warning)",
  done: "var(--color-success)",
  failed: "var(--color-danger)",
  canceled: "var(--color-muted)",
};

export function shortTime(value: string) {
  return value.length >= 16 ? value.slice(5, 16).replace("T", " ") : value;
}

export function buildReviewItems(tasks: Task[], pendingShows: ShowListItem[]): ReviewItem[] {
  const taskItems: ReviewItem[] = tasks
    .filter((task) => !task.archived && isAwaitingTaskReview(task))
    .map((task) => {
      const reportReview = task.stage === "awaiting_report_review";
      return {
        id: `task-${task.id}`,
        kind: "task" as const,
        title: task.video_title,
        meta: reportReview ? "报告终审" : "确认锚点",
        date: task.created_at,
        to: reportReview ? `/tasks/${task.id}/review` : `/tasks/${task.id}`,
        task,
      };
    });

  const taskTitles = new Set(taskItems.map((item) => item.title));
  const showItems: ReviewItem[] = pendingShows
    .filter((show) => !taskTitles.has(show.title))
    .map((show) => ({
      id: `show-${show.id}`,
      kind: "show" as const,
      title: show.title,
      meta: "报告待入库",
      date: show.created_at,
      to: `/reports/${show.id}`,
      show,
    }));

  return [...taskItems, ...showItems].sort((a, b) => b.date.localeCompare(a.date));
}

export function buildActivity(
  tasks: Task[],
  approved: ShowListItem[],
  pending: ShowListItem[],
  projects: ProjectSummary[],
): ActivityEvent[] {
  const events: ActivityEvent[] = [
    ...tasks.map((task) => ({
      id: `task-${task.id}`,
      time: task.created_at,
      label: task.video_title,
      meta: task.stage_label,
      to:
        task.stage === "awaiting_report_review"
          ? `/tasks/${task.id}/review`
          : `/tasks/${task.id}`,
      tone: TASK_EVENT_TONE[task.stage] ?? "var(--color-accent)",
    })),
    ...approved.map((show) => ({
      id: `show-${show.id}`,
      time: show.created_at,
      label: show.title,
      meta: "报告已入库",
      to: `/reports/${show.id}`,
      tone: "var(--color-success)",
    })),
    ...pending.map((show) => ({
      id: `pending-${show.id}`,
      time: show.created_at,
      label: show.title,
      meta: "报告待审核",
      to: `/reports/${show.id}`,
      tone: "var(--color-warning)",
    })),
    ...projects.map((project) => ({
      id: `project-${project.id}`,
      time: project.created_at,
      label: project.title,
      meta: "新建项目",
      to: `/projects/${project.id}`,
      tone: "var(--color-info)",
    })),
  ];
  return events.sort((a, b) => b.time.localeCompare(a.time)).slice(0, 8);
}

export function latestTaskForProject(tasks: Task[], projectId: number): Task | undefined {
  return tasks
    .filter((task) => task.project_id === projectId)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
}

export const PROJECT_LABEL = {
  draft: "草稿",
  ready: "待拆解",
  analyzing: "拆解中",
  done: "完成",
} as const;
