/** 保留报告详情的直达链接。旧列表入口回到工作台。 */

import { Navigate, useParams } from "react-router-dom";
import { ShowDetailView } from "../components/ShowViews";

export default function ReportsPage() {
  const { showId } = useParams<{ showId: string }>();
  const id = Number(showId);
  if (!Number.isInteger(id) || id <= 0) return <Navigate to="/" replace />;
  return <ShowDetailView showId={id} backTo="/" preferTaskBack />;
}
