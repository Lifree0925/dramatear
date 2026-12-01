import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { ScrollArea } from "@/components/ui/scroll-area";

interface PageShellProps {
  title: string;
  description?: ReactNode;
  leading?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  contentClassName?: string;
}

/** 全站页面骨架：页头与内容共用同一最大宽度，保证列表、详情、设置页对齐。 */
export function PageShell({
  title,
  description,
  leading,
  actions,
  children,
  contentClassName,
}: PageShellProps) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="shrink-0 border-b border-(--color-border)">
        <div className="mx-auto flex h-16 w-full max-w-5xl items-center gap-3 px-8">
          {leading}
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-base font-semibold tracking-tight">{title}</h1>
            {description !== undefined && description !== null && (
              <p className="truncate text-xs text-(--color-muted)">{description}</p>
            )}
          </div>
          {actions !== undefined && actions !== null && (
            <div className="flex shrink-0 items-center gap-2">{actions}</div>
          )}
        </div>
      </header>
      <ScrollArea type="always" className="min-h-0 flex-1">
        <div className={cn("mx-auto w-full max-w-5xl px-8 py-8", contentClassName)}>
          {children}
        </div>
      </ScrollArea>
    </div>
  );
}
