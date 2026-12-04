/** 项目内导入视频：链接下载、本地路径、文件上传三种来源。 */

import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, FolderInput, Upload } from "lucide-react";
import { postJson } from "../api/client";
import {
  useImport,
  useImportUpload,
  videoKeys,
  type ImportResult,
} from "../api/videos";
import { ErrorNotice, Spinner } from "./States";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/tabs";
import { errorMessage } from "../lib/format";

interface ImportVideoDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onImported: (videoId: number) => void;
  disabled?: boolean;
}

export function ImportVideoDialog({
  open,
  onOpenChange,
  onImported,
  disabled = false,
}: ImportVideoDialogProps) {
  const queryClient = useQueryClient();
  const importUrl = useImport();
  const importUpload = useImportUpload();
  // 本地路径与链接导入共用 /import，仅 source_type 不同
  const importLocal = useMutation({
    mutationFn: (localPath: string) =>
      postJson<ImportResult>("/import", {
        source_type: "local",
        local_path: localPath,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: videoKeys.list });
    },
  });

  const [tab, setTab] = useState("url");
  const [url, setUrl] = useState("");
  const [localPath, setLocalPath] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const importing =
    importUrl.isPending || importUpload.isPending || importLocal.isPending;
  const busy = importing || disabled;
  const error = importUrl.error ?? importUpload.error ?? importLocal.error;

  const reset = () => {
    importUrl.reset();
    importUpload.reset();
    importLocal.reset();
    setTab("url");
    setUrl("");
    setLocalPath("");
  };

  const handleOpenChange = (next: boolean) => {
    if (!next && busy) return;
    if (!next) reset();
    onOpenChange(next);
  };

  useEffect(() => {
    if (!open) return;
    // 父组件成功回调后会直接关闭，绕开 onOpenChange，因此打开时也重置一次
    importUrl.reset();
    importUpload.reset();
    importLocal.reset();
    setTab("url");
    setUrl("");
    setLocalPath("");
    // 只在 open 变化时复位；mutation 对象每次渲染都可能变化，不列入依赖
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const succeed = (result: ImportResult) => onImported(result.video_id);

  const handleUrlSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = url.trim();
    if (!value || busy) return;
    importUpload.reset();
    importLocal.reset();
    importUrl.mutate({ url: value }, { onSuccess: succeed });
  };

  const handleLocalSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = localPath.trim();
    if (!value || busy) return;
    importUrl.reset();
    importUpload.reset();
    importLocal.mutate(value, { onSuccess: succeed });
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // 清空 value 才能让用户重新选择同一个文件
    event.target.value = "";
    if (!file || busy) return;
    importUrl.reset();
    importLocal.reset();
    importUpload.mutate({ file }, { onSuccess: succeed });
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>导入视频</DialogTitle>
        </DialogHeader>

        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="w-full">
            <TabsTrigger value="url" disabled={busy}>
              链接
            </TabsTrigger>
            <TabsTrigger value="local" disabled={busy}>
              本地路径
            </TabsTrigger>
            <TabsTrigger value="upload" disabled={busy}>
              上传文件
            </TabsTrigger>
          </TabsList>

          <TabsContent value="url" className="pt-2">
            <form onSubmit={handleUrlSubmit} className="space-y-2">
              <Input
                value={url}
                onChange={(event) => setUrl(event.target.value)}
                placeholder="粘贴视频链接"
                aria-label="视频链接"
                autoComplete="off"
                spellCheck={false}
                autoFocus
                disabled={busy}
              />
              <Button
                type="submit"
                className="w-full"
                disabled={busy || url.trim() === ""}
              >
                {importUrl.isPending ? <Spinner /> : <Download />}
                {importUrl.isPending ? "下载中…" : "下载导入"}
              </Button>
            </form>
          </TabsContent>

          <TabsContent value="local" className="pt-2">
            <form onSubmit={handleLocalSubmit} className="space-y-2">
              <Input
                value={localPath}
                onChange={(event) => setLocalPath(event.target.value)}
                placeholder="本地视频完整路径"
                aria-label="本地视频路径"
                autoComplete="off"
                spellCheck={false}
                disabled={busy}
              />
              <Button
                type="submit"
                className="w-full"
                disabled={busy || localPath.trim() === ""}
              >
                {importLocal.isPending ? <Spinner /> : <FolderInput />}
                {importLocal.isPending ? "导入中…" : "导入本地文件"}
              </Button>
            </form>
          </TabsContent>

          <TabsContent value="upload" className="pt-2">
            <Button
              type="button"
              variant="outline"
              className="w-full"
              onClick={() => fileInputRef.current?.click()}
              disabled={busy}
            >
              {importUpload.isPending ? <Spinner /> : <Upload />}
              {importUpload.isPending ? "上传中…" : "选择本地文件"}
            </Button>
            <input
              ref={fileInputRef}
              type="file"
              accept="video/*"
              className="hidden"
              onChange={handleFileChange}
              disabled={busy}
            />
          </TabsContent>
        </Tabs>

        {error && <ErrorNotice message={errorMessage(error)} />}

        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            onClick={() => handleOpenChange(false)}
            disabled={busy}
          >
            取消
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
