import type { ReviewValue } from "../../api/review";

const values: Record<string, string> = { debt: "矛盾加深", sugar: "关系升温", neutral: "基本持平" };

export function reviewObject(value: unknown): value is ReviewValue {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

export function reviewText(value: unknown): string {
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "string") return values[value] ?? value;
  if (typeof value === "number") return String(value);
  if (Array.isArray(value)) return value.map(reviewText).filter((part) => part !== "—").join("、") || "—";
  return "—";
}

export function frameTime(frame: string | undefined): string | undefined {
  return frame?.match(/_(\d+(?:\.\d+)?)\.[^.]+$/)?.[1];
}
