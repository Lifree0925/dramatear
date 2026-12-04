/** 任务产物区：分集切换与产物入口；产物内容收进可关闭的统一浮层。 */

import { useState } from "react";
import {
  Clapperboard,
  LayoutGrid,
  ListOrdered,
  Play,
  Route,
  Sparkles,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type {
  AnchorItem,
  ProjectCardsState,
  TaskDetailProject,
  TaskDetailVideo,
} from "../../api/artifacts";
import { EmptyState } from "../States";
import { Tag } from "../Tag";
import { AnchorLibraryCard } from "./AnchorLibraryCard";
import { L1CardsCard } from "./L1CardsCard";
import { L2Card } from "./L2Card";
import { ProjectL3Card, ProjectL4Card } from "./ProjectCards";
import { VideoPlayerCard } from "./VideoPlayerCard";

type PanelKey =
  | "video"
  | "anchors"
  | "l1"
  | "l2"
  | "l3"
  | "l4";

interface PanelDef {
  key: PanelKey;
  label: string;
  icon: LucideIcon;
}

const VIDEO_PANELS: PanelDef[] = [
  { key: "video", label: "视频", icon: Play },
  { key: "anchors", label: "锚点库", icon: Users },
  { key: "l1", label: "L1 场景卡", icon: LayoutGrid },
  { key: "l2", label: "L2 集卡", icon: ListOrdered },
];

const PROJECT_PANELS: PanelDef[] = [
  { key: "l3", label: "L3 弧卡", icon: Route },
  { key: "l4", label: "L4 全剧卡", icon: Sparkles },
];

export function EpisodePanels({
  videos,
  currentVideo,
  onSelectVideo,
  anchors,
  project,
  projectCards,
}: {
  videos: TaskDetailVideo[];
  currentVideo: TaskDetailVideo | null;
  onSelectVideo: (videoId: number) => void;
  anchors: AnchorItem[];
  project: TaskDetailProject | null;
  projectCards: ProjectCardsState | null;
}) {
  const [open, setOpen] = useState(false);
  // 关闭后保留最近一次选择：浮层退场动画期间内容不闪空
  const [panel, setPanel] = useState<PanelKey | null>(null);

  if (!currentVideo) {
    return <EmptyState icon={Clapperboard} title="暂无视频产物" />;
  }

  const panels = project
    ? [...VIDEO_PANELS, ...PROJECT_PANELS]
    : VIDEO_PANELS;
  const panelDef = panels.find((item) => item.key === panel) ?? null;

  return (
    // contain 避免入口最小宽度把外层滚动容器撑开，窄屏由入口行自己横向滚动
    <section className="space-y-3 [contain:inline-size]">
      {videos.length > 1 && (
        <Tabs
          value={String(currentVideo.id)}
          onValueChange={(value) => onSelectVideo(Number(value))}
        >
          <div className="overflow-x-auto">
            <TabsList variant="line" className="w-fit">
              {videos.map((video) => (
                <TabsTrigger key={video.id} value={String(video.id)}>
                  {video.ep_no != null ? `EP${video.ep_no}` : video.title}
                </TabsTrigger>
              ))}
            </TabsList>
          </div>
        </Tabs>
      )}

      {/* 入口固定一排：轨道下限 8rem，窄屏横向滚动而不是压扁换行 */}
      <div className={`grid ${project ? "grid-cols-[repeat(6,minmax(8rem,1fr))]" : "grid-cols-[repeat(4,minmax(8rem,1fr))]"} gap-2 overflow-x-auto pb-1`}>
        {panels.map((item) => {
          const Icon = item.icon;
          const stat = panelStat(item.key, currentVideo, projectCards);

          return (
            <button
              key={item.key}
              type="button"
              onClick={() => {
                setPanel(item.key);
                setOpen(true);
              }}
              className="flex min-w-32 cursor-pointer items-center gap-3 rounded-xl border border-(--color-border) bg-(--color-panel) p-3 text-left transition-colors hover:bg-(--color-panel2) focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none"
            >
              <Icon className="size-5 shrink-0 text-(--color-muted)" />
              <span className="min-w-0">
                <span className="block text-sm font-medium">{item.label}</span>
                {stat && (
                  <span className="block text-xs text-(--color-muted)">
                    {stat}
                  </span>
                )}
              </span>
            </button>
          );
        })}
      </div>

      <Dialog open={open && panelDef != null} onOpenChange={setOpen}>
        <DialogContent
          showCloseButton={false}
          className="flex h-[70vh] w-full flex-col gap-3 p-4 sm:max-w-4xl"
        >
          {panelDef && (
            <>
              <DialogHeader className="flex-row flex-wrap items-center gap-2 pr-10">
                <DialogTitle>{panelDef.label}</DialogTitle>
                {currentVideo.ep_no != null && (
                  <Badge variant="secondary">EP{currentVideo.ep_no}</Badge>
                )}
                {panelDef.key === "l1" &&
                  currentVideo.l1_ep != null &&
                  currentVideo.ep_no != null &&
                  currentVideo.l1_ep !== currentVideo.ep_no && (
                    <Badge variant="outline">L1 生成集号 EP{currentVideo.l1_ep}</Badge>
                  )}
                <PanelHeader
                  panel={panelDef.key}
                  video={currentVideo}
                  projectCards={projectCards}
                />
                <DialogClose asChild>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    className="absolute top-2 right-2"
                    aria-label="关闭"
                    title="关闭"
                  >
                    <X />
                  </Button>
                </DialogClose>
              </DialogHeader>

              <div
                className={
                  panelDef.key === "video"
                    ? "flex min-h-0 flex-1 items-center justify-center"
                    : "min-h-0 flex-1 overflow-y-auto p-0.5"
                }
              >
                {panelDef.key === "video" && (
                  <VideoPlayerCard
                    key={currentVideo.id}
                    video={currentVideo}
                  />
                )}
                {panelDef.key === "anchors" && (
                  <AnchorLibraryCard video={currentVideo} />
                )}
                {panelDef.key === "l1" && (
                  <L1CardsCard video={currentVideo} anchors={anchors} />
                )}
                {panelDef.key === "l2" && <L2Card video={currentVideo} />}
                {panelDef.key === "l3" && project && (
                  <ProjectL3Card
                    projectId={project.id}
                    available={projectCards?.has_l3 === true}
                  />
                )}
                {panelDef.key === "l4" && project && (
                  <ProjectL4Card
                    projectId={project.id}
                    available={projectCards?.has_l4 === true}
                  />
                )}
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </section>
  );
}

/** 入口框内的一行统计：只使用视频详情已有字段，取不到就不展示。 */
function panelStat(
  panel: PanelKey,
  video: TaskDetailVideo,
  projectCards: ProjectCardsState | null,
): string | null {
  switch (panel) {
    case "video":
      return video.ep_no != null ? `EP${video.ep_no}` : video.title;
    case "anchors": {
      if (video.has_anchors !== true) return "未生成";
      const count = video.anchor_count;
      return count != null ? `角色 ${count}` : null;
    }
    case "l1":
      if (video.has_l1 !== true) return "未生成";
      return video.l1_count != null ? `${video.l1_count} 张卡` : null;
    case "l2":
      if (video.has_l2 !== true) return "未生成";
      return video.ep_no != null ? `EP${video.ep_no} · 节拍表` : "节拍表";
    case "l3":
      return projectCards?.has_l3 === true ? "债账本 · 信息差" : "未生成";
    case "l4":
      return projectCards?.has_l4 === true ? "引擎 · 借鉴清单" : "未生成";
  }
}

/** 浮层顶栏统计：各层数据在详情视频对象里，无需额外请求。 */
function PanelHeader({
  panel,
  video,
  projectCards,
}: {
  panel: PanelKey;
  video: TaskDetailVideo;
  projectCards: ProjectCardsState | null;
}) {
  switch (panel) {
    case "video":
      return null;
    case "anchors": {
      const count = video.anchor_count || 0;
      return (
        <>
          <Badge variant="secondary">角色 {count}</Badge>
          {video.has_anchors !== true && <Tag tone="warning">未生成</Tag>}
        </>
      );
    }
    case "l1":
      return (
        <>
          {video.l1_count != null && (
            <Badge variant="secondary">{video.l1_count} 张卡</Badge>
          )}
          {video.has_l1 !== true && <Tag tone="neutral">未生成</Tag>}
        </>
      );
    case "l2":
      return video.has_l2 !== true ? <Tag tone="neutral">未生成</Tag> : null;
    case "l3":
      return projectCards?.has_l3 === true ? null : (
        <Tag tone="neutral">未生成</Tag>
      );
    case "l4":
      return projectCards?.has_l4 === true ? null : (
        <Tag tone="neutral">未生成</Tag>
      );
  }
}
