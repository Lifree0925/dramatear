/** 项目与视频状态的统一徽标，页面不再各自维护颜色映射。 */

import { Tag, type TagTone } from "./Tag";
import type { ProjectStatus } from "../api/projects";
import type { VideoStatus } from "../api/videos";

interface StatusMeta {
  label: string;
  tone: TagTone;
}

// 后端返回英文状态值；兼容同义值，未知值原样展示便于排查契约偏差
const PROJECT_STATUS_META: Record<string, StatusMeta> = {
  draft: { label: "草稿", tone: "neutral" },
  ready: { label: "待拆解", tone: "warning" },
  pending: { label: "待拆解", tone: "warning" },
  analyzing: { label: "拆解中", tone: "info" },
  processing: { label: "拆解中", tone: "info" },
  done: { label: "完成", tone: "success" },
  completed: { label: "完成", tone: "success" },
};

const VIDEO_STATUS_META: Record<VideoStatus, StatusMeta> = {
  downloaded: { label: "已下载", tone: "info" },
  preprocessed: { label: "已预处理", tone: "success" },
  failed: { label: "失败", tone: "danger" },
};

export function ProjectStatusTag({ status }: { status: ProjectStatus }) {
  const meta = PROJECT_STATUS_META[status] ?? {
    label: status,
    tone: "neutral" as const,
  };
  return <Tag tone={meta.tone}>{meta.label}</Tag>;
}

export function VideoStatusTag({ status }: { status: VideoStatus }) {
  const meta = VIDEO_STATUS_META[status] ?? {
    label: status,
    tone: "neutral" as const,
  };
  return <Tag tone={meta.tone}>{meta.label}</Tag>;
}
