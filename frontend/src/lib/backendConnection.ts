import { invoke, isTauri } from "@tauri-apps/api/core";

export const backendConnection = { origin: "", token: import.meta.env.VITE_AUTH_TOKEN as string | undefined };

export async function initializeBackend() {
  if (!isTauri()) return;
  const [port, token] = await invoke<[number, string]>("get_backend_config");
  backendConnection.origin = `http://127.0.0.1:${port}`;
  backendConnection.token = token;
}
