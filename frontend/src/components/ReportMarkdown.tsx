/** 报告正文渲染：逐集节拍表超过 2 集时折叠后续集数，减少报告页长距离滚动。 */

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ChevronDown, ChevronsDownUp, ChevronsUpDown } from "lucide-react";
import { Button } from "@/components/ui/button";

const BEATS_HEADING = /^##\s+逐集节拍表\s*$/;
const EPISODE_HEADING = /^###\s+(.+?)\s*$/;
const H2_HEADING = /^##\s+/;
const FENCE = /^\s*(```|~~~)/;

interface EpisodeBlock {
  title: string;
  body: string;
}

interface SplitReport {
  /** 报告开头至节拍表首集，含章节标题与引导文字 */
  prefix: string;
  /** 前 2 集，连同 ### 标题整体渲染 */
  head: string;
  /** 第 3 集起，按集折叠 */
  episodes: EpisodeBlock[];
  /** 节拍表之后的其余章节 */
  suffix: string;
}

/** 仅当节拍表存在且集数 > 2 时拆分；其余情况返回 null，由调用方整体渲染。 */
function splitBeatsSection(markdown: string): SplitReport | null {
  const lines = markdown.split("\n");
  let inFence = false;
  let sectionStart = -1;
  let sectionEnd = lines.length;
  const episodeStarts: { title: string; start: number }[] = [];

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    if (FENCE.test(line)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) continue;

    if (sectionStart === -1) {
      if (BEATS_HEADING.test(line)) sectionStart = i;
      continue;
    }
    // ### 子标题不匹配 H2_HEADING（# 后紧跟空格），章节在此结束
    if (H2_HEADING.test(line)) {
      sectionEnd = i;
      break;
    }
    const match = line.match(EPISODE_HEADING);
    if (match) episodeStarts.push({ title: match[1].replace(/\s+#+$/, ""), start: i });
  }

  if (sectionStart === -1 || episodeStarts.length <= 2) return null;

  const firstStart = episodeStarts[0].start;
  const thirdStart = episodeStarts[2].start;
  const episodes = episodeStarts.slice(2).map((episode, index) => {
    const bodyEnd = episodeStarts[index + 3]?.start ?? sectionEnd;
    return {
      title: episode.title,
      body: lines.slice(episode.start + 1, bodyEnd).join("\n").trim(),
    };
  });

  return {
    prefix: lines.slice(0, firstStart).join("\n").trimEnd(),
    head: lines.slice(firstStart, thirdStart).join("\n").trimEnd(),
    episodes,
    suffix: lines.slice(sectionEnd).join("\n").trim(),
  };
}

function MarkdownBlock({ markdown }: { markdown: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      components={{
        // 宽表格在窄窗口内横向滚动，避免撑破报告卡片
        table: ({ children }) => (
          <div className="my-3 overflow-x-auto">
            <table>{children}</table>
          </div>
        ),
      }}
    >
      {markdown}
    </ReactMarkdown>
  );
}

export function ReportMarkdown({ markdown }: { markdown: string }) {
  const split = splitBeatsSection(markdown);
  const [openEpisodes, setOpenEpisodes] = useState<ReadonlySet<string>>(
    () => new Set(),
  );

  if (!split) return <MarkdownBlock markdown={markdown} />;

  const allOpen = split.episodes.every((episode) =>
    openEpisodes.has(episode.title),
  );

  const setEpisodeOpen = (title: string, open: boolean) => {
    setOpenEpisodes((previous) => {
      if (previous.has(title) === open) return previous;
      const next = new Set(previous);
      if (open) next.add(title);
      else next.delete(title);
      return next;
    });
  };

  return (
    <>
      {split.prefix && <MarkdownBlock markdown={split.prefix} />}
      <div className="mt-2 flex justify-end">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-(--color-muted)"
          onClick={() =>
            setOpenEpisodes(
              allOpen
                ? new Set()
                : new Set(split.episodes.map((episode) => episode.title)),
            )
          }
        >
          {allOpen ? <ChevronsDownUp /> : <ChevronsUpDown />}
          {allOpen ? "收起全部" : "展开全部"}
        </Button>
      </div>
      {split.head && <MarkdownBlock markdown={split.head} />}
      {split.episodes.map((episode, index) => {
        const open = openEpisodes.has(episode.title);
        return (
          <details
            key={`${episode.title}-${index}`}
            open={open}
            onToggle={(event) =>
              setEpisodeOpen(episode.title, event.currentTarget.open)
            }
            className="my-3 rounded-lg border border-(--color-border) bg-(--color-panel)"
          >
            <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors hover:bg-(--color-panel2) [&::-webkit-details-marker]:hidden">
              <span>{episode.title}</span>
              <ChevronDown
                size={16}
                className={`shrink-0 text-(--color-muted) transition-transform ${open ? "rotate-180" : ""}`}
              />
            </summary>
            <div className="border-t border-(--color-border) px-4 pb-1 pt-2">
              <MarkdownBlock markdown={episode.body} />
            </div>
          </details>
        );
      })}
      {split.suffix && <MarkdownBlock markdown={split.suffix} />}
    </>
  );
}
