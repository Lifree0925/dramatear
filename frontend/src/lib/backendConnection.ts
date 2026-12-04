import { invoke, isTauri } from "@tauri-apps/api/core";

export const backendConnection = { origin: "", token: import.meta.env.VITE_AUTH_TOKEN as string | undefined };

export async function initializeBackend() {
  if (!isTauri()) return;
  const [port, token] = await invoke<[number, string]>("get_backend_config");
  backendConnection.origin = `http://127.0.0.1:${port}`;
  backendConnection.token = token;

  // 首次解包或升级迁移可能超过普通查询的重试时间。
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${backendConnection.origin}/api/projects`, {
        headers: { "x-auth-token": token },
        signal: AbortSignal.timeout(Math.min(1000, deadline - Date.now())),
      });
      if (response.ok || response.status === 401) return;
    } catch {
      // 服务监听端口之前，连接会被拒绝。
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
}
