/** 拆解任务 API：列表、创建、重试/取消、归档与删除，类型严格对齐后端契约。 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { deleteJson, getJson, postJson } from "./client";

export type TaskStage =
  | "preprocessing"
  | "analyzing"
  | "rendering"
  | "done"
  | "failed"
  | "canceled";

export interface Task {
  id: number;
  video_id: number;
  video_title: string;
  show_id: number | null;
  project_id: number | null;
  archived: boolean;
  stage: TaskStage;
  stage_label: string;
  progress: number;
  error: string | null;
  created_at: string;
}

export const taskKeys = {
  all: ["tasks"] as const,
  list: (archived: boolean) => ["tasks", "list", archived] as const,
};

const TERMINAL_STAGES: readonly TaskStage[] = ["done", "failed", "canceled"];

// 按非终态判断而不是写死预处理/拆解/渲染，后端新增中间阶段时徽标与按钮依旧正确
export function isActiveTask(task: Task): boolean {
  return !TERMINAL_STAGES.includes(task.stage);
}

export function useTasks(archived = false) {
  return useQuery({
    queryKey: taskKeys.list(archived),
    queryFn: () => getJson<Task[]>(archived ? "/tasks?archived=true" : "/tasks"),
    // 归档列表不会再变化，无需轮询；活动列表有任务时快轮询，空闲时降频
    refetchInterval: archived
      ? false
      : (query) => {
          const rows = query.state.data;
          return rows?.some(isActiveTask) ? 1500 : 10000;
        },
  });
}

export function useCreateTask(videoId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => postJson<{ task_id: number }>(`/videos/${videoId}/analyze-task`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: taskKeys.all });
    },
  });
}

export function useRetryTask() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (taskId: number) => postJson<unknown>(`/tasks/${taskId}/retry`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: taskKeys.all });
    },
  });
}

export function useCancelTask() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (taskId: number) => postJson<unknown>(`/tasks/${taskId}/cancel`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: taskKeys.all });
    },
  });
}

export function useArchiveTask() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (taskId: number) =>
      postJson<{ id: number; archived: boolean }>(`/tasks/${taskId}/archive`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: taskKeys.all });
    },
  });
}

export function useDeleteTask() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (taskId: number) => deleteJson(`/tasks/${taskId}`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: taskKeys.all });
    },
  });
}
