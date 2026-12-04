/** 项目聚合：L3 弧卡债账本/信息差与 L4 全剧卡引擎/钩子/借鉴清单。 */

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import type { ShowCard } from "../../api/artifacts";
import { useProjectCards } from "../../api/artifacts";
import { errorMessage } from "../../lib/format";
import { ErrorNotice, Spinner } from "../States";
import { Tag } from "../Tag";
import { formatSeconds } from "./helpers";

export function ProjectL3Card({
  projectId,
  available,
}: {
  projectId: number;
  available: boolean;
}) {
  const query = useProjectCards(projectId, "l3", available);
  const card = query.data;
  const debts = card?.debts ?? [];
  const infoGaps = card?.info_gaps ?? [];
  const villainCount = card?.villain_escalations?.length ?? 0;

  return (
    <Card className="gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-medium">L3 弧卡</h3>
        {!available && <Tag tone="neutral">未生成</Tag>}
        {card?.partial && <Tag tone="warning">单集样本</Tag>}
        {card && <Badge variant="secondary">债 {debts.length}</Badge>}
        {card && <Badge variant="secondary">信息差 {infoGaps.length}</Badge>}
        {villainCount > 0 && (
          <Badge variant="secondary">反派加码 {villainCount}</Badge>
        )}
      </div>

      {!available ? null : query.isPending ? (
        <p className="flex items-center gap-2 text-xs text-(--color-muted)">
          <Spinner />
          加载中
        </p>
      ) : query.isError ? (
        <ErrorNotice
          message={errorMessage(query.error)}
          onRetry={() => void query.refetch()}
        />
      ) : card ? (
        <>
          {debts.length === 0 ? (
            <p className="text-xs text-(--color-muted)">无债条目</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[40rem] text-left text-xs">
                <thead className="text-(--color-muted)">
                  <tr className="border-b border-(--color-border)">
                    <th className="py-1.5 pr-3 font-normal">内容</th>
                    <th className="py-1.5 pr-3 font-normal">立债</th>
                    <th className="py-1.5 pr-3 font-normal">见证</th>
                    <th className="py-1.5 pr-3 font-normal">加码</th>
                    <th className="py-1.5 font-normal">预计兑现</th>
                  </tr>
                </thead>
                <tbody>
                  {debts.map((debt, index) => (
                    <tr
                      key={index}
                      className="border-b border-(--color-border) align-top last:border-0"
                    >
                      <td className="py-1.5 pr-3 break-words">
                        {debt.content || "—"}
                      </td>
                      <td className="py-1.5 pr-3 whitespace-nowrap">
                        {debt.established_at
                          ? `EP${debt.established_at.ep ?? "?"} · ${formatSeconds(debt.established_at.t)}s`
                          : "—"}
                      </td>
                      <td className="py-1.5 pr-3">
                        {(debt.witnesses ?? []).join("、") || "—"}
                      </td>
                      <td className="py-1.5 pr-3">
                        {(debt.escalations ?? [])
                          .map(
                            (item) =>
                              `${item.content ?? ""}${
                                item.ep != null ? `（EP${item.ep}）` : ""
                              }`,
                          )
                          .filter(Boolean)
                          .join("；") || "—"}
                      </td>
                      <td className="py-1.5 whitespace-nowrap">
                        {debt.expected_payoff_episode != null
                          ? `EP${debt.expected_payoff_episode}`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {infoGaps.length > 0 && (
            <div className="space-y-1.5">
              <h4 className="text-xs text-(--color-muted)">信息差</h4>
              {infoGaps.map((gap, index) => (
                <div
                  key={index}
                  className="rounded-lg border border-(--color-border) px-2.5 py-2 text-xs"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    {gap.when && (
                      <Badge variant="secondary">
                        EP{gap.when.ep ?? "?"} · {formatSeconds(gap.when.t)}s
                      </Badge>
                    )}
                    {gap.audience_knows_more && (
                      <Tag tone="accent">观众知情更多</Tag>
                    )}
                  </div>
                  <p className="mt-1 leading-relaxed break-words">
                    {gap.who_knows_what || "—"}
                  </p>
                </div>
              ))}
            </div>
          )}
        </>
      ) : null}
    </Card>
  );
}

export function ProjectL4Card({
  projectId,
  available,
}: {
  projectId: number;
  available: boolean;
}) {
  const query = useProjectCards(projectId, "l4", available);
  const card = query.data;
  const engines = card?.engines ?? [];
  const distribution = Object.entries(card?.hook_distribution ?? {});
  const checklist = card?.borrow_checklist ?? [];

  return (
    <Card className="gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-medium">L4 全剧卡</h3>
        {!available && <Tag tone="neutral">未生成</Tag>}
        {card?.partial && <Tag tone="warning">单集样本</Tag>}
        {card && <Badge variant="secondary">借鉴 {checklist.length}</Badge>}
      </div>

      {!available ? null : query.isPending ? (
        <p className="flex items-center gap-2 text-xs text-(--color-muted)">
          <Spinner />
          加载中
        </p>
      ) : query.isError ? (
        <ErrorNotice
          message={errorMessage(query.error)}
          onRetry={() => void query.refetch()}
        />
      ) : card ? (
        <L4CardBody card={card} engines={engines} distribution={distribution} checklist={checklist} />
      ) : null}
    </Card>
  );
}

function L4CardBody({
  card,
  engines,
  distribution,
  checklist,
}: {
  card: ShowCard;
  engines: ShowCard["engines"];
  distribution: Array<[string, number]>;
  checklist: ShowCard["borrow_checklist"];
}) {
  const engineList = engines ?? [];
  const checklistItems = checklist ?? [];
  const hookNote = card.hook_distribution_note?.trim();
  const curveNote = card.hook_analysis?.intensity_curve_note?.trim();

  return (
    <>
      {engineList.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-(--color-muted)">引擎</span>
          {engineList.map((engine, index) => (
            <Tag key={`${engine.engine ?? index}`} tone="accent">
              {engine.engine ?? "—"}
              {(engine.evidence_eps?.length ?? 0) > 0
                ? ` · EP${engine.evidence_eps?.join("/")}`
                : ""}
            </Tag>
          ))}
        </div>
      )}

      {distribution.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-(--color-muted)">钩子</span>
          {distribution.map(([category, count]) => (
            <Badge key={category} variant="outline">
              {category} ×{count}
            </Badge>
          ))}
        </div>
      )}

      {hookNote && (
        <p className="text-xs leading-relaxed break-words text-(--color-muted)">
          {hookNote}
        </p>
      )}
      {curveNote && (
        <p className="text-xs leading-relaxed break-words text-(--color-muted)">
          {curveNote}
        </p>
      )}

      {checklistItems.length > 0 && (
        <div className="space-y-1.5">
          {checklistItems.map((item, index) => (
            <div
              key={`${item.q_no ?? index}`}
              className="rounded-lg border border-(--color-border) px-2.5 py-2 text-xs"
            >
              <div className="flex items-start gap-2">
                <Badge
                  variant="secondary"
                  className="shrink-0 font-mono text-[11px]"
                >
                  Q{item.q_no ?? index + 1}
                </Badge>
                <span className="min-w-0 flex-1 font-medium break-words">
                  {item.question || "—"}
                </span>
              </div>
              <p className="mt-1 leading-relaxed break-words text-(--color-muted)">
                {item.answer || "—"}
              </p>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
