import { useState } from "react";
import { reviewPath, type ReviewAnchor, type ReviewItem } from "../../api/review";
import { mediaUrl } from "../../lib/media";
import { Button } from "@/components/ui/button";
import { frameTime } from "./reviewValue";

const panelClass = "flex min-h-0 min-w-0 flex-col gap-2 rounded-xl border bg-card p-3";
const imageAreaClass = "min-h-0 flex-1 overflow-hidden max-[899px]:h-56 max-[899px]:flex-none";

function itemPath(taskId: number, item: ReviewItem) {
  return `${reviewPath(taskId)}/items/${encodeURIComponent(item.id)}`;
}

function imagePath(taskId: number, item: ReviewItem, file: string) {
  return mediaUrl(`${itemPath(taskId, item)}/frames/${encodeURIComponent(file)}`);
}

function ReviewImage({ url, label }: { url: string; label: string }) {
  const [zoomed, setZoomed] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setZoomed(true)} aria-label={`放大${label}`}
        className="block h-full min-h-0 w-full rounded-md bg-ui-muted focus-visible:outline-2">
        <img src={url} alt={label} className="mx-auto h-full max-h-full w-full object-contain" />
      </button>
      {zoomed && <dialog
        ref={(element) => { if (element && !element.open) element.showModal(); }}
        onClose={() => setZoomed(false)} aria-label={label}
        className="m-auto max-h-[90vh] max-w-[90vw] rounded-xl border bg-card p-4 text-foreground backdrop:bg-black/60">
        <div className="mb-2 flex items-center justify-between gap-3">
          <span className="text-sm">{label}</span>
          <Button size="sm" variant="ghost" onClick={() => setZoomed(false)}>关闭</Button>
        </div>
        <img src={url} alt={label} className="max-h-[76vh] max-w-full object-contain" />
      </dialog>}
    </>
  );
}

export function ReviewReference({ taskId, item, selected, onSelect, onConfirm, busy, approved }: {
  taskId: number;
  item: ReviewItem;
  selected: number;
  onSelect: (index: number) => void;
  onConfirm: (anchor: ReviewAnchor) => void;
  busy: boolean;
  approved: boolean;
}) {
  const anchor = item.anchors[selected];
  return (
    <section aria-label="角色参照" className={panelClass}>
      <h2 className="font-semibold">角色参照</h2>
      {anchor ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <select aria-label="选择对照角色" className="max-w-full rounded border bg-background p-1 text-xs"
              value={selected} onChange={(event) => onSelect(Number(event.target.value))}>
              {item.anchors.map(({ char_key: character }, index) => <option key={`${character}-${index}`} value={index}>{character}</option>)}
            </select>
            <span className={`text-xs ${anchor.confirmed ? "font-medium text-green-800" : "text-muted-foreground"}`}>
              {anchor.confirmed ? "人工已确认" : "待人工确认"}
            </span>
          </div>
          <div className={imageAreaClass}>
            <ReviewImage key={anchor.frame} url={imagePath(taskId, item, anchor.frame)} label={`${anchor.char_key}对照图`} />
          </div>
          {!approved && !anchor.confirmed && (
            <Button variant="outline" size="sm" disabled={busy} onClick={() => onConfirm(anchor)}>
              确认此角色参照
            </Button>
          )}
        </>
      ) : (
        <p className="text-sm text-muted-foreground">这项没有角色参照图。</p>
      )}
    </section>
  );
}

export function ReviewEvidence({ taskId, item, selectedFrame, onSelectFrame, playingVideo, onVideoMode }: {
  taskId: number;
  item: ReviewItem;
  selectedFrame: number;
  onSelectFrame: (index: number) => void;
  playingVideo: boolean;
  onVideoMode: (playing: boolean) => void;
}) {
  const [videoFailed, setVideoFailed] = useState(false);
  const [start, end] = item.t;
  const timed = Number.isFinite(start) && Number.isFinite(end) && end > start;
  const videoAvailable = item.media !== false && item.video_id != null && !videoFailed;
  const frame = item.frames[selectedFrame];
  const videoUrl = mediaUrl(`${itemPath(taskId, item)}/video`) + (timed ? `#t=${start},${end}` : "");

  return (
    <section aria-label="待审画面" className={panelClass}>
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-1">
        <h2 className="font-semibold">待审画面</h2>
        {timed && <span className="text-xs tabular-nums text-muted-foreground">{start.toFixed(2)}–{end.toFixed(2)} 秒</span>}
      </div>
      <div className="flex min-w-0 flex-wrap items-center gap-1.5">
        {frame && <select aria-label="选择关键帧" className="max-w-full rounded border bg-background p-1 text-xs" value={selectedFrame}
          onChange={(event) => { onSelectFrame(Number(event.target.value)); onVideoMode(false); }}>
          {item.frames.map((file, index) => {
            const seconds = frameTime(file);
            return <option key={file} value={index}>{seconds ? `${seconds} 秒` : `第 ${index + 1} 帧`}</option>;
          })}
        </select>}
        {videoAvailable && frame && <Button size="sm" variant="outline" onClick={() => onVideoMode(!playingVideo)}>
          {playingVideo ? "看关键帧" : "播放原片"}
        </Button>}
      </div>
      <div className={imageAreaClass}>
        {playingVideo && videoAvailable ? (
          <video aria-label="原视频" className="h-full w-full rounded-md bg-black object-contain" controls autoPlay
            playsInline preload="metadata" src={videoUrl} onError={() => { setVideoFailed(true); onVideoMode(false); }} />
        ) : frame ? <ReviewImage key={frame} url={imagePath(taskId, item, frame)} label="原始关键帧" /> : (
          <p className="text-sm text-muted-foreground">{videoFailed ? "原片无法打开" : "此项没有单独的画面。"}</p>
        )}
      </div>
    </section>
  );
}
