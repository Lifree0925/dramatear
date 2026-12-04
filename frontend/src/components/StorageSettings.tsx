import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { FolderOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ErrorNotice, Spinner } from "./States";
import { getJson, putJson } from "../api/client";
import { backendConnection } from "../lib/backendConnection";
import { errorMessage } from "../lib/format";

type Storage = { active_path: string; pending_path: string | null; error: string | null };
const key = ["settings", "storage"] as const;

async function waitForBackend() {
  const deadline = Date.now() + 120_000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${backendConnection.origin}/api/health`, {
        signal: AbortSignal.timeout(1000),
      });
      if (response.ok) return;
    } catch {
      // 移动大型数据目录或首次启动时，sidecar 需要更久才会开始监听。
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("数据迁移超时，请检查 sidecar.log 后重试");
}

export function StorageSettings() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: key, queryFn: () => getJson<Storage>("/settings/storage") });
  const [draft, setDraft] = useState<string | null>(null);
  const [pickerError, setPickerError] = useState("");
  const storage = query.data;
  const current = storage?.pending_path ?? storage?.active_path ?? "";
  const path = draft ?? current;
  const save = useMutation({
    async mutationFn(nextPath: string) {
      const scheduled = await putJson<Storage>("/settings/storage", { path: nextPath });
      if (scheduled.pending_path && isTauri()) {
        await invoke("restart_backend", { force: true });
        await waitForBackend();
        return getJson<Storage>("/settings/storage");
      }
      return scheduled;
    },
    onSuccess(data) {
      client.setQueryData(key, data);
      setDraft(null);
      setPickerError("");
    },
  });

  async function selectFolder() {
    try {
      const selected = await invoke<string | null>("pick_directory");
      if (selected) setDraft(selected);
    } catch (err) {
      setPickerError(errorMessage(err));
    }
  }

  return <div className="space-y-3 px-4 py-3.5 sm:px-5">
    <div className="flex items-center gap-3">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-(--color-panel) text-(--color-muted)">
        <FolderOpen size={17} aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">数据位置</span>
        <span className="mt-0.5 block break-all text-[11px] text-(--color-muted)">
          {storage?.active_path ?? "读取中…"}
        </span>
      </span>
    </div>
    <form className="flex flex-wrap items-center gap-2 sm:pl-11" onSubmit={(event) => {
      event.preventDefault();
      if (path.trim()) save.mutate(path.trim());
    }}>
      <Input className="min-w-52 flex-1" value={path}
        onChange={(event) => setDraft(event.target.value)} placeholder="选择新的空文件夹" />
      {isTauri() && <Button type="button" variant="outline" onClick={() => void selectFolder()} disabled={save.isPending}>选择文件夹</Button>}
      <Button type="submit" disabled={!storage || !path.trim() || path.trim() === current || save.isPending}>
        {save.isPending && <Spinner />}
        {save.isPending && isTauri() ? "正在迁移…" : "更改位置"}
      </Button>
    </form>
    {storage?.pending_path && !save.isPending && <p role="status" className="text-xs text-(--color-muted) sm:pl-11">下次启动后端时迁移到 {storage.pending_path}</p>}
    {save.isError && <ErrorNotice className="sm:ml-11" message={errorMessage(save.error)} onRetry={() => save.mutate(path.trim())} />}
    {query.error && <ErrorNotice className="sm:ml-11" message={errorMessage(query.error)} onRetry={() => void query.refetch()} />}
    {(storage?.error || pickerError) && <p role="alert" className="text-xs text-(--color-danger) sm:pl-11">{storage?.error || pickerError}</p>}
  </div>;
}
