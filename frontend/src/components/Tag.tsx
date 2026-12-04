import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

export type TagTone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

// 语义色统一走低饱和底 + 深色字，避免实心亮色块在列表里抢走标题权重
const TONE_META: Record<TagTone, string> = {
  neutral: "border-(--color-border) bg-(--color-panel) text-(--color-muted)",
  info: "border-(--color-info-border) bg-(--color-info-soft) text-(--color-info)",
  success:
    "border-(--color-success-border) bg-(--color-success-soft) text-(--color-success)",
  warning:
    "border-(--color-warning-border) bg-(--color-warning-soft) text-(--color-warning)",
  danger:
    "border-(--color-danger-border) bg-(--color-danger-soft) text-(--color-danger)",
  accent:
    "border-(--color-accent)/30 bg-(--color-accent-soft) text-(--color-accent-strong)",
};

export function Tag({
  tone = "neutral",
  className,
  children,
}: {
  tone?: TagTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <Badge
      variant="outline"
      className={cn(
        "h-5 rounded-[3px] px-1.5 text-[10px] font-medium tracking-[0.08em]",
        TONE_META[tone],
        className,
      )}
    >
      {children}
    </Badge>
  );
}
