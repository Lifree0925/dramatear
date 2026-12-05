import { useRef, type ReactNode } from "react";
import { GripVertical } from "lucide-react";
import { cn } from "@/lib/utils";
import { useDragFloat } from "@/lib/sceneTilt";

/**
 * 悬浮高清屏造型：深色边框包裹屏幕内容，前倾位姿浮在桌面上方。
 * 右下角手柄长按可小幅拖拽漂浮，松开后回弹原位；
 * 屏幕整体禁止文本选择，避免长按手柄时选中内容。
 */
export function MonitorFrame({ children }: { children: ReactNode }) {
  const frameRef = useRef<HTMLDivElement | null>(null);
  const drag = useDragFloat(frameRef, 48);
  return (
    <div
      ref={frameRef}
      className={cn(
        "monitor tilt-card tilt-card-keep-pose select-none",
        drag.dragging && "dragging",
      )}
      style={drag.style}
      onClickCapture={drag.onClickCapture}
    >
      <div className="monitor-frame">{children}</div>
      <button
        type="button"
        aria-label="拖拽移动"
        onPointerDown={drag.onHandlePointerDown}
        className="monitor-drag-handle"
      >
        <GripVertical size={15} aria-hidden="true" />
      </button>
    </div>
  );
}
