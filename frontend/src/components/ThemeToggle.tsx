import { Moon, Sun } from "lucide-react";
import { cn } from "@/lib/utils";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { Theme } from "../lib/theme";

export function ThemeToggle({
  theme,
  onToggle,
  rail = false,
  side = "right",
}: {
  theme: Theme;
  onToggle: () => void;
  rail?: boolean;
  side?: "top" | "right" | "bottom" | "left";
}) {
  const label = theme === "dark" ? "切换到浅色主题" : "切换到深色主题";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={onToggle}
          aria-label={label}
          aria-pressed={theme === "dark"}
          className={cn(
            "inline-flex size-8 shrink-0 items-center justify-center rounded-lg transition-colors focus-visible:ring-2 focus-visible:ring-(--color-accent)/40 focus-visible:outline-none",
            rail
              ? "text-(--color-rail-muted) hover:bg-(--color-rail-hover) hover:text-(--color-rail-hover-foreground)"
              : "text-(--color-muted) hover:bg-(--color-panel) hover:text-(--color-text)",
          )}
        >
          {theme === "dark" ? (
            <Sun size={16} aria-hidden="true" />
          ) : (
            <Moon size={16} aria-hidden="true" />
          )}
        </button>
      </TooltipTrigger>
      <TooltipContent side={side}>{label}</TooltipContent>
    </Tooltip>
  );
}
