/** 模型配置 API：GET 只回 has_api_key，PUT 中 api_key 留空表示沿用旧值。 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getJson, putJson } from "./client";

export interface EndpointSettings {
  base_url: string;
  model_name: string;
  has_api_key: boolean;
}

export interface ModelSettings {
  default_model: EndpointSettings;
  asr: EndpointSettings;
  layer_overrides: Record<string, EndpointSettings>;
  anchor_review: boolean;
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
  anchor_review: boolean;
}

export const modelSettingsKeys = {
  detail: ["settings", "model"] as const,
};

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
