/** 模型配置 API：GET 只回 has_api_key，PUT 中 api_key 留空表示沿用旧值。 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, getJson } from "./client";

export interface EndpointSettings {
  base_url: string;
  model_name: string;
  has_api_key: boolean;
}

export interface ModelSettings {
  default_model: EndpointSettings;
  asr: EndpointSettings;
  layer_overrides: Record<string, EndpointSettings>;
  updated_at: string | null;
}

export interface EndpointPayload {
  base_url: string;
  api_key: string;
  model_name: string;
}

export interface ModelSettingsPayload {
  default_model: EndpointPayload;
  asr: EndpointPayload;
  layer_overrides: Record<string, EndpointPayload>;
}

export const modelSettingsKeys = {
  detail: ["settings", "model"] as const,
};

/** 与 client.ts 的错误解析保持一致，避免 PUT 失败时把后端中文 detail 丢掉。 */
function messageFromBody(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const { error, detail } = body as { error?: unknown; detail?: unknown };
    if (typeof error === "string" && error.trim()) return error;
    if (typeof detail === "string" && detail.trim()) {
      return detail === "unauthorized" ? "认证失败，请重启应用后重试" : detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) =>
          item && typeof item === "object" && typeof (item as { msg?: unknown }).msg === "string"
            ? (item as { msg: string }).msg
            : null,
        )
        .filter((message): message is string => Boolean(message));
      if (messages.length > 0) return messages.join("；");
    }
  }
  if (status === 502 || status === 503 || status === 504) {
    return "无法连接本地服务，请确认后端已启动";
  }
  return `请求失败（HTTP ${status}）`;
}

// client.ts 只暴露 GET/POST；PUT 仅设置页使用，把改动面留在本模块
async function putJson<T>(path: string, body: unknown): Promise<T> {
  const headers = new Headers({ "Content-Type": "application/json" });
  const token: string | undefined = import.meta.env.VITE_AUTH_TOKEN;
  if (token) headers.set("x-auth-token", token);

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: "PUT",
      headers,
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError("无法连接本地服务，请确认后端已启动", 0);
  }

  if (!response.ok) {
    let responseBody: unknown = null;
    try {
      responseBody = await response.json();
    } catch {
      // 非 JSON 错误体按状态码兜底
    }
    throw new ApiError(messageFromBody(responseBody, response.status), response.status);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function useModelSettings() {
  return useQuery({
    queryKey: modelSettingsKeys.detail,
    queryFn: () => getJson<ModelSettings>("/settings/model"),
    // 窗口重新聚焦时若自动重取，会用服务端数据覆盖用户尚未保存的编辑
    refetchOnWindowFocus: false,
  });
}

export function useSaveModelSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ModelSettingsPayload) =>
      putJson<ModelSettings>("/settings/model", payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: modelSettingsKeys.detail });
    },
  });
}
