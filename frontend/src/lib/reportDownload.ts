/** 报告下载：详情接口取 markdown；桌面端弹另存为对话框，浏览器模式沿用 anchor 下载。 */

import { invoke, isTauri } from "@tauri-apps/api/core";
import { getJson } from "../api/client";
import type { ShowDetail } from "../api/reports";

function reportFileName(title: string) {
  // 控制字符无法出现在 Windows 文件名里，先替换再处理保留字符
  const sanitized = [...title]
    .map((char) => (char.charCodeAt(0) < 32 ? " " : char))
    .join("");
  const base = sanitized
    // Windows 文件名不允许这些字符，直接替换避免下载失败
    .replace(/[\\/:*?"<>|]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/[. ]+$/g, "")
    .slice(0, 120)
    .trim();
  return `${base || "拆解报告"}.md`;
}

function toBase64(text: string) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  const chunkSize = 0x8000;
  for (let index = 0; index < bytes.length; index += chunkSize) {
    // 分块拼接，避免长报告一次性展开参数触发调用栈上限
    binary += String.fromCharCode(
      ...bytes.subarray(index, index + chunkSize),
    );
  }
  return btoa(binary);
}

export async function downloadShowReport(
  showId: number,
  fallbackTitle: string,
): Promise<string | null> {
  const detail = await getJson<ShowDetail>(`/shows/${showId}`);
  const fileName = reportFileName(detail.title || fallbackTitle);

  if (isTauri()) {
    // Tauri 命令参数默认按 camelCase 接收 Rust 侧的 snake_case 字段
    const savedPath = await invoke<string | null>("save_file_base64", {
      defaultName: fileName,
      contentBase64: toBase64(detail.report),
    });
    // null 表示用户在另存为对话框里取消，静默返回交给调用方处理
    return savedPath ?? null;
  }

  const blob = new Blob([detail.report], {
    type: "text/markdown;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  anchor.rel = "noopener";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  // 立即 revoke 可能让部分 WebView 取消下载，等浏览器接管后再释放
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
  return null;
}
