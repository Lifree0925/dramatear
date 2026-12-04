import type { ReviewValue } from "../../api/review";
import { reviewObject, reviewText } from "./reviewValue";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";

const labels: Record<string, string> = {
  who: "谁出现了", location: "在哪里", physical_action: "发生了什么", emotion: "人物表情",
  wardrobe_props: "服装与道具", shot_type: "镜头", on_screen_text: "画面文字",
  burned_subtitle: "烧录字幕", ui_overlay: "界面文字", conflict_with_dialog: "与台词冲突",
  review: "人物身份有疑点", ep: "集数", beats: "剧情经过", seq: "顺序",
  summary: "剧情", scene_refs: "相关场景", t: "时间（秒）", start: "开始", end: "结束",
  ep_function: "本集的作用", ending_hook: "结尾留下的悬念", category: "悬念类型",
  strength: "悬念强度", evidence: "出处", debt_sugar_net: "本集角色关系变化",
  type: "类型", content: "内容", public_witness: "有人目睹", reversal_count: "反转次数",
  reversal_positions: "反转位置", conflict: "与官方简介冲突",
  debts: "悬而未决的矛盾", established_at: "首次出现", witnesses: "在场的人",
  escalations: "矛盾如何加深", expected_payoff_episode: "预计解决的集数",
  info_gaps: "角色知道的信息", who_knows_what: "谁知道了什么", when: "发生时间",
  audience_knows_more: "观众知道更多", villain_escalations: "对手如何施压",
  victory_rhythm: "主角如何取得进展", partial: "素材范围有限", engines: "推动故事的动力",
  engine: "故事动力", evidence_eps: "涉及集数", hook_analysis: "各集结尾悬念",
  per_episode: "分集悬念", intensity_curve_note: "悬念变化", hook_distribution: "各类悬念次数",
  hook_distribution_note: "悬念统计说明", borrow_checklist: "可借鉴的写法",
  q_no: "问题序号", question: "问题", answer: "回答", frames: "相关画面", scene_id: "场景",
};
const sceneKeys = ["who", "physical_action", "location", "emotion", "wardrobe_props", "shot_type", "on_screen_text", "review"];
const evidenceKeys = new Set(["evidence", "ep", "scene_id"]);
const optionsByField: Record<string, string[]> = {
  shot_type: ["近景", "中景", "过肩", "对切"],
  ep_function: ["定调", "任务", "升温", "中点", "情绪债最大", "高潮"],
  category: ["危机", "反转", "揭秘", "误会", "新角色新威胁", "情感未决"],
  engine: ["逆袭", "虐恋", "复仇", "身份错位"],
};
const debtTypes = ["debt", "sugar", "neutral"];
const victoryTypes = ["小胜", "中胜", "大胜"];

export function ReviewFields({
  value, original, scene = false, edit,
}: {
  value: ReviewValue;
  original?: ReviewValue;
  scene?: boolean;
  edit?: (value: ReviewValue) => void;
}) {
  const fields = scene ? sceneKeys : Object.keys(value).filter((key) => !evidenceKeys.has(key));
  return <div className="space-y-3">
    {fields.map((key) => (
      <Field key={key} name={key} value={value[key]} original={original?.[key]}
        edit={edit && ((updated) => edit({ ...value, [key]: updated }))} />
    ))}
    {"evidence" in value && <details className="text-sm">
      <summary className="cursor-pointer text-muted-foreground">查看出处</summary>
      <div className="mt-2 border-l pl-3"><Field name="evidence" value={value.evidence} /></div>
    </details>}
  </div>;
}

function Field({ name, value, original, edit }: {
  name: string;
  value: unknown;
  original?: unknown;
  edit?: (value: unknown) => void;
}) {
  const label = labels[name] ?? name;
  if (reviewObject(value)) return (
    <div className="space-y-2">
      <h4 className="text-sm font-medium">{label}</h4>
      <div className="space-y-2 border-l pl-3">
        {Object.entries(value).map(([key, child]) => (
          <Field key={key} name={key} value={child} original={reviewObject(original) ? original[key] : undefined}
            edit={edit && ((updated) => edit({ ...value, [key]: updated }))} />
        ))}
      </div>
    </div>
  );
  if (Array.isArray(value) && value.some(reviewObject)) return (
    <div className="space-y-2">
      <h4 className="text-sm font-medium">{label}</h4>
      {value.map((child, index) => reviewObject(child) && (
        <div key={index} className="space-y-2 rounded-lg border p-3">
          {Object.entries(child).map(([key, entry]) => (
            <Field key={key} name={key} value={entry} original={Array.isArray(original) && reviewObject(original[index]) ? original[index][key] : undefined}
              edit={edit && ((updated) => edit(value.map((row, at) => at === index ? { ...child, [key]: updated } : row)))} />
          ))}
        </div>
      ))}
    </div>
  );
  if (!edit) return <div className="space-y-1 text-sm">
    <div className="font-medium">{label}</div><div className="whitespace-pre-wrap break-words text-muted-foreground">{reviewText(value)}</div>
  </div>;

  const numeric = typeof value === "number" || name === "expected_payoff_episode";
  const changed = JSON.stringify(value) !== JSON.stringify(original);
  const choices = name === "type"
    ? debtTypes.includes(String(value)) ? debtTypes : victoryTypes
    : optionsByField[name];
  return (
    <label className="block space-y-1 text-sm">
      <span className="block font-medium">{label}</span>
      {typeof value === "boolean" ? (
        <input type="checkbox" className="size-4 accent-primary" checked={value} onChange={(event) => edit(event.target.checked)} />
      ) : choices ? (
        <select className="w-full rounded border bg-background px-2 py-1.5" value={String(value ?? "")} onChange={(event) => edit(event.target.value)}>
          {!choices.includes(String(value)) && <option value={String(value ?? "")}>{reviewText(value)}</option>}
          {choices.map((option) => <option key={option} value={option}>{reviewText(option)}</option>)}
        </select>
      ) : numeric ? (
        <Input type="number" step="any" value={typeof value === "number" ? value : ""} onChange={(event) => edit(event.target.value === "" ? null : Number(event.target.value))} />
      ) : Array.isArray(value) ? (
        <Input defaultValue={value.join("、")} placeholder="用顿号分隔"
          onChange={(event) => {
            const entries = event.target.value.split(/[、,，]/).map((entry) => entry.trim()).filter(Boolean);
            edit(["evidence_eps", "reversal_positions", "t"].includes(name) ? entries.map(Number) : entries);
          }} />
      ) : (
        <Textarea value={typeof value === "string" ? value : ""} rows={name === "physical_action" ? 7 : 2}
          onChange={(event) => edit(event.target.value)} />
      )}
      {changed && original !== undefined && <span className="block whitespace-pre-wrap break-words text-xs text-muted-foreground">AI 原值 · {reviewText(original)}</span>}
    </label>
  );
}
