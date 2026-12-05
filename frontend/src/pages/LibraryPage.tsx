/** 爆款库页：本地剧集连续播放 + 已入库（approved）拆解报告列表。 */

import {
  Fragment,
  useEffect,
  useMemo,
  useRef,
  useState,
  type SyntheticEvent,
} from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { Dialog as DialogPrimitive } from "radix-ui";
import {
  ArrowLeft,
  ChevronRight,
  Clapperboard,
  FileText,
  FolderOpen,
  Library,
  Maximize,
  Maximize2,
  Minimize,
  Pause,
  Play,
  Search,
  SearchX,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { getJson } from "../api/client";
import { useProjects } from "../api/projects";
import {
  useRejectShow,
  useShow,
  useShows,
  type ShowListItem,
} from "../api/reports";
import { useVideos, type Video, type VideoSourceType } from "../api/videos";
import { ShowDetailView } from "../components/ShowViews";
import { ReportMarkdown } from "../components/ReportMarkdown";
import { PageShell } from "../components/PageShell";
import { Tag } from "../components/Tag";
import {
  EmptyState,
  ErrorNotice,
  ListSkeleton,
  Spinner,
} from "../components/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { errorMessage, formatDateTime } from "../lib/format";
import { formatDuration, mediaUrl } from "../lib/media";
import { cn } from "@/lib/utils";

const SOURCE_LABELS: Record<VideoSourceType, string> = {
  url: "链接下载",
  local: "本地导入",
};

interface PlaylistGroup {
  key: string;
  title: string;
  videos: Video[];
  latestId: number;
}

interface ReportLookup {
  byVideo: Map<number, ShowListItem>;
  byProject: Map<number, ShowListItem>;
}

interface ResumePoint {
  time: number;
  play: boolean;
}

export default function LibraryPage() {
  const { showId } = useParams<{ showId: string }>();

  if (showId !== undefined) {
    const id = Number(showId);
    if (!Number.isInteger(id) || id <= 0) return <Navigate to="/library" replace />;
    return <ShowDetailView showId={id} backTo="/library" />;
  }

  return <LibraryList />;
}

function LibraryList() {
  const [reportsOpen, setReportsOpen] = useState(false);
  // 详情目标由页面持有，播放器里的报告按钮可直接打开对应报告详情
  const [reportShowId, setReportShowId] = useState<number | null>(null);

  const videosQuery = useVideos();
  const projectsQuery = useProjects();
  // 关联与计数用全量报告；浮层内的关键词只过滤浮层列表
  const allShowsQuery = useShows("", "approved");
  const videos = useMemo(() => videosQuery.data ?? [], [videosQuery.data]);
  const approvedShows = useMemo(
    () => allShowsQuery.data ?? [],
    [allShowsQuery.data],
  );

  const projectTitles = useMemo(
    () =>
      new Map(
        (projectsQuery.data ?? []).map((project) => [project.id, project.title]),
      ),
    [projectsQuery.data],
  );
  const groups = useMemo(
    () => buildPlaylistGroups(videos, projectTitles),
    [videos, projectTitles],
  );
  const episodeCount = useMemo(
    () => groups.reduce((total, group) => total + group.videos.length, 0),
    [groups],
  );
  const reportLookup = useMemo(
    () => buildReportLookup(approvedShows),
    [approvedShows],
  );
  const reportFor = (video: Video) =>
    reportLookup.byVideo.get(video.id) ??
    (video.project_id != null
      ? reportLookup.byProject.get(video.project_id)
      : undefined);

  const ready = !videosQuery.isPending && !allShowsQuery.isPending;
  const summary = [
    episodeCount > 0 ? `${episodeCount} 集` : null,
    approvedShows.length > 0 ? `${approvedShows.length} 份报告` : null,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <PageShell
      title="爆款库"
      description={ready ? summary || undefined : undefined}
    >
      <div className="space-y-9">
        <section aria-label="拆解报告">
          <Card className="gap-0 p-0">
            <button
              type="button"
              aria-haspopup="dialog"
              onClick={() => {
                setReportShowId(null);
                setReportsOpen(true);
              }}
              className="group flex w-full items-center gap-3 px-4 py-3.5 text-left transition-colors hover:bg-(--color-panel)/70 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:ring-inset focus-visible:outline-none sm:px-5"
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-(--color-panel) text-(--color-muted) transition-colors group-hover:text-(--color-text)">
                <FileText size={17} aria-hidden="true" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium">拆解报告</span>
                <span className="mt-0.5 block text-[11px] text-(--color-muted)">
                  {allShowsQuery.isPending
                    ? "读取中…"
                    : `已入库 ${approvedShows.length} 份`}
                </span>
              </span>
              <ChevronRight
                size={16}
                aria-hidden="true"
                className="shrink-0 text-(--color-muted) transition-transform duration-200 group-hover:translate-x-0.5"
              />
            </button>
          </Card>
        </section>

        <section className="space-y-3" aria-labelledby="library-episodes-title">
          <h2
            id="library-episodes-title"
            className="text-sm font-semibold tracking-[-0.01em]"
          >
            本地剧集
          </h2>

          {videosQuery.isPending ? (
            <ListSkeleton rows={2} />
          ) : videosQuery.isError ? (
            <ErrorNotice
              message={errorMessage(videosQuery.error)}
              onRetry={() => void videosQuery.refetch()}
            />
          ) : episodeCount === 0 ? (
            <EmptyState
              icon={Clapperboard}
              title="暂无可播放的剧集"
              action={
                <Button variant="outline" asChild>
                  <Link to="/trending">去热播榜下载</Link>
                </Button>
              }
            />
          ) : (
            <LocalEpisodePlayer
              groups={groups}
              reportFor={reportFor}
              onOpenReport={(showId) => {
                setReportShowId(showId);
                setReportsOpen(true);
              }}
            />
          )}
        </section>
      </div>

      <LibraryReportsDialog
        open={reportsOpen}
        onOpenChange={(open) => {
          setReportsOpen(open);
          if (!open) setReportShowId(null);
        }}
        detailId={reportShowId}
        onSelectReport={setReportShowId}
        onBack={() => setReportShowId(null)}
      />
    </PageShell>
  );
}

function LocalEpisodePlayer({
  groups,
  reportFor,
  onOpenReport,
}: {
  groups: PlaylistGroup[];
  reportFor: (video: Video) => ShowListItem | undefined;
  onOpenReport: (showId: number) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const expandedVideoRef = useRef<HTMLVideoElement>(null);
  const playerRef = useRef<HTMLDivElement>(null);
  const inlineStageRef = useRef<HTMLDivElement>(null);
  const expandedStageRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const feedbackTimer = useRef<number | null>(null);
  // 原生 <video> 在同一元素内换 src 时保留音量与静音，显式记录以便恢复
  const mediaPrefs = useRef({ volume: 1, muted: false });
  // 页面播放器与放大浮层各有一个 video；进度和播放状态在这里统一后互相接续
  const playedRef = useRef(0);
  const playingRef = useRef(false);
  // 点选集只是换片源，不能算用户已开始播放；播放键触发 onPlay 后才允许自动续播
  const userStartedRef = useRef(false);
  const inlineResume = useRef<ResumePoint | null>(null);
  const overlayResume = useRef<ResumePoint | null>(null);
  const [currentId, setCurrentId] = useState<number | null>(null);
  const [ended, setEnded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [timing, setTiming] = useState({ played: 0, duration: 0 });
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [volume, setVolume] = useState(1);
  // 哪个播放器正处于全屏，控制条据此切换图标并撑满屏幕
  const [fullscreenOwner, setFullscreenOwner] = useState<
    "inline" | "expanded" | null
  >(null);
  const [revealFeedback, setRevealFeedback] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  // 默认全部收起，只展示项目名与集数；正在播放的组自动展开且不可收起
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(
    () => new Set(),
  );

  // 分组数据就绪后全部收进折叠集合；用户已展开的组在 groups 不变时不受影响
  useEffect(() => {
    if (groups.length === 0) return;
    setCollapsedGroups((previous) => {
      const next = new Set(previous);
      for (const group of groups) next.add(group.key);
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [groups.length]);

  const currentVideo = useMemo(() => {
    if (currentId === null) return null;
    for (const group of groups) {
      const video = group.videos.find((item) => item.id === currentId);
      if (video) return video;
    }
    return null;
  }, [groups, currentId]);

  const currentGroup = useMemo(() => {
    if (currentId === null) return null;
    return (
      groups.find((group) =>
        group.videos.some((video) => video.id === currentId),
      ) ?? null
    );
  }, [groups, currentId]);

  // 开始播放某组后自动展开该组，保证当前集可见
  useEffect(() => {
    if (currentGroup === null) return;
    setCollapsedGroups((previous) => {
      if (!previous.has(currentGroup.key)) return previous;
      const next = new Set(previous);
      next.delete(currentGroup.key);
      return next;
    });
  }, [currentGroup]);

  // 只在本组内续播；到组末即停止，避免自动跳到另一部剧
  const nextVideo = useMemo(() => {
    if (currentGroup === null || currentId === null) return null;
    const index = currentGroup.videos.findIndex((video) => video.id === currentId);
    if (index < 0) return null;
    return currentGroup.videos[index + 1] ?? null;
  }, [currentGroup, currentId]);

  const applyPrefs = (element: HTMLVideoElement) => {
    element.volume = mediaPrefs.current.volume;
    element.muted = mediaPrefs.current.muted;
  };

  const changeVideo = (id: number) => {
    // 换集后旧进度不再适用，避免关闭浮层时把旧时间 seek 到新集
    playedRef.current = 0;
    setEnded(false);
    setFailed(false);
    setCurrentId(id);
  };

  useEffect(() => {
    if (currentId === null) return;
    if (expanded) {
      // 浮层接管播放，底层 video 只跟随换源，避免两路声音
      videoRef.current?.pause();
      return;
    }
    const element = videoRef.current;
    if (element === null) return;
    const resume = inlineResume.current;
    if (resume !== null) {
      applyPrefs(element);
      if (element.readyState >= 1) {
        inlineResume.current = null;
        if (resume.time > 0) element.currentTime = resume.time;
        playedRef.current = resume.time;
        setTiming((previous) => ({ ...previous, played: resume.time }));
        if (resume.play) void element.play().catch(() => {});
        else element.pause();
      }
      // 元数据未就绪时交给 onLoadedMetadata 完成 seek 后再播放
      return;
    }
    setTiming({ played: 0, duration: 0 });
    playedRef.current = 0;
    applyPrefs(element);
    // 点选集保持暂停等待播放键；只有播完自动续集才继承已开始的播放
    if (userStartedRef.current) {
      void element.play().catch(() => {
        // 被浏览器策略拦截时保留原生控件，由用户手动继续
      });
    }
  }, [currentId, expanded]);

  useEffect(() => {
    const container = listRef.current;
    if (currentId === null || container === null) return;
    const row = container.querySelector<HTMLElement>(
      `[data-episode-id="${currentId}"]`,
    );
    if (row === null) return;
    // 只滚动剧集列表本身，避免自动续播时把页面从播放器位置拉走
    const top = row.offsetTop;
    const bottom = top + row.offsetHeight;
    if (top < container.scrollTop) {
      container.scrollTop = top;
    } else if (bottom > container.scrollTop + container.clientHeight) {
      container.scrollTop = bottom - container.clientHeight;
    }
  }, [currentId, collapsedGroups]);

  const toggleGroup = (key: string) => {
    // 正在播放的组不允许收起，保证当前集始终可见
    if (currentGroup !== null && key === currentGroup.key) return;
    setCollapsedGroups((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const openExpanded = () => {
    if (currentVideo === null) return;
    overlayResume.current = {
      time: playedRef.current,
      play: playingRef.current,
    };
    videoRef.current?.pause();
    setExpanded(true);
  };

  const closeExpanded = () => {
    // 先记下浮层里的进度/播放状态，再暂停并交还给页面播放器
    inlineResume.current = {
      time: playedRef.current,
      play: playingRef.current,
    };
    expandedVideoRef.current?.pause();
    setExpanded(false);
  };

  const selectVideo = (video: Video, fromOverlay = false) => {
    // 移动端列表在播放器下方，选中后把播放器带回视口；桌面同屏无需滚动
    if (!fromOverlay && window.innerWidth < 1024) {
      playerRef.current?.scrollIntoView({ block: "nearest" });
    }
    if (video.id === currentId) return;
    // 用户主动换集只选中不播放，需再按播放键；同时清掉旧播放状态
    userStartedRef.current = false;
    playingRef.current = false;
    setPlaying(false);
    overlayResume.current = null;
    changeVideo(video.id);
  };

  const handleEnded = () => {
    playingRef.current = false;
    setPlaying(false);
    if (nextVideo !== null) {
      // 自动续集是上一集播放的延续，继承用户已开始的播放
      userStartedRef.current = true;
      overlayResume.current = null;
      changeVideo(nextVideo.id);
    } else {
      setEnded(true);
    }
  };

  const handlePlay = () => {
    userStartedRef.current = true;
    playingRef.current = true;
    setPlaying(true);
    setEnded(false);
  };

  const handlePause = (event: SyntheticEvent<HTMLVideoElement>) => {
    playingRef.current = false;
    setPlaying(false);
    const played = event.currentTarget.currentTime;
    playedRef.current = played;
    setTiming((previous) => ({ ...previous, played }));
  };

  const handleVolumeChange = (event: SyntheticEvent<HTMLVideoElement>) => {
    const { volume: nextVolume, muted: nextMuted } = event.currentTarget;
    mediaPrefs.current = { volume: nextVolume, muted: nextMuted };
    setVolume(nextVolume);
    setMuted(nextMuted);
  };

  const handleTimeUpdate = (event: SyntheticEvent<HTMLVideoElement>) => {
    const played = event.currentTarget.currentTime;
    playedRef.current = played;
    setTiming((previous) => ({ ...previous, played }));
  };

  // Esc 或系统手势退出全屏不会经过按钮，状态以浏览器事件为准
  useEffect(() => {
    const syncFullscreen = () => {
      const element = document.fullscreenElement;
      setFullscreenOwner(
        element === null
          ? null
          : element === inlineStageRef.current
            ? "inline"
            : element === expandedStageRef.current
              ? "expanded"
              : null,
      );
    };
    document.addEventListener("fullscreenchange", syncFullscreen);
    return () =>
      document.removeEventListener("fullscreenchange", syncFullscreen);
  }, []);

  useEffect(
    () => () => {
      if (feedbackTimer.current !== null) {
        window.clearTimeout(feedbackTimer.current);
      }
    },
    [],
  );

  // 同一时刻只有一个播放器在播放，控制条按浮层开关路由到对应 video
  const activeVideoElement = () =>
    expanded ? expandedVideoRef.current : videoRef.current;

  const togglePlay = () => {
    const element = activeVideoElement();
    if (element === null) return;
    if (element.paused) void element.play().catch(() => {});
    else element.pause();
  };

  const seekTo = (time: number) => {
    const element = activeVideoElement();
    if (element === null) return;
    const limit = Number.isFinite(element.duration) ? element.duration : time;
    const target = Math.max(0, Math.min(time, limit));
    element.currentTime = target;
    playedRef.current = target;
    setTiming((previous) => ({ ...previous, played: target }));
    setEnded(false);
  };

  const toggleMute = () => {
    const nextMuted = !mediaPrefs.current.muted;
    mediaPrefs.current.muted = nextMuted;
    setMuted(nextMuted);
    const element = activeVideoElement();
    if (element !== null) element.muted = nextMuted;
  };

  const changeVolume = (value: number) => {
    const nextVolume = Math.max(0, Math.min(1, value));
    const unmute = nextVolume > 0 && mediaPrefs.current.muted;
    mediaPrefs.current.volume = nextVolume;
    if (unmute) mediaPrefs.current.muted = false;
    setVolume(nextVolume);
    if (unmute) setMuted(false);
    const element = activeVideoElement();
    if (element !== null) {
      element.volume = nextVolume;
      if (unmute) element.muted = false;
    }
  };

  const toggleFullscreen = () => {
    if (document.fullscreenElement !== null) {
      void document.exitFullscreen().catch(() => {});
      return;
    }
    const stage = expanded ? expandedStageRef.current : inlineStageRef.current;
    if (stage === null) return;
    void stage.requestFullscreen().catch(() => {});
  };

  const showRevealFeedback = (message: string) => {
    setRevealFeedback(message);
    if (feedbackTimer.current !== null) {
      window.clearTimeout(feedbackTimer.current);
    }
    feedbackTimer.current = window.setTimeout(() => {
      setRevealFeedback(null);
      feedbackTimer.current = null;
    }, 1800);
  };

  const revealVideoFile = async () => {
    if (currentVideo === null) return;
    try {
      // 列表接口不含 file_path，再取一次详情；数据在本地，开销可忽略
      const detail = await getJson<{ file_path?: string }>(
        `/videos/${currentVideo.id}`,
      );
      const path = detail.file_path?.trim();
      if (!path) {
        showRevealFeedback("文件不存在");
        return;
      }
      if (isTauri()) {
        await invoke("reveal_in_folder", { path });
      } else {
        // 浏览器模式没有资源管理器，复制路径作为可用的降级
        await navigator.clipboard.writeText(path);
        showRevealFeedback("已复制路径");
      }
    } catch {
      showRevealFeedback(isTauri() ? "打开失败" : "复制失败");
    }
  };

  const handleInlineLoadedMetadata = (event: SyntheticEvent<HTMLVideoElement>) => {
    const element = event.currentTarget;
    applyPrefs(element);
    setFailed(false);
    const resume = inlineResume.current;
    // 关闭浮层后若元数据才就绪，在这里补上进度与播放
    if (resume !== null) {
      inlineResume.current = null;
      if (resume.time > 0) element.currentTime = resume.time;
      playedRef.current = resume.time;
      setTiming({
        played: resume.time,
        duration: Number.isFinite(element.duration) ? element.duration : 0,
      });
      if (resume.play) void element.play().catch(() => {});
      return;
    }
    setTiming({
      played: element.currentTime,
      duration: Number.isFinite(element.duration) ? element.duration : 0,
    });
  };

  const handleExpandedLoadedMetadata = (
    event: SyntheticEvent<HTMLVideoElement>,
  ) => {
    const element = event.currentTarget;
    applyPrefs(element);
    setFailed(false);
    // 首次打开沿用页面进度与暂停/播放状态；浮层内换集则从头播放
    const resume = overlayResume.current;
    overlayResume.current = null;
    const startAt = resume?.time ?? 0;
    if (startAt > 0) element.currentTime = startAt;
    playedRef.current = startAt;
    setTiming({
      played: startAt,
      duration: Number.isFinite(element.duration) ? element.duration : 0,
    });
    // 打开浮层沿用页面播放状态；浮层内换集只在用户已开始播放（自动续集）时开播
    const shouldPlay = resume !== null ? resume.play : userStartedRef.current;
    if (shouldPlay) void element.play().catch(() => {});
  };

  const duration = timing.duration || currentVideo?.duration_s || 0;
  const episodeCount = groups.reduce(
    (total, group) => total + group.videos.length,
    0,
  );

  return (
    <>
      <div className="overflow-hidden rounded-xl border border-(--color-border) bg-(--color-surface) lg:grid lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
        <div ref={playerRef} className="flex min-w-0 flex-col">
          {currentVideo !== null && (
            <div className="flex items-start justify-between gap-3 px-4 pt-4 pb-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2 text-[11px] text-(--color-muted)">
                  <span className="font-mono font-medium text-(--color-accent)">
                    {episodeLabel(currentVideo)}
                  </span>
                  {currentGroup !== null && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="truncate">{currentGroup.title}</span>
                    </>
                  )}
                </div>
                <h3 className="mt-1 truncate text-[15px] font-medium">
                  {currentVideo.title}
                </h3>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                {ended && (
                  <Badge
                    variant="secondary"
                    className="bg-(--color-panel) text-(--color-muted)"
                  >
                    播放完毕
                  </Badge>
                )}
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      onClick={openExpanded}
                      aria-label="放大播放"
                      className="text-(--color-muted) hover:text-(--color-text)"
                    >
                      <Maximize2 />
                    </Button>
                  </TooltipTrigger>
                  <TooltipContent>放大播放</TooltipContent>
                </Tooltip>
              </div>
            </div>
          )}

          <div
            ref={inlineStageRef}
            className={cn(
              "flex min-w-0 flex-col",
              fullscreenOwner === "inline" && "h-full bg-black",
            )}
          >
            <div
              className={cn(
                "relative w-full overflow-hidden",
                currentVideo !== null
                  ? "bg-black"
                  : "min-h-64 flex-1 bg-(--color-panel) lg:min-h-[430px]",
                fullscreenOwner === "inline"
                  ? "min-h-0 flex-1"
                  : currentVideo !== null && "aspect-video",
              )}
            >
              {currentVideo !== null ? (
                <video
                  ref={(element) => {
                    videoRef.current = element;
                    if (element !== null) applyPrefs(element);
                  }}
                  src={mediaUrl(`/videos/${currentVideo.id}/file`)}
                  playsInline
                  preload="metadata"
                  aria-label={currentVideo.title}
                  className="h-full w-full object-contain"
                  onPlay={handlePlay}
                  onPause={handlePause}
                  onEnded={handleEnded}
                  onError={() => setFailed(true)}
                  onVolumeChange={handleVolumeChange}
                  onTimeUpdate={handleTimeUpdate}
                  onLoadedMetadata={handleInlineLoadedMetadata}
                />
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-3 bg-(--color-panel) text-(--color-muted)">
                  <Clapperboard size={30} strokeWidth={1.5} aria-hidden="true" />
                  <p className="text-sm">选择一集开始播放</p>
                </div>
              )}
            </div>

            {currentVideo !== null && (
              <>
                <PlayerControls
                  played={timing.played}
                  duration={duration}
                  playing={playing}
                  muted={muted}
                  volume={volume}
                  fullscreen={fullscreenOwner === "inline"}
                  feedback={revealFeedback}
                  onTogglePlay={togglePlay}
                  onSeek={seekTo}
                  onToggleMute={toggleMute}
                  onVolumeChange={changeVolume}
                  onToggleFullscreen={toggleFullscreen}
                  onReveal={() => void revealVideoFile()}
                />
                {failed && (
                  <p className="bg-black/90 px-3 pb-2 text-xs text-(--color-danger)">
                    视频加载失败
                  </p>
                )}
              </>
            )}
          </div>
        </div>

        <div className="flex min-w-0 flex-col border-t border-(--color-border) lg:min-h-0 lg:border-t-0 lg:border-l">
          <div className="flex items-center justify-between gap-3 border-b border-(--color-border) px-4 py-2.5">
            <h3 className="text-sm font-medium">剧集列表</h3>
            <span className="text-[11px] text-(--color-muted) tabular-nums">
              {episodeCount} 集
            </span>
          </div>
          <div
            ref={listRef}
            className="relative max-h-[430px] space-y-1 overflow-y-auto p-2 lg:max-h-[430px]"
          >
            {groups.map((group) => {
              const open = !collapsedGroups.has(group.key);
              const playing = currentGroup !== null && group.key === currentGroup.key;
              const panelId = `episode-group-${group.key}`;
              return (
                <div key={group.key}>
                  <button
                    type="button"
                    aria-expanded={open}
                    aria-controls={panelId}
                    aria-disabled={playing || undefined}
                    onClick={() => toggleGroup(group.key)}
                    className={cn(
                      "flex w-full items-center gap-2 rounded-lg px-2 pt-2 pb-1 text-left transition-colors focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none",
                      playing
                        ? "cursor-default"
                        : "hover:bg-(--color-panel)/60",
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate text-[11px] font-medium text-(--color-muted)">
                      {group.title}
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-(--color-muted) tabular-nums">
                      {group.videos.length} 集
                    </span>
                    <ChevronRight
                      size={12}
                      aria-hidden="true"
                      className={cn(
                        "shrink-0 text-(--color-muted) transition-transform duration-200",
                        open && "rotate-90",
                      )}
                    />
                  </button>
                  {open && (
                    <div id={panelId} className="space-y-1">
                      {group.videos.map((video) => (
                        <EpisodeRow
                          key={video.id}
                          video={video}
                          active={video.id === currentId}
                          report={reportFor(video)}
                          onSelect={() => selectVideo(video)}
                          onOpenReport={onOpenReport}
                        />
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      <DialogPrimitive.Root
        open={expanded}
        onOpenChange={(open) => {
          if (!open) closeExpanded();
        }}
      >
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0" />
          <DialogPrimitive.Content className="fixed inset-0 z-50 flex flex-col overflow-hidden bg-black text-white outline-none data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0 data-closed:zoom-out-95 lg:inset-4 lg:rounded-2xl lg:ring-1 lg:ring-white/10">
            <header className="flex shrink-0 items-center gap-3 border-b border-white/10 px-4 py-3">
              <div className="min-w-0 flex-1">
                <DialogPrimitive.Title className="truncate text-sm font-medium">
                  {currentVideo !== null ? currentVideo.title : "放大播放"}
                </DialogPrimitive.Title>
                <DialogPrimitive.Description className="sr-only">
                  放大播放视频并切换剧集
                </DialogPrimitive.Description>
                {currentVideo !== null && (
                  <p className="mt-0.5 flex items-center gap-1.5 text-[11px] text-white/50">
                    <span className="font-mono font-medium text-(--color-accent)">
                      {episodeLabel(currentVideo)}
                    </span>
                    {currentGroup !== null && (
                      <>
                        <span aria-hidden="true">·</span>
                        <span className="truncate">{currentGroup.title}</span>
                      </>
                    )}
                  </p>
                )}
              </div>
              <DialogPrimitive.Close asChild>
                <button
                  type="button"
                  aria-label="关闭放大播放"
                  className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg text-white/60 transition-colors hover:bg-white/10 hover:text-white focus-visible:ring-2 focus-visible:ring-white/40 focus-visible:outline-none"
                >
                  <X size={18} />
                </button>
              </DialogPrimitive.Close>
            </header>

            <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
              <div
                ref={expandedStageRef}
                className="flex min-h-0 flex-1 flex-col bg-black"
              >
                <div className="relative flex min-h-0 flex-1 items-center justify-center">
                  {currentVideo !== null ? (
                    <video
                      ref={(element) => {
                        expandedVideoRef.current = element;
                        if (element !== null) applyPrefs(element);
                      }}
                      src={mediaUrl(`/videos/${currentVideo.id}/file`)}
                      playsInline
                      preload="metadata"
                      aria-label={currentVideo.title}
                      className="h-full w-full object-contain"
                      onPlay={handlePlay}
                      onPause={handlePause}
                      onEnded={handleEnded}
                      onError={() => setFailed(true)}
                      onVolumeChange={handleVolumeChange}
                      onTimeUpdate={handleTimeUpdate}
                      onLoadedMetadata={handleExpandedLoadedMetadata}
                    />
                  ) : (
                    <p className="text-sm text-white/50">选择一集开始播放</p>
                  )}
                </div>

                {currentVideo !== null && (
                  <>
                    <PlayerControls
                      played={timing.played}
                      duration={duration}
                      playing={playing}
                      muted={muted}
                      volume={volume}
                      fullscreen={fullscreenOwner === "expanded"}
                      feedback={revealFeedback}
                      onTogglePlay={togglePlay}
                      onSeek={seekTo}
                      onToggleMute={toggleMute}
                      onVolumeChange={changeVolume}
                      onToggleFullscreen={toggleFullscreen}
                      onReveal={() => void revealVideoFile()}
                    />
                    {failed && (
                      <p className="bg-black px-3 pb-2 text-xs text-(--color-danger)">
                        视频加载失败
                      </p>
                    )}
                  </>
                )}
              </div>

              {currentGroup !== null && (
                <aside className="flex max-h-44 shrink-0 flex-col border-t border-white/10 lg:max-h-none lg:w-64 lg:border-t-0 lg:border-l">
                  <div className="flex shrink-0 items-center justify-between gap-2 border-b border-white/10 px-3 py-2.5">
                    <span className="min-w-0 truncate text-[12px] font-medium text-white/80">
                      {currentGroup.title}
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-white/40 tabular-nums">
                      {currentGroup.videos.length} 集
                    </span>
                  </div>
                  <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto p-1.5">
                    {currentGroup.videos.map((video) => (
                      <EpisodeRow
                        key={video.id}
                        video={video}
                        active={video.id === currentId}
                        report={reportFor(video)}
                        onSelect={() => selectVideo(video, true)}
                        onOpenReport={onOpenReport}
                        dark
                      />
                    ))}
                  </div>
                </aside>
              )}
            </div>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    </>
  );
}

const CONTROL_BUTTON_CLASS =
  "inline-flex size-8 shrink-0 items-center justify-center rounded-md text-white/75 transition-colors hover:bg-white/10 hover:text-white focus-visible:ring-2 focus-visible:ring-white/40 focus-visible:outline-none";

/** 页面播放器与放大浮层共用的自绘控制条；避开 WebView2 原生控件的下载按钮。 */
function PlayerControls({
  played,
  duration,
  playing,
  muted,
  volume,
  fullscreen,
  feedback,
  onTogglePlay,
  onSeek,
  onToggleMute,
  onVolumeChange,
  onToggleFullscreen,
  onReveal,
}: {
  played: number;
  duration: number;
  playing: boolean;
  muted: boolean;
  volume: number;
  fullscreen: boolean;
  feedback: string | null;
  onTogglePlay: () => void;
  onSeek: (time: number) => void;
  onToggleMute: () => void;
  onVolumeChange: (volume: number) => void;
  onToggleFullscreen: () => void;
  onReveal: () => void;
}) {
  const volumeValue = muted ? 0 : volume;
  return (
    <div className="relative flex shrink-0 items-center gap-2 bg-black/90 px-2.5 py-2">
      <button
        type="button"
        onClick={onTogglePlay}
        aria-label={playing ? "暂停" : "播放"}
        className={CONTROL_BUTTON_CLASS}
      >
        {playing ? (
          <Pause size={16} fill="currentColor" aria-hidden="true" />
        ) : (
          <Play size={16} fill="currentColor" aria-hidden="true" />
        )}
      </button>

      <span className="shrink-0 font-mono text-[11px] text-white/60 tabular-nums">
        {formatDuration(played)}
      </span>
      <input
        type="range"
        min={0}
        max={duration > 0 ? duration : 0}
        step={0.1}
        value={duration > 0 ? Math.min(played, duration) : 0}
        onChange={(event) => onSeek(Number(event.target.value))}
        disabled={duration <= 0}
        aria-label="播放进度"
        className="min-w-0 flex-1 cursor-pointer disabled:cursor-default"
        style={{ accentColor: "var(--color-accent-fill)" }}
      />
      <span className="shrink-0 font-mono text-[11px] text-white/60 tabular-nums">
        {formatDuration(duration)}
      </span>

      <button
        type="button"
        onClick={onToggleMute}
        aria-label={muted ? "取消静音" : "静音"}
        className={CONTROL_BUTTON_CLASS}
      >
        {muted || volume === 0 ? (
          <VolumeX size={16} aria-hidden="true" />
        ) : (
          <Volume2 size={16} aria-hidden="true" />
        )}
      </button>
      <input
        type="range"
        min={0}
        max={1}
        step={0.05}
        value={volumeValue}
        onChange={(event) => onVolumeChange(Number(event.target.value))}
        aria-label="音量"
        className="hidden w-16 cursor-pointer sm:block"
        style={{ accentColor: "var(--color-accent-fill)" }}
      />

      <button
        type="button"
        onClick={onToggleFullscreen}
        aria-label={fullscreen ? "退出全屏" : "全屏"}
        className={CONTROL_BUTTON_CLASS}
      >
        {fullscreen ? (
          <Minimize size={16} aria-hidden="true" />
        ) : (
          <Maximize size={16} aria-hidden="true" />
        )}
      </button>
      <button
        type="button"
        onClick={onReveal}
        aria-label="打开文件位置"
        className={CONTROL_BUTTON_CLASS}
      >
        <FolderOpen size={15} aria-hidden="true" />
      </button>

      {feedback !== null && (
        <span
          role="status"
          aria-live="polite"
          className="pointer-events-none absolute -top-8 right-2 rounded-md bg-white/15 px-2 py-1 text-[11px] text-white backdrop-blur-sm"
        >
          {feedback}
        </span>
      )}
    </div>
  );
}

function EpisodeRow({
  video,
  active,
  report,
  onSelect,
  onOpenReport,
  dark = false,
}: {
  video: Video;
  active: boolean;
  report: ShowListItem | undefined;
  onSelect: () => void;
  onOpenReport: (showId: number) => void;
  dark?: boolean;
}) {
  return (
    <div
      data-episode-id={video.id}
      className={cn(
        "flex items-center gap-0.5 rounded-lg",
        active && (dark ? "bg-white/10" : "bg-(--color-accent-soft)"),
      )}
    >
      <button
        type="button"
        onClick={onSelect}
        aria-current={active ? "true" : undefined}
        aria-label={`播放 ${episodeLabel(video)} ${video.title}`}
        className={cn(
          "flex min-w-0 flex-1 items-center gap-2.5 rounded-lg px-2 py-1.5 text-left transition-colors focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:outline-none",
          !active && (dark ? "hover:bg-white/5" : "hover:bg-(--color-panel)/60"),
        )}
      >
        <Badge
          variant="secondary"
          className={cn(
            "h-6 min-w-11 justify-center rounded-md px-1.5 font-mono text-[10px] tabular-nums",
            dark && !active && "bg-white/10 text-white/70",
            active && "bg-(--color-accent) text-(--color-on-accent)",
          )}
        >
          {episodeLabel(video)}
        </Badge>
        <span className="min-w-0 flex-1">
          <span
            className={cn(
              "block truncate text-[13px] font-medium",
              dark && "text-white/90",
            )}
          >
            {video.title}
          </span>
          <span
            className={cn(
              "mt-0.5 flex items-center gap-1 text-[11px]",
              dark ? "text-white/50" : "text-(--color-muted)",
            )}
          >
            <span className="tabular-nums">
              {formatDuration(video.duration_s)}
            </span>
            {report !== undefined && (
              <>
                <span aria-hidden="true">·</span>
                <span
                  className={
                    dark ? "text-emerald-400" : "text-(--color-success)"
                  }
                >
                  已拆解
                </span>
              </>
            )}
          </span>
        </span>
        {active && (
          <Play
            size={13}
            aria-hidden="true"
            fill="currentColor"
            className="shrink-0 text-(--color-accent)"
          />
        )}
      </button>
      {report !== undefined && (
        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              variant="ghost"
              size="icon-xs"
              onClick={() => onOpenReport(report.id)}
              aria-label={`查看《${report.title}》拆解报告`}
              className={cn(
                "mr-1 shrink-0",
                dark
                  ? "text-white/50 hover:bg-white/10 hover:text-white"
                  : "text-(--color-muted) hover:text-(--color-text)",
              )}
            >
              <FileText />
            </Button>
          </TooltipTrigger>
          <TooltipContent side="left">查看拆解报告</TooltipContent>
        </Tooltip>
      )}
    </div>
  );
}

function episodeLabel(video: Video): string {
  return video.ep_no != null ? `第${video.ep_no}集` : "单集";
}

/** 项目内按集号排序；未入项目的视频按来源分组，播放顺序与导入顺序一致。 */
function buildPlaylistGroups(
  videos: Video[],
  projectTitles: Map<number, string>,
): PlaylistGroup[] {
  const byProject = new Map<number, Video[]>();
  const bySource = new Map<VideoSourceType, Video[]>();

  for (const video of videos) {
    // 失败的下载没有可播放文件，不进入连播队列
    if (video.status === "failed") continue;
    if (video.project_id != null) {
      const bucket = byProject.get(video.project_id) ?? [];
      bucket.push(video);
      byProject.set(video.project_id, bucket);
    } else {
      const bucket = bySource.get(video.source_type) ?? [];
      bucket.push(video);
      bySource.set(video.source_type, bucket);
    }
  }

  const groups: PlaylistGroup[] = [];
  for (const [projectId, bucket] of byProject) {
    bucket.sort(
      (a, b) =>
        (a.ep_no ?? Number.MAX_SAFE_INTEGER) -
          (b.ep_no ?? Number.MAX_SAFE_INTEGER) || a.id - b.id,
    );
    groups.push({
      key: `project-${projectId}`,
      title: projectTitles.get(projectId) ?? `项目 ${projectId}`,
      videos: bucket,
      latestId: Math.max(...bucket.map((video) => video.id)),
    });
  }
  for (const [source, bucket] of bySource) {
    bucket.sort((a, b) => a.id - b.id);
    groups.push({
      key: `source-${source}`,
      title: SOURCE_LABELS[source] ?? "本地视频",
      videos: bucket,
      latestId: Math.max(...bucket.map((video) => video.id)),
    });
  }
  return groups.sort((a, b) => b.latestId - a.latestId);
}

/** 单集报告优先按 video_id 关联；整部剧报告通过 project_id 覆盖项目内所有集。 */
function buildReportLookup(shows: ShowListItem[]): ReportLookup {
  const byVideo = new Map<number, ShowListItem>();
  const byProject = new Map<number, ShowListItem>();
  for (const show of shows) {
    if (show.video_id != null && !byVideo.has(show.video_id)) {
      byVideo.set(show.video_id, show);
    }
    if (show.project_id != null && !byProject.has(show.project_id)) {
      byProject.set(show.project_id, show);
    }
  }
  return { byVideo, byProject };
}

/** 报告浮层：列表与详情共用同一容器，详情返回时保留搜索词与列表状态。 */
function LibraryReportsDialog({
  open,
  onOpenChange,
  detailId,
  onSelectReport,
  onBack,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  detailId: number | null;
  onSelectReport: (showId: number) => void;
  onBack: () => void;
}) {
  const [input, setInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const showsQuery = useShows(keyword, "approved");
  const shows = showsQuery.data ?? [];
  const detailQuery = useShow(open && detailId !== null ? detailId : 0);
  const detail = detailQuery.data;

  useEffect(() => {
    const timer = window.setTimeout(() => setKeyword(input.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [input]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className="max-h-[calc(100vh-2rem)] gap-0 overflow-hidden p-0 sm:max-w-2xl"
      >
        <div className="flex h-[600px] max-h-[calc(100vh-2rem)] w-full flex-col">
          <div className="flex shrink-0 items-center justify-between gap-3 border-b border-(--color-border) px-6 py-4">
            <div className="flex min-w-0 items-center gap-2">
              {detailId !== null && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  onClick={onBack}
                  aria-label="返回报告列表"
                  className="-ml-2 shrink-0 text-(--color-muted)"
                >
                  <ArrowLeft />
                </Button>
              )}
              <div className="min-w-0">
                <DialogTitle className="text-base font-semibold">
                  拆解报告
                </DialogTitle>
                <DialogDescription className="sr-only">
                  查看已入库的拆解报告
                </DialogDescription>
              </div>
            </div>
            <DialogClose asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label="关闭"
                className="shrink-0 text-(--color-muted)"
              >
                <X size={18} aria-hidden="true" />
              </Button>
            </DialogClose>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-4">
            {detailId !== null ? (
              detailQuery.isPending ? (
                <div className="flex items-center justify-center gap-2 py-16 text-xs text-(--color-muted)">
                  <Spinner size={18} />
                  读取报告…
                </div>
              ) : detailQuery.isError ? (
                <ErrorNotice
                  message={errorMessage(detailQuery.error)}
                  onRetry={() => void detailQuery.refetch()}
                />
              ) : detail === undefined ? (
                <p className="text-sm text-(--color-muted)">报告内容为空</p>
              ) : (
                <div className="space-y-4">
                  <div>
                    <h2 className="text-[17px] leading-snug font-medium tracking-[-0.01em] break-words">
                      {detail.title}
                    </h2>
                    <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-(--color-muted)">
                      <span className="shrink-0 tabular-nums">
                        {formatDateTime(detail.created_at)}
                      </span>
                      {detail.account && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="max-w-60 truncate">
                            {detail.account}
                          </span>
                        </>
                      )}
                      {detail.partial && <Tag tone="warning">单集样本</Tag>}
                    </div>
                  </div>
                  {detail.report.trim() ? (
                    <article className="report-prose report-prose-detail">
                      {/* 切换报告时重新挂载，避免复用上一份报告的折叠状态 */}
                      <ReportMarkdown key={detail.id} markdown={detail.report} />
                    </article>
                  ) : (
                    <p className="text-sm text-(--color-muted)">报告内容为空</p>
                  )}
                </div>
              )
            ) : (
              <div className="space-y-3">
                <div className="relative w-full">
                  <Search
                    size={16}
                    aria-hidden="true"
                    className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-(--color-muted)"
                  />
                  <Input
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    placeholder="搜索拆解报告"
                    aria-label="搜索拆解报告"
                    autoComplete="off"
                    spellCheck={false}
                    className="h-9 bg-(--color-surface) pr-9 pl-9"
                  />
                  {input && (
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-xs"
                          onClick={() => setInput("")}
                          aria-label="清空搜索"
                          className="absolute top-1/2 right-1 -translate-y-1/2 text-(--color-muted) hover:text-(--color-text)"
                        >
                          <X />
                        </Button>
                      </TooltipTrigger>
                      <TooltipContent side="left">清空搜索</TooltipContent>
                    </Tooltip>
                  )}
                </div>

                {showsQuery.isPending ? (
                  <ListSkeleton rows={3} />
                ) : showsQuery.isError ? (
                  <ErrorNotice
                    message={errorMessage(showsQuery.error)}
                    onRetry={() => void showsQuery.refetch()}
                  />
                ) : shows.length === 0 ? (
                  <EmptyState
                    icon={keyword ? SearchX : Library}
                    title={keyword ? "没有匹配结果" : "爆款库为空"}
                    action={
                      keyword ? (
                        <Button variant="outline" onClick={() => setInput("")}>
                          清空搜索
                        </Button>
                      ) : (
                        <Button variant="outline" asChild>
                          <Link to="/">去工作台拆解</Link>
                        </Button>
                      )
                    }
                  />
                ) : (
                  <Card className="gap-0 p-0">
                    {shows.map((show, index) => (
                      <Fragment key={show.id}>
                        {index > 0 && <Separator />}
                        <LibraryReportRow
                          show={show}
                          onOpenReport={onSelectReport}
                        />
                      </Fragment>
                    ))}
                  </Card>
                )}
              </div>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function LibraryReportRow({
  show,
  onOpenReport,
}: {
  show: ShowListItem;
  onOpenReport: (showId: number) => void;
}) {
  const remove = useRejectShow();
  const [deleteOpen, setDeleteOpen] = useState(false);

  return (
    <>
      <div className="group flex w-full items-center transition-colors hover:bg-(--color-panel)/70">
        <button
          type="button"
          onClick={() => onOpenReport(show.id)}
          aria-label={`查看《${show.title}》拆解报告`}
          className="flex min-w-0 flex-1 items-center gap-3 px-4 py-3.5 text-left transition-colors focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:ring-inset focus-visible:outline-none sm:px-5"
        >
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-(--color-panel) text-(--color-muted) transition-colors group-hover:text-(--color-text)">
            <FileText size={17} aria-hidden="true" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium">
              {show.title}
            </span>
            <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-(--color-muted)">
              <span className="shrink-0 tabular-nums">
                {formatDateTime(show.created_at)}
              </span>
              {show.account && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="truncate">{show.account}</span>
                </>
              )}
              {show.partial && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="shrink-0 text-(--color-warning)">
                    单集样本
                  </span>
                </>
              )}
            </span>
          </span>
        </button>
        {/* 删除按钮与行入口相邻，拦截冒泡与键盘事件避免误开报告 */}
        <div
          className="shrink-0 pr-3 sm:pr-4"
          onClick={(event) => event.stopPropagation()}
          onKeyDown={(event) => event.stopPropagation()}
        >
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={() => {
              remove.reset();
              setDeleteOpen(true);
            }}
            disabled={remove.isPending}
            aria-label="删除"
            className="text-(--color-danger) hover:bg-(--color-danger-soft) hover:text-(--color-danger)"
          >
            {remove.isPending ? <Spinner /> : <Trash2 />}
          </Button>
        </div>
      </div>

      <Dialog
        open={deleteOpen}
        onOpenChange={(open) => {
          if (!remove.isPending) setDeleteOpen(open);
        }}
      >
        <DialogContent showCloseButton={!remove.isPending}>
          <DialogHeader>
            <DialogTitle>删除报告？</DialogTitle>
            <DialogDescription>
              {`《${show.title}》删除后不可恢复。`}
            </DialogDescription>
          </DialogHeader>
          {remove.isError && <ErrorNotice message={errorMessage(remove.error)} />}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setDeleteOpen(false)}
              disabled={remove.isPending}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() =>
                remove.mutate(show.id, { onSuccess: () => setDeleteOpen(false) })
              }
              disabled={remove.isPending}
            >
              {remove.isPending ? <Spinner /> : <Trash2 />}
              确认删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
