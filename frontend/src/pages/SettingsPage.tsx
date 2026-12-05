/** 设置：行式入口 + 弹层面板；模型表单与保存契约保持不变。 */

import {
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { isTauri } from "@tauri-apps/api/core";
import { relaunch } from "@tauri-apps/plugin-process";
import { check, type Update } from "@tauri-apps/plugin-updater";
import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  RefreshCw,
  Save,
  X,
  type LucideIcon,
} from "lucide-react";
import {
  useModelSettings,
  useSaveModelSettings,
  type EndpointPayload,
  type EndpointSettings,
  type ModelSettings,
  type ModelSettingsPayload,
} from "../api/settings";
import { EndpointFields, type EndpointValue } from "../components/EndpointFields";
import { Field, SecretInput } from "../components/Field";
import { PageShell } from "../components/PageShell";
import { ErrorNotice, Spinner } from "../components/States";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import { errorMessage } from "../lib/format";
import { publishUpdateNotice } from "../lib/notifications";
import { APP_VERSION } from "../lib/version";
import { StorageSettings } from "../components/StorageSettings";

const MODEL_PRESETS = [
  "glm-5.3-flash",
  "glm-5.3-flashx",
  "glm-5.3",
  "glm-5-turbo",
] as const;

const SERVICE_PRESETS = [
  {
    id: "glm",
    label: "GLM（推荐）",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4",
    model: "glm-5.3-flash",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    baseUrl: "https://api.deepseek.com",
    model: "deepseek-chat",
  },
  {
    id: "openai",
    label: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    model: "gpt-4o-mini",
  },
  {
    id: "ollama",
    label: "Ollama（本地）",
    baseUrl: "http://127.0.0.1:11434/v1",
    model: "qwen2.5:7b",
  },
  { id: "custom", label: "自定义", baseUrl: "", model: "" },
] as const;

const TEXT_LAYER_KEYS = ["L2", "L3", "L4"] as const;

const LAYER_PRESET_LIST_ID = "layer-model-presets";

const SELECT_CLASS =
  "h-8 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/25";

type UpdateState =
  | { status: "idle" }
  | { status: "checking" }
  | { status: "latest" }
  | { status: "available"; version: string }
  | { status: "downloading"; version: string; percent?: number }
  | { status: "error"; message: string };

function updateStatusText(state: UpdateState): string | null {
  switch (state.status) {
    case "idle":
      return null;
    case "checking":
      return "正在检查更新…";
    case "latest":
      return "已是最新版本";
    case "available":
      return `发现新版本 v${state.version}`;
    case "downloading":
      return state.percent === undefined
        ? "正在下载…"
        : `正在下载 ${state.percent}%`;
    case "error":
      return state.message;
  }
}

const HELP_SECTIONS: { title: string; items: string[] }[] = [
  {
    title: "第一次使用",
    items: [
      "先在「模型服务」填写 Base URL、API Key 与模型名并保存；推荐 GLM-5.3-flash。",
      "在「工作台」新建项目，项目是视频、拆解任务与报告的归属单位。",
      "进入项目后点「导入」，通过链接、本地路径或上传文件添加视频。",
      "在项目页点「整剧拆解」，系统会自动完成预处理、L1–L4 分层拆解与报告渲染。",
      "拆解完成后到「报告审核」处理待复核项，通过后报告自动入库，可在爆款库检索。",
    ],
  },
  {
    title: "模型服务",
    items: [
      "支持 OpenAI 兼容接口，Base URL 填到版本路径，例如 https://api.openai.com/v1 或 https://open.bigmodel.cn/api/paas/v4。",
      "推荐 GLM-5.3-flash；模型名可以直接填写，也可以从预设下拉中选择。",
      "API Key 只保存在本机后端，读取接口仅返回是否已配置，不回显明文。",
      "Key 输入框留空保存表示沿用已配置 Key；更换服务商时重新填写即可。",
      "ASR 默认复用主服务商；GLM 的 audio 接口限 30 秒以内音频，长视频请单独配置 ASR 服务。",
    ],
  },
  {
    title: "项目与视频",
    items: [
      "单个项目最多 10 集，集号按导入顺序自动分配。",
      "导入支持粘贴链接、填写本地路径或上传文件三种方式。",
      "有项目才有视频：导入统一在项目页完成，工作台不再保留未归属视频。",
      "项目页可播放视频、查看集列表与项目锚点库。",
    ],
  },
  {
    title: "热播榜",
    items: [
      "数据来自 TikTok 官方 Short Dramas 美国榜，榜单和剧集缓存 7 天。",
      "在 Clash Verge 的“设置 → 端口设置”查看 HTTP 代理端口，通常是 7897。",
      "在热播榜右上角填写完整地址，例如 http://127.0.0.1:7897；点击“开始采集”时会保存代理并联网。",
      "代理留空并开始采集会清除已保存代理；系统不会自动读取 Windows 系统代理或环境变量。",
      "选集下载会按剧名自动创建项目，视频直接归入该项目并写入集号。",
      "封面会缓存到本地数据目录，封面签名过期也不影响列表与详情展示。",
    ],
  },
  {
    title: "拆解与审核",
    items: [
      "拆解按 L1 场景卡 → L2 集卡 → L3 弧卡 → L4 全剧卡逐层生成，结论可回溯到具体场景。",
      "L2–L4 与无风险的 L1 会自动预审通过；只有多角色、未知角色或文字冲突才需要人工复核。",
      "单角色且已知的审核项会自动通过，减少手工确认。",
      "打回时填写意见，提交审核后会按意见定点修复对应场景，不必整集重跑。",
      "锚点库支持改描述、换参照帧和新增角色；角色改名会在发布报告时同步替换。",
      "开启「锚点确认」后，每集锚点生成完会暂停，核对角色与参照帧后继续拆解。",
    ],
  },
  {
    title: "常见问题",
    items: [
      "模型超时：L2–L4 建议使用 glm-4.5-air；glm-5.3-flash 跑 L3 可能超时或结构漂移。",
      "ASR 未配置：无 CC 字幕时会走无台词降级路径，报告会标注来源缺失；需要逐句台词时请配置 ASR。",
      "报告不完整：到任务中心查看失败阶段，修复配置后点「重试」，会从失败节点继续而不会从头重跑。",
      "认证失败：确认 API Key 有效、Base URL 包含正确版本路径，并检查账号是否具备模型权限。",
    ],
  },
];

interface LayerDrafts {
  visual: string;
  text: string;
}

function fromEndpoint(endpoint: EndpointSettings | undefined): EndpointValue {
  return {
    baseUrl: endpoint?.base_url ?? "",
    apiKey: "",
    modelName: endpoint?.model_name ?? "",
  };
}

function toPayload(value: EndpointValue): EndpointPayload {
  return {
    base_url: value.baseUrl.trim(),
    api_key: value.apiKey,
    model_name: value.modelName.trim(),
  };
}

function keyPlaceholder(hasApiKey: boolean | undefined, emptyHint = "输入 API Key") {
  return hasApiKey ? "已配置，留空保持不变" : emptyHint;
}

function layerDrafts(settings: ModelSettings): LayerDrafts {
  const { L1, L2, L3, L4 } = settings.layer_overrides;
  return {
    visual: L1?.model_name ?? "",
    // 历史配置可能只写过 L3/L4，按 L2→L3→L4 取首个非空值，避免文本槽位显示为空
    text: L2?.model_name || L3?.model_name || L4?.model_name || "",
  };
}

/** 每层只编辑模型名；Base URL 沿用该层已保存值，Key 留空由后端沿用。 */
function layerOverride(
  settings: ModelSettings,
  modelName: string,
  saved: EndpointSettings | undefined,
): EndpointPayload {
  return {
    // 新覆盖层沿用主服务商地址；Key 无法回读，留空由后端沿用该层旧值
    base_url: saved?.base_url ?? settings.default_model.base_url,
    api_key: "",
    model_name: modelName,
  };
}

function buildLayerOverrides(
  settings: ModelSettings,
  drafts: LayerDrafts,
): Record<string, EndpointPayload> {
  const overrides: Record<string, EndpointPayload> = {};

  const visual = drafts.visual.trim();
  if (visual) {
    overrides.L1 = layerOverride(settings, visual, settings.layer_overrides.L1);
  }

  const text = drafts.text.trim();
  if (text) {
    // 两个槽位管理四层：L2–L4 同步同一个模型名
    for (const key of TEXT_LAYER_KEYS) {
      overrides[key] = layerOverride(settings, text, settings.layer_overrides[key]);
    }
  }

  // 清空槽位即不传对应层；后端 _merge_layers 只保留传入的层，从而删除覆盖
  return overrides;
}

function buildPayload(
  settings: ModelSettings,
  primary: EndpointValue,
  asr: EndpointValue,
  layers: LayerDrafts,
  anchorReview: boolean,
): ModelSettingsPayload {
  return {
    default_model: toPayload(primary),
    asr: toPayload(asr),
    layer_overrides: buildLayerOverrides(settings, layers),
    anchor_review: anchorReview,
  };
}

function presetValue(modelName: string): string {
  const value = modelName.trim();
  return MODEL_PRESETS.some((preset) => preset === value) ? value : "";
}

/** 按已保存的 Base URL 反推服务类型；匹配不上时视为自定义。 */
function matchServicePreset(endpoint: EndpointSettings): string {
  const baseUrl = endpoint.base_url.trim().replace(/\/+$/, "");
  if (!baseUrl) return endpoint.model_name.trim() ? "custom" : "";
  const matched = SERVICE_PRESETS.find(
    (preset) => preset.id !== "custom" && preset.baseUrl === baseUrl,
  );
  return matched?.id ?? "custom";
}

interface SettingsRowProps {
  icon: LucideIcon;
  title: string;
  subtitle: string;
  onClick: () => void;
  meta?: ReactNode;
}

function SettingsRow({ icon: Icon, title, subtitle, onClick, meta }: SettingsRowProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group flex w-full items-center gap-3 px-4 py-3.5 text-left transition-colors hover:bg-(--color-panel)/70 focus-visible:ring-2 focus-visible:ring-ring/50 focus-visible:ring-inset focus-visible:outline-none sm:px-5"
    >
      <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-(--color-panel) text-(--color-muted) transition-colors group-hover:text-(--color-text)">
        <Icon size={17} aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">{title}</span>
        <span className="mt-0.5 block text-[11px] text-(--color-muted)">{subtitle}</span>
      </span>
      {meta}
      <ChevronRight
        size={16}
        aria-hidden="true"
        className="shrink-0 text-(--color-muted) transition-transform duration-200 group-hover:translate-x-0.5"
      />
    </button>
  );
}

interface SettingsDialogProps {
  open: boolean;
  title: string;
  description: string;
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
  footer?: ReactNode;
}

function SettingsDialog({
  open,
  title,
  description,
  onOpenChange,
  children,
  footer,
}: SettingsDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        showCloseButton={false}
        className="max-h-[calc(100vh-2rem)] gap-0 overflow-hidden p-0 sm:max-w-2xl"
      >
        <div className="flex h-[600px] max-h-[calc(100vh-2rem)] w-full flex-col">
          <div className="flex shrink-0 items-center justify-between gap-3 border-b border-(--color-border) px-6 py-4">
            <div className="min-w-0">
              <DialogTitle className="text-base font-semibold">{title}</DialogTitle>
              <DialogDescription className="sr-only">{description}</DialogDescription>
            </div>
            <DialogClose asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label="关闭"
                className="text-(--color-muted)"
              >
                <X size={18} aria-hidden="true" />
              </Button>
            </DialogClose>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-4">
            {children}
          </div>
          {footer !== undefined && (
            <div className="flex shrink-0 items-center justify-end gap-2 border-t border-(--color-border) px-6 py-3">
              {footer}
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function HelpContent() {
  return (
    <div className="space-y-6">
      {HELP_SECTIONS.map((section) => (
        <section key={section.title}>
          <h3 className="text-sm font-semibold">{section.title}</h3>
          <ul className="mt-2 space-y-1.5">
            {section.items.map((item) => (
              <li
                key={item}
                className="flex gap-2 text-xs leading-5 text-(--color-muted)"
              >
                <span
                  aria-hidden="true"
                  className="mt-2 size-1 shrink-0 rounded-full bg-(--color-muted)"
                />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function ModelSettingsLoading() {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-16 text-xs text-(--color-muted)">
      <Spinner size={18} />
      读取模型设置…
    </div>
  );
}

interface ModelSettingsFormProps {
  settings: ModelSettings;
  error?: string;
  onSubmit: (payload: ModelSettingsPayload) => void;
}

function ModelSettingsForm({ settings, error, onSubmit }: ModelSettingsFormProps) {
  const [primary, setPrimary] = useState<EndpointValue>(() =>
    fromEndpoint(settings.default_model),
  );
  const [asr, setAsr] = useState<EndpointValue>(() => fromEndpoint(settings.asr));
  const [layers, setLayers] = useState<LayerDrafts>(() => layerDrafts(settings));
  const [anchorReview, setAnchorReview] = useState(settings.anchor_review);
  const [servicePreset, setServicePreset] = useState(() =>
    matchServicePreset(settings.default_model),
  );
  const [advancedOpen, setAdvancedOpen] = useState(true);
  const advancedContentId = useId();

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit(buildPayload(settings, primary, asr, layers, anchorReview));
  };

  const handleServicePreset = (id: string) => {
    setServicePreset(id);
    const preset = SERVICE_PRESETS.find((item) => item.id === id);
    // 自定义保留当前填写内容，其余预设直接覆盖 Base URL 与模型名
    if (!preset || preset.id === "custom") return;
    setPrimary((current) => ({
      ...current,
      baseUrl: preset.baseUrl,
      modelName: preset.model,
    }));
  };

  return (
    <form id="model-settings-form" onSubmit={handleSubmit} className="space-y-4">
      {error !== undefined && <ErrorNotice message={error} />}

      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-medium">主服务商</h3>
          <Badge
            variant="secondary"
            className={
              settings.default_model.has_api_key
                ? "text-(--color-success)"
                : "text-(--color-muted)"
            }
          >
            {settings.default_model.has_api_key ? "已配置 Key" : "未配置 Key"}
          </Badge>
        </div>

        <Field label="服务类型" htmlFor="service-preset">
          <select
            id="service-preset"
            value={servicePreset}
            onChange={(event) => handleServicePreset(event.target.value)}
            className={`${SELECT_CLASS} w-full`}
          >
            <option value="">选择服务类型</option>
            {SERVICE_PRESETS.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.label}
              </option>
            ))}
          </select>
        </Field>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="Base URL" htmlFor="primary-base-url">
              <Input
                id="primary-base-url"
                value={primary.baseUrl}
                onChange={(event) =>
                  setPrimary({ ...primary, baseUrl: event.target.value })
                }
                placeholder="https://open.bigmodel.cn/api/paas/v4"
                autoComplete="url"
                spellCheck={false}
              />
            </Field>
          </div>
          <Field label="API Key" htmlFor="primary-api-key">
            <SecretInput
              id="primary-api-key"
              value={primary.apiKey}
              onChange={(event) =>
                setPrimary({ ...primary, apiKey: event.target.value })
              }
              placeholder={keyPlaceholder(settings.default_model.has_api_key)}
              autoComplete="off"
              spellCheck={false}
            />
          </Field>
          <Field label="模型名" htmlFor="primary-model-name">
            <div className="flex gap-2">
              <Input
                id="primary-model-name"
                value={primary.modelName}
                onChange={(event) =>
                  setPrimary({ ...primary, modelName: event.target.value })
                }
                placeholder="glm-5.3-flash"
                autoComplete="off"
                spellCheck={false}
              />
              <select
                aria-label="模型名预设"
                value={presetValue(primary.modelName)}
                onChange={(event) => {
                  const value = event.target.value;
                  if (value) setPrimary({ ...primary, modelName: value });
                }}
                className={`${SELECT_CLASS} shrink-0`}
              >
                <option value="">预设</option>
                {MODEL_PRESETS.map((preset) => (
                  <option key={preset} value={preset}>
                    {preset}
                  </option>
                ))}
              </select>
            </div>
          </Field>
        </div>
      </section>

      <Separator />

      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-medium">ASR 服务</h3>
          <Badge
            variant="secondary"
            className={
              settings.asr.has_api_key
                ? "text-(--color-success)"
                : "text-(--color-muted)"
            }
          >
            {settings.asr.has_api_key ? "已配置 Key" : "默认复用主服务商"}
          </Badge>
        </div>
        <EndpointFields
          idPrefix="asr"
          value={asr}
          onChange={setAsr}
          placeholders={{
            baseUrl: "留空复用主服务商",
            modelName: "留空复用主服务商",
          }}
          apiKeyPlaceholder={keyPlaceholder(
            settings.asr.has_api_key,
            "留空复用主服务商",
          )}
        />
      </section>

      <Separator />

      <section>
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm font-medium">
            高级：按层覆盖
            <Badge variant="secondary" className="font-normal text-(--color-muted)">
              可选
            </Badge>
          </span>
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            onClick={() => setAdvancedOpen((value) => !value)}
            aria-expanded={advancedOpen}
            aria-controls={advancedContentId}
            aria-label={advancedOpen ? "收起高级模型设置" : "展开高级模型设置"}
            className="text-(--color-muted)"
          >
            <ChevronDown
              className={`transition-transform ${advancedOpen ? "rotate-180" : ""}`}
            />
          </Button>
        </div>

        {advancedOpen && (
          <div id={advancedContentId} className="mt-3 space-y-3">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="L1 视觉模型" htmlFor="layer-l1">
                <Input
                  id="layer-l1"
                  list={LAYER_PRESET_LIST_ID}
                  value={layers.visual}
                  onChange={(event) =>
                    setLayers({ ...layers, visual: event.target.value })
                  }
                  placeholder="默认同主服务商"
                  autoComplete="off"
                  spellCheck={false}
                />
              </Field>
              <Field label="L2-L4 文本模型" htmlFor="layer-text">
                <Input
                  id="layer-text"
                  list={LAYER_PRESET_LIST_ID}
                  value={layers.text}
                  onChange={(event) =>
                    setLayers({ ...layers, text: event.target.value })
                  }
                  placeholder="默认同主服务商"
                  autoComplete="off"
                  spellCheck={false}
                />
              </Field>
            </div>
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-baseline gap-2">
                <span className="text-sm font-medium">锚点确认</span>
                <span className="text-xs text-(--color-muted)">生成锚点后暂停</span>
              </div>
              <Switch
                checked={anchorReview}
                onCheckedChange={setAnchorReview}
                aria-label="锚点确认"
              />
            </div>
          </div>
        )}

        <datalist id={LAYER_PRESET_LIST_ID}>
          {MODEL_PRESETS.map((preset) => (
            <option key={preset} value={preset} />
          ))}
        </datalist>
      </section>
    </form>
  );
}

export default function SettingsPage() {
  const settingsQuery = useModelSettings();
  const saveMutation = useSaveModelSettings();
  const settings = settingsQuery.data;

  const [activePanel, setActivePanel] = useState<"help" | "models" | null>(null);
  const [saved, setSaved] = useState(false);
  const [updateState, setUpdateState] = useState<UpdateState>({ status: "idle" });
  const updateRef = useRef<Update | null>(null);
  const savedTimer = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (savedTimer.current !== null) window.clearTimeout(savedTimer.current);
    };
  }, []);

  const openPanel = (panel: "help" | "models") => {
    if (panel === "models") saveMutation.reset();
    setActivePanel(panel);
  };

  const closePanel = () => {
    setActivePanel(null);
  };

  const handleSave = (payload: ModelSettingsPayload) => {
    setSaved(false);
    saveMutation.mutate(payload, {
      onSuccess: () => {
        setActivePanel(null);
        setSaved(true);
        if (savedTimer.current !== null) window.clearTimeout(savedTimer.current);
        savedTimer.current = window.setTimeout(() => setSaved(false), 2000);
      },
    });
  };

  const checkForUpdate = async () => {
    if (!isTauri()) {
      setUpdateState({ status: "error", message: "仅桌面版支持在线更新" });
      return;
    }
    setUpdateState({ status: "checking" });
    try {
      const update = await check();
      if (update === null) {
        setUpdateState({ status: "latest" });
        return;
      }
      updateRef.current = update;
      setUpdateState({ status: "available", version: update.version });
      publishUpdateNotice({ version: update.version, notes: update.body });
    } catch (error) {
      setUpdateState({ status: "error", message: errorMessage(error) });
    }
  };

  const installUpdate = async (version: string) => {
    const update = updateRef.current;
    if (update === null) {
      setUpdateState({ status: "error", message: "更新信息已失效，请重新检查" });
      return;
    }
    setUpdateState({ status: "downloading", version });
    let contentLength = 0;
    let downloaded = 0;
    try {
      await update.downloadAndInstall((event) => {
        if (event.event === "Started") {
          contentLength = event.data.contentLength ?? 0;
        } else if (event.event === "Progress") {
          downloaded += event.data.chunkLength;
          if (contentLength > 0) {
            setUpdateState({
              status: "downloading",
              version,
              percent: Math.min(
                100,
                Math.round((downloaded / contentLength) * 100),
              ),
            });
          }
        }
      });
      await relaunch();
    } catch (error) {
      setUpdateState({ status: "error", message: errorMessage(error) });
    }
  };

  const handleUpdateClick = () => {
    if (updateState.status === "available") {
      void installUpdate(updateState.version);
      return;
    }
    void checkForUpdate();
  };

  const updateStatus = updateStatusText(updateState);

  const modelConfigured = settings?.default_model.has_api_key ?? false;
  const modelStatus = settingsQuery.isError
    ? "读取失败"
    : settings === undefined
      ? "读取中…"
      : modelConfigured
        ? "已配置"
        : "未配置";

  return (
    <PageShell
      title="设置"
      description="模型服务、数据位置与更新"
      actions={
        saved ? (
          <span
            role="status"
            className="flex items-center gap-1 text-xs text-(--color-success)"
          >
            <Check size={14} aria-hidden="true" />
            已保存
          </span>
        ) : undefined
      }
    >
      <div className="mx-auto w-full max-w-3xl">
        <Card className="gap-0 p-0">
          <SettingsRow
            icon={BookOpen}
            title="使用说明"
            subtitle="从导入视频到报告入库"
            onClick={() => openPanel("help")}
          />
          <Separator />
          <SettingsRow
            icon={Cpu}
            title="模型服务"
            subtitle="模型、Base URL 与 API Key"
            onClick={() => openPanel("models")}
            meta={
              <span
                className={`flex shrink-0 items-center gap-1.5 text-xs ${
                  modelConfigured ? "text-(--color-success)" : "text-(--color-muted)"
                }`}
              >
                {settings !== undefined && !settingsQuery.isError && (
                  <span
                    aria-hidden="true"
                    className="size-1.5 rounded-full bg-current"
                  />
                )}
                {modelStatus}
              </span>
            }
          />
          <Separator />

          <StorageSettings />

          <Separator />

          <div className="flex w-full items-center gap-3 px-4 py-3.5 sm:px-5">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-(--color-panel) text-(--color-muted)">
              <RefreshCw size={17} aria-hidden="true" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium">软件更新</span>
              <span className="mt-0.5 block text-[11px] text-(--color-muted)">
                版本与更新检查
              </span>
            </span>
            <div className="flex shrink-0 flex-col items-end gap-1">
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs text-(--color-muted)">
                  v{APP_VERSION}
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="xs"
                  onClick={handleUpdateClick}
                  disabled={
                    updateState.status === "checking" ||
                    updateState.status === "downloading"
                  }
                >
                  {updateState.status === "checking"
                    ? "检查中…"
                    : updateState.status === "downloading"
                      ? "更新中…"
                      : updateState.status === "available"
                        ? `更新到 v${updateState.version}`
                        : "检查更新"}
                </Button>
              </div>
              {updateStatus !== null && (
                <span
                  role="status"
                  className={`text-[11px] ${
                    updateState.status === "error"
                      ? "text-(--color-danger)"
                      : updateState.status === "latest"
                        ? "text-(--color-success)"
                        : "text-(--color-muted)"
                  }`}
                >
                  {updateStatus}
                </span>
              )}
            </div>
          </div>
        </Card>
      </div>

      <SettingsDialog
        open={activePanel === "help"}
        title="使用说明"
        description="DramaTear 使用流程与常见问题"
        onOpenChange={(open) => {
          if (!open) closePanel();
        }}
      >
        <HelpContent />
      </SettingsDialog>

      <SettingsDialog
        open={activePanel === "models"}
        title="模型服务"
        description="配置主服务商、ASR 与按层模型覆盖"
        onOpenChange={(open) => {
          if (!open) closePanel();
        }}
        footer={
          <>
            <Button
              type="button"
              variant="outline"
              disabled={saveMutation.isPending}
              onClick={closePanel}
            >
              取消
            </Button>
            <Button
              type="submit"
              form="model-settings-form"
              disabled={settings === undefined || saveMutation.isPending}
            >
              {saveMutation.isPending ? <Spinner /> : <Save />}
              {saveMutation.isPending ? "保存中…" : "保存"}
            </Button>
          </>
        }
      >
        {settings !== undefined ? (
          <ModelSettingsForm
            key={settingsQuery.dataUpdatedAt}
            settings={settings}
            error={
              saveMutation.isError ? errorMessage(saveMutation.error) : undefined
            }
            onSubmit={handleSave}
          />
        ) : settingsQuery.isError ? (
          <ErrorNotice
            message={errorMessage(settingsQuery.error)}
            onRetry={() => void settingsQuery.refetch()}
          />
        ) : (
          <ModelSettingsLoading />
        )}
      </SettingsDialog>
    </PageShell>
  );
}
