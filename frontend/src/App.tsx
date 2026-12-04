/** 应用外壳：可收起的侧边栏 + 页面路由（ChatGPT 风格浅色）。 */

import { lazy, Suspense, useEffect, useState } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import {
  Clapperboard,
  Flame,
  LayoutDashboard,
  Library,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
} from "lucide-react";
import TasksPage from "./pages/TasksPage";
import SettingsPage from "./pages/SettingsPage";
import WorkbenchPage from "./pages/WorkbenchPage";
import { APP_VERSION } from "./lib/version";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { Spinner } from "./components/States";

// 报告详情依赖 markdown 渲染，按需加载避免拖大首屏包体
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const TrendingPage = lazy(() => import("./pages/TrendingPage"));
const LibraryPage = lazy(() => import("./pages/LibraryPage"));
const VideoPage = lazy(() => import("./pages/VideoPage"));
const ProjectPage = lazy(() => import("./pages/ProjectPage"));
const ReviewPage = lazy(() => import("./pages/ReviewPage"));
const TaskDetailPage = lazy(() => import("./pages/TaskDetailPage"));

const nav = [
  { to: "/", label: "工作台", icon: LayoutDashboard, end: true },
  { to: "/trending", label: "热播榜", icon: Flame },
  { to: "/library", label: "爆款库", icon: Library },
  { to: "/settings", label: "设置", icon: Settings },
];

const COLLAPSE_KEY = "dt-sidebar-collapsed";

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === "1";
  } catch {
    return false;
  }
}

function SidebarLogo() {
  // 资源缺失或加载失败时回退内置图标，避免侧边栏出现破图
  const [failed, setFailed] = useState(false);
  if (failed) {
    return <Clapperboard size={20} className="text-(--color-text)" />;
  }
  return (
    <img
      src="/logo.svg"
      alt=""
      className="size-5 rounded-md object-contain"
      onError={() => setFailed(true)}
    />
  );
}

export default function App() {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const location = useLocation();
  const inWorkbench = /^\/(tasks|reports|projects|videos)(\/|$)/.test(location.pathname);
  const inReview = /^\/tasks\/\d+\/review\/?$/.test(location.pathname);

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0");
    } catch {
      /* 存储不可用不影响主界面渲染 */
    }
  }, [collapsed]);

  return (
    <div className="flex h-full">
      <aside
        className={`flex ${collapsed ? "w-14" : "w-60"} ${inReview ? "max-sm:hidden" : ""} shrink-0 flex-col border-r border-(--color-border) bg-(--color-panel) transition-[width] duration-200`}
      >
        <div
          className={
            collapsed
              ? "flex flex-col items-center gap-2 py-4"
              : "flex items-center justify-between px-5 py-4"
          }
        >
          {!collapsed && (
            <div className="flex items-center gap-2">
              <SidebarLogo />
              <span className="text-[15px] font-semibold tracking-tight">DramaTear</span>
            </div>
          )}
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={() => setCollapsed((value) => !value)}
                aria-label={collapsed ? "展开侧边栏" : "收起侧边栏"}
                className="text-(--color-muted) hover:text-(--color-text)"
              >
                {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">
              {collapsed ? "展开侧边栏" : "收起侧边栏"}
            </TooltipContent>
          </Tooltip>
        </div>

        <nav className="flex-1 p-2">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              title={collapsed ? label : undefined}
              className={({ isActive }) => {
                const active =
                  isActive || (to === "/" && inWorkbench);
                return `relative mb-1 flex items-center ${collapsed ? "justify-center" : "gap-2"} rounded-lg px-3 py-2 text-sm ${
                  active
                    ? "bg-(--color-panel2) font-medium text-(--color-text)"
                    : "text-(--color-muted) hover:bg-(--color-panel2) hover:text-(--color-text)"
                }`;
              }}
            >
              <Icon size={18} />
              {!collapsed && label}
            </NavLink>
          ))}
        </nav>

        <div
          className={`mt-auto shrink-0 py-4 text-[11px] text-(--color-muted) ${
            collapsed ? "text-center" : "px-5"
          }`}
        >
          v{APP_VERSION}
        </div>
      </aside>

      <main className="min-w-0 flex-1 overflow-hidden">
        <Suspense
          fallback={
            <div className="flex h-full items-center justify-center gap-2 text-sm text-(--color-muted)">
              <Spinner />
              加载中
            </div>
          }
        >
          <Routes>
            <Route path="/" element={<WorkbenchPage />} />
            <Route path="/videos/:id" element={<VideoPage />} />
            <Route path="/projects/:id" element={<ProjectPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/tasks/:id/review" element={<ReviewPage />} />
            <Route path="/tasks/:id" element={<TaskDetailPage />} />
            <Route path="/trending" element={<TrendingPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/reports/:showId" element={<ReportsPage />} />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/library/:showId" element={<LibraryPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route
              path="*"
              element={
                <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-(--color-muted)">
                  <p>页面不存在</p>
                  <Button variant="outline" asChild>
                    <NavLink to="/">返回工作台</NavLink>
                  </Button>
                </div>
              }
            />
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}
