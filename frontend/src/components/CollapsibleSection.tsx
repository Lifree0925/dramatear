import { useId, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";

interface CollapsibleSectionProps {
  title: string;
  badge?: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}

export function CollapsibleSection({
  title,
  badge,
  open,
  onToggle,
  children,
}: CollapsibleSectionProps) {
  const contentId = useId();

  return (
    <Card className="gap-0 p-0">
      <Button
        type="button"
        variant="ghost"
        onClick={onToggle}
        aria-expanded={open}
        aria-controls={contentId}
        className="h-auto w-full justify-between rounded-none px-5 py-4 hover:bg-(--color-panel)"
      >
        <span className="flex items-center gap-2 text-sm font-medium">
          {title}
          {badge && (
            <Badge variant="secondary" className="font-normal text-(--color-muted)">
              {badge}
            </Badge>
          )}
        </span>
        <ChevronDown
          size={16}
          className={`shrink-0 text-(--color-muted) transition-transform ${open ? "rotate-180" : ""}`}
        />
      </Button>
      {open && (
        <>
          <Separator />
          <div id={contentId} className="px-5 py-5">
            {children}
          </div>
        </>
      )}
    </Card>
  );
}
