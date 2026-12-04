import { useState } from "react";
import { Clapperboard } from "lucide-react";

/** 资源缺失或加载失败时回退内置图标，避免品牌区出现破图。 */
export function BrandMark({ size = 20, className }: { size?: number; className?: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) {
    return <Clapperboard size={size} className={className} />;
  }
  return (
    <img
      src="/logo.svg"
      alt=""
      className={className}
      style={{ width: size, height: size }}
      onError={() => setFailed(true)}
    />
  );
}
