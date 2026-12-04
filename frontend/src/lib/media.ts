import { backendConnection } from "./backendConnection";
/** 视频叙事与任务状态在列表中的通用展示逻辑。 */

import type { Task } from "../api/tasks";

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const rest = total % 60;
  return hours > 0
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`
    : `${minutes}:${String(rest).padStart(2, "0")}`;
}

/** 同一视频可能有历史任务，只认最新一条，避免旧的失败记录压住新任务状态。 */
export function latestTaskFor(tasks: Task[], videoId: number): Task | null {
  return tasks.reduce<Task | null>(
    (latest, task) =>
      task.video_id === videoId && (latest === null || task.id > latest.id) ? task : latest,
    null,
  );
}

/** 媒体资源 URL：<img>/<video> 无法附加自定义请求头，令牌改由 query 传递。 */
export function mediaUrl(path: string): string {
  const base = path.startsWith("/api/")
    ? path
    : `/api${path.startsWith("/") ? path : `/${path}`}`;
  const url = backendConnection.origin + base;
  if (!backendConnection.token) return url;
  const join = base.includes("?") ? "&" : "?";
  return `${url}${join}token=${encodeURIComponent(backendConnection.token)}`;
}
