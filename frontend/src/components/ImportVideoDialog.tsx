/** 项目内导入视频：只保留本地上传，支持一次选择多集依次上传。 */

import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { Upload } from "lucide-react";
import { PROJECT_CAPACITY } from "../api/projects";
import { useImportUpload } from "../api/videos";
import { ErrorNotice, Spinner } from "./States";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { errorMessage } from "../lib/format";

interface ImportVideoDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** 单次上传成功后立即加入项目；抛错表示加入失败，由弹窗继续下一集。 */
  onImported: (videoId: number) => void | Promise<void>;
  disabled?: boolean;
  /** 项目剩余可加入的集数，用于限制一次多选的文件数。 */
  remaining?: number;
}

const VIDEO_ACCEPT = [
  ".mp4",
  ".m4v",
  ".webm",
  ".mov",
  ".mkv",
  ".avi",
  ".flv",
  ".wmv",
  ".mpeg",
  ".mpg",
  ".ts",
].join(",");

export function ImportVideoDialog({
  open,
  onOpenChange,
  onImported,
  disabled = false,
  remaining,
}: ImportVideoDialogProps) {
  const importUpload = useImportUpload();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [submitting, setSubmitting] = useState(false);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(
    null,
  );
  const [errors, setErrors] = useState<string[]>([]);

  const busy = submitting || importUpload.isPending || disabled;

  const reset = () => {
    importUpload.reset();
    setSubmitting(false);
    setProgress(null);
    setErrors([]);
  };

  const handleOpenChange = (next: boolean) => {
    if (!next && busy) return;
    if (!next) reset();
    onOpenChange(next);
  };

  useEffect(() => {
    if (!open) return;
    // 父组件成功回调后会直接关闭，绕开 onOpenChange，因此打开时也复位一次
    importUpload.reset();
    setSubmitting(false);
    setProgress(null);
    setErrors([]);
    // 只在 open 变化时复位；mutation 对象每次渲染都可能变化，不列入依赖
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const handleFiles = async (event: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.target.files ?? []);
    // 清空 value 才能让用户重新选择同一批文件
    event.target.value = "";
    if (selected.length === 0 || busy) return;

    const limit = remaining ?? selected.length;
    const files = selected.slice(0, Math.max(0, limit));
    const ignored = selected.length - files.length;
    const notices =
      ignored > 0 ? [`项目最多 ${PROJECT_CAPACITY} 集，已忽略 ${ignored} 个文件`] : [];
    if (files.length === 0) {
      setErrors(notices);
      return;
    }

    importUpload.reset();
    setErrors([]);
    setSubmitting(true);
    const failed: string[] = [];
    try {
      for (const [index, file] of files.entries()) {
        setProgress({ done: index, total: files.length });
        try {
          const result = await importUpload.mutateAsync({ file });
          await onImported(result.video_id);
        } catch (error) {
          failed.push(`${file.name}：${errorMessage(error)}`);
        }
      }
    } finally {
      setProgress(null);
      setSubmitting(false);
    }

    setErrors([...notices, ...failed]);
    // 全部成功才自动关闭；留失败项让用户看清原因后重选
    if (failed.length === 0 && ignored === 0) {
      reset();
      onOpenChange(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>导入视频</DialogTitle>
        </DialogHeader>

        <Button
          type="button"
          variant="outline"
          className="w-full"
          onClick={() => fileInputRef.current?.click()}
          disabled={busy}
        >
          {busy ? <Spinner /> : <Upload />}
          {progress
            ? `上传中 ${Math.min(progress.done + 1, progress.total)}/${progress.total}…`
            : "选择本地视频（可多选）"}
        </Button>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept={VIDEO_ACCEPT}
          className="hidden"
          onChange={handleFiles}
          disabled={busy}
        />

        {errors.length > 0 && <ErrorNotice message={errors.join("；")} />}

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
