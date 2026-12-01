import { useState, type InputHTMLAttributes, type ReactNode } from "react";
import { Eye, EyeOff } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";

export function Field({
  label,
  htmlFor,
  children,
}: {
  label: string;
  htmlFor?: string;
  children: ReactNode;
}) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={htmlFor} className="text-xs font-medium text-(--color-muted)">
        {label}
      </Label>
      {children}
    </div>
  );
}

export function SecretInput({
  className,
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const [visible, setVisible] = useState(false);
  const actionLabel = visible ? "隐藏 API Key" : "显示 API Key";

  return (
    <div className="relative">
      <Input
        {...props}
        type={visible ? "text" : "password"}
        className={cn("pr-9", className)}
      />
      <Tooltip>
        <TooltipTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            onClick={() => setVisible((value) => !value)}
            aria-label={actionLabel}
            className="absolute top-1/2 right-1 -translate-y-1/2 text-(--color-muted) hover:text-(--color-text)"
          >
            {visible ? <EyeOff /> : <Eye />}
          </Button>
        </TooltipTrigger>
        <TooltipContent side="left">{actionLabel}</TooltipContent>
      </Tooltip>
    </div>
  );
}
