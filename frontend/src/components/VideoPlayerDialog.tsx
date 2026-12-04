import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { mediaUrl } from "../lib/media";

interface VideoPlayerDialogProps {
  videoId: number | null;
  title?: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/** 内嵌播放本地视频；关闭时随 open 卸载 video，避免后台继续播放。 */
export function VideoPlayerDialog({
  videoId,
  title,
  open,
  onOpenChange,
}: VideoPlayerDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle className="truncate pr-8">{title ?? "视频预览"}</DialogTitle>
        </DialogHeader>
        {open && videoId !== null && (
          <video
            key={videoId}
            controls
            autoPlay
            className="aspect-video w-full rounded-lg bg-black"
            src={mediaUrl(`/videos/${videoId}/file`)}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}
