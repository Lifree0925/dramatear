/** 设置：模型服务内的主服务商、ASR 与按层模型覆盖，卡片式布局对齐 mangatrans。 */

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { BookOpen, Check, ChevronDown, ChevronRight, Save } from "lucide-react";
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
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "../lib/format";

const MODEL_PRESETS = [
  "glm-5.3-flash",
  "glm-5.3-flashx",
  "glm-5.3",
  "glm-5-turbo",
] as const;

const TEXT_LAYER_KEYS = ["L2", "L3", "L4"] as const;

const LAYER_PRESET_LIST_ID = "layer-model-presets";

interface LayerDrafts {
  visual: string;
  text: string;
}

const HELP_SECTIONS: { title: string; items: string[] }[] = [
  {
    title: "主服务商",
    items: [
      "Base URL 填到接口版本路径，例如 GLM：https://open.bigmodel.cn/api/paas/v4。",
      "模型名可从预设选择，也可以直接填写服务商提供的其他模型名。",
      "API Key 只保存在本机后端，页面仅显示是否已配置，不回显明文。",
      "Key 输入框留空保存表示沿用已配置 Key；清空其他字段后保存即可移除对应配置。",
    ],
  },
  {
    title: "ASR 服务",
    items: [
      "默认复用主服务商，留空即可；需要独立语音识别服务时再填写 ASR 配置。",
      "GLM 的 audio 接口限 30 秒以内音频，长视频请配置其他 ASR 服务。",
      "ASR 只要填写 Base URL 就会启用独立配置，Key、模型名按该服务商填写。",
    ],
  },
  {
    title: "按层覆盖",
    items: [
      "L1 处理视觉理解，L2–L4 处理文本生成；留空即沿用主服务商。",
      "L2–L4 共用文本模型槽位，保存后三层同步写入。",
      "清空槽位并保存即可移除该层覆盖；已保存层的 Base URL 与 Key 会保留。",
    ],
  },
  {
    title: "常见问题",
    items: [
      "认证失败：检查 API Key 是否有效、Base URL 是否包含正确的版本路径。",
      "模型不可用：确认模型名与账号权限匹配，GLM 常用 glm-5.3-flash、glm-5.3 等。",
      "长视频拆解失败：优先检查 ASR 是否因音频超限未转录完成。",
    ],
  },
];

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
): ModelSettingsPayload {
  return {
    default_model: toPayload(primary),
    asr: toPayload(asr),
    layer_overrides: buildLayerOverrides(settings, layers),
  };
}

function presetValue(modelName: string): string {
  const value = modelName.trim();
  return MODEL_PRESETS.some((preset) => preset === value) ? value : "";
}

function SettingsSkeleton() {
  return (
    <Card className="gap-0 p-0" aria-hidden="true">
      <div className="px-5 py-4">
        <Skeleton className="h-4 w-20" />
      </div>
      <Separator />
      {[0, 1, 2].map((section) => (
        <div key={section}>
          <div className="space-y-4 p-5">
            <Skeleton className="h-4 w-24" />
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5 sm:col-span-2">
                <Skeleton className="h-3 w-14" />
                <Skeleton className="h-9 w-full" />
              </div>
              <div className="space-y-1.5">
                <Skeleton className="h-3 w-14" />
                <Skeleton className="h-9 w-full" />
              </div>
              <div className="space-y-1.5">
                <Skeleton className="h-3 w-14" />
                <Skeleton className="h-9 w-full" />
              </div>
            </div>
          </div>
          <Separator />
        </div>
      ))}
    </Card>
  );
}

interface SettingsFormProps {
  settings: ModelSettings;
  onSave: (payload: ModelSettingsPayload) => void;
}

function SettingsForm({ settings, onSave }: SettingsFormProps) {
  const [primary, setPrimary] = useState<EndpointValue>(() =>
    fromEndpoint(settings.default_model),
  );
  const [asr, setAsr] = useState<EndpointValue>(() => fromEndpoint(settings.asr));
  const [layers, setLayers] = useState<LayerDrafts>(() => layerDrafts(settings));
  const [helpOpen, setHelpOpen] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const advancedContentId = useId();

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSave(buildPayload(settings, primary, asr, layers));
  };

  return (
    <>
      <form id="settings-form" onSubmit={handleSubmit} className="space-y-4">
        <Card className="gap-0 p-0">
          <Button
            type="button"
            variant="ghost"
            onClick={() => setHelpOpen(true)}
            className="h-auto w-full justify-start gap-3 rounded-xl px-5 py-4 hover:bg-(--color-panel)"
          >
            <BookOpen size={18} className="shrink-0 text-(--color-muted)" />
            <span className="min-w-0 flex-1 text-left">
              <span className="block text-sm font-medium">使用说明</span>
              <span className="mt-0.5 block text-xs text-(--color-muted)">
                Base URL、API Key 与 ASR 配置
              </span>
            </span>
            <ChevronRight size={16} className="shrink-0 text-(--color-muted)" />
          </Button>
        </Card>

        <Card className="gap-0 p-0">
          <div className="px-5 py-4">
            <h2 className="text-sm font-semibold">模型服务</h2>
          </div>
          <Separator />

          <section>
            <div className="flex items-center gap-2 px-5 pt-4">
              <h3 className="text-sm font-medium">主服务商</h3>
              <Badge
                variant="secondary"
                className={
                  settings.default_model.has_api_key
                    ? "text-emerald-600"
                    : "text-(--color-muted)"
                }
              >
                {settings.default_model.has_api_key ? "已配置 Key" : "未配置 Key"}
              </Badge>
            </div>
            <div className="grid gap-4 p-5 sm:grid-cols-2">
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
                    className="h-8 shrink-0 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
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

          <section>
            <div className="flex items-center gap-2 px-5 pt-4">
              <h3 className="text-sm font-medium">ASR 服务</h3>
              <Badge
                variant="secondary"
                className={
                  settings.asr.has_api_key
                    ? "text-emerald-600"
                    : "text-(--color-muted)"
                }
              >
                {settings.asr.has_api_key ? "已配置 Key" : "默认复用主服务商"}
              </Badge>
            </div>
            <div className="p-5">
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
            </div>
          </section>

          <Separator />

          <section>
            <Button
              type="button"
              variant="ghost"
              onClick={() => setAdvancedOpen((value) => !value)}
              aria-expanded={advancedOpen}
              aria-controls={advancedContentId}
              className="h-auto w-full justify-between rounded-none px-5 py-4 hover:bg-(--color-panel)"
            >
              <span className="flex items-center gap-2 text-sm font-medium">
                高级：按层覆盖
                <Badge variant="secondary" className="font-normal text-(--color-muted)">
                  可选
                </Badge>
              </span>
              <ChevronDown
                size={16}
                className={`shrink-0 text-(--color-muted) transition-transform ${advancedOpen ? "rotate-180" : ""}`}
              />
            </Button>
            {advancedOpen && (
              <div id={advancedContentId}>
                <Separator />
                <div className="grid gap-4 p-5 sm:grid-cols-2">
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
                <datalist id={LAYER_PRESET_LIST_ID}>
                  {MODEL_PRESETS.map((preset) => (
                    <option key={preset} value={preset} />
                  ))}
                </datalist>
              </div>
            )}
          </section>
        </Card>
      </form>

      <Dialog open={helpOpen} onOpenChange={setHelpOpen}>
        <DialogContent className="max-h-[80vh] sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>使用说明</DialogTitle>
          </DialogHeader>
          <div className="max-h-[60vh] space-y-5 overflow-y-auto pr-1">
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
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function SettingsPage() {
  const settingsQuery = useModelSettings();
  const saveMutation = useSaveModelSettings();
  const settings = settingsQuery.data;

  const [saved, setSaved] = useState(false);
  const savedTimer = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (savedTimer.current !== null) window.clearTimeout(savedTimer.current);
    };
  }, []);

  const handleSave = (payload: ModelSettingsPayload) => {
    setSaved(false);
    saveMutation.mutate(payload, {
      onSuccess: () => {
        setSaved(true);
        if (savedTimer.current !== null) window.clearTimeout(savedTimer.current);
        savedTimer.current = window.setTimeout(() => setSaved(false), 2000);
      },
    });
  };

  return (
    <PageShell
      title="模型设置"
      actions={
        <>
          {saved && (
            <span
              role="status"
              className="flex items-center gap-1 text-xs text-emerald-600"
            >
              <Check size={14} aria-hidden="true" />
              已保存
            </span>
          )}
          <Button
            type="submit"
            form="settings-form"
            disabled={!settings || saveMutation.isPending}
          >
            {saveMutation.isPending ? <Spinner /> : <Save />}
            保存
          </Button>
        </>
      }
    >
      {settings === undefined ? (
        settingsQuery.isError ? (
          <ErrorNotice
            message={errorMessage(settingsQuery.error)}
            onRetry={() => void settingsQuery.refetch()}
          />
        ) : (
          <SettingsSkeleton />
        )
      ) : (
        <div className="space-y-4">
          {saveMutation.isError && (
            <ErrorNotice message={errorMessage(saveMutation.error)} />
          )}
          {/* 保存后重新拉取会更新 dataUpdatedAt，重建表单并清空已提交的 Key 明文 */}
          <SettingsForm
            key={settingsQuery.dataUpdatedAt}
            settings={settings}
            onSave={handleSave}
          />
        </div>
      )}
    </PageShell>
  );
}
