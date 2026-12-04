import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { FolderOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getJson, putJson } from "../api/client";
import { errorMessage } from "../lib/format";

type Storage = { active_path: string; pending_path: string | null; error: string | null };
const key = ["settings", "storage"] as const;

export function StorageSettings() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: key, queryFn: () => getJson<Storage>("/settings/storage") });
  const [draft, setDraft] = useState<string | null>(null);
  const [pickerError, setPickerError] = useState("");
  const storage = query.data;
  const current = storage?.pending_path ?? storage?.active_path ?? "";
  const path = draft ?? current;
  const save = useMutation({
    mutationFn: (path: string) => putJson<Storage>("/settings/storage", { path }),
    onSuccess(data) { client.setQueryData(key, data); setDraft(null); setPickerError(""); },
  });

  async function selectFolder() {
    try {
      const selected = await invoke<string | null>("pick_directory");
      if (selected) setDraft(selected);
    } catch (err) {
      setPickerError(errorMessage(err));
    }
  }

  return <Card className="gap-3 p-5">
    <label htmlFor="storage-folder" className="font-semibold">项目数据保存位置</label>
    <p className="break-all text-sm text-muted-foreground">当前目录　{storage?.active_path ?? "读取中…"}</p>
    <form className="flex flex-wrap items-center gap-2" onSubmit={event => {
      event.preventDefault();
      if (path.trim()) save.mutate(path.trim());
    }}>
      <Input id="storage-folder" className="min-w-52 flex-1" value={path}
        onChange={event => setDraft(event.target.value)} placeholder="输入新的空文件夹路径" />
      {isTauri() && <Button type="button" variant="outline" onClick={() => void selectFolder()}><FolderOpen />选择文件夹</Button>}
      <Button type="submit" disabled={!storage || !path.trim() || path.trim() === current || save.isPending}>更改位置</Button>
    </form>
    {storage?.pending_path ? <div role="status" className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <span className="break-all">下次启动后端时，将现有数据复制到 {storage.pending_path}</span>
      <Button variant="ghost" disabled={save.isPending} onClick={() => save.mutate(storage.active_path)}>撤销更改</Button>
    </div> : <p className="text-xs text-muted-foreground">视频、拆解记录、审核材料和报告将在重启后一起迁移。原目录保留。</p>}
    {(query.error || save.error || storage?.error || pickerError) && <p role="alert" className="text-sm text-destructive">
      {query.error ? errorMessage(query.error) : save.error ? errorMessage(save.error) : storage?.error || pickerError}
    </p>}
  </Card>;
}
