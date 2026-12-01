import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";

export type TagTone = "neutral" | "info" | "success" | "warning" | "danger" | "accent";

// 语义色到 shadcn Badge variant 的统一映射，页面不再各自拼颜色类
const TONE_META = {
  neutral: { variant: "secondary", className: "text-(--color-muted)" },
  info: { variant: "default", className: "border-transparent bg-sky-600 text-white" },
  success: {
    variant: "outline",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
  },
  warning: {
    variant: "outline",
    className: "border-amber-200 bg-amber-50 text-amber-800",
  },
  danger: { variant: "outline", className: "border-red-200 bg-red-50 text-red-700" },
  accent: {
    variant: "outline",
    className: "border-violet-200 bg-violet-50 text-violet-700",
  },
} as const;

export function Tag({
  tone = "neutral",
  className,
  children,
}: {
  tone?: TagTone;
  className?: string;
  children: ReactNode;
}) {
  const meta = TONE_META[tone];
  return (
    <Badge variant={meta.variant} className={cn(meta.className, className)}>
      {children}
    </Badge>
  );
}
