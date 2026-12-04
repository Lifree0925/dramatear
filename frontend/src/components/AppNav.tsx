import { Flame, LayoutDashboard, Library, Settings, type LucideIcon } from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

export const primaryNav: NavItem[] = [
  { to: "/", label: "工作台", icon: LayoutDashboard },
  { to: "/library", label: "爆款库", icon: Library },
  { to: "/trending", label: "热播榜", icon: Flame },
];

export const settingsNav: NavItem = {
  to: "/settings",
  label: "设置",
  icon: Settings,
};

export function isNavActive(pathname: string, to: string): boolean {
  if (to === "/") {
    return (
      pathname === "/" ||
      /^\/(projects|videos|tasks)(\/|$)/.test(pathname)
    );
  }
  if (to === "/library") {
    return pathname.startsWith("/library") || pathname.startsWith("/reports");
  }
  return pathname.startsWith(to);
}
