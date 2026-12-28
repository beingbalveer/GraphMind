import type {
  WeeklyKnowledgeReport,
  WeeklyReportAction,
  WeeklyReportActionResponse,
} from "@graphmind/shared";
import { apiClient } from "./apiClient";

const reportsBase = (workspaceId: string) =>
  "/workspaces/" +
  encodeURIComponent(workspaceId) +
  "/curator/reports";

export const getWeeklyReport = (
  workspaceId: string,
  signal?: AbortSignal
) =>
  apiClient.get<WeeklyKnowledgeReport>(
    reportsBase(workspaceId) + "/weekly",
    signal ? { signal } : undefined
  );

export const dismissWeeklyReport = (
  workspaceId: string,
  reportId: string
) =>
  apiClient.post<WeeklyKnowledgeReport>(
    reportsBase(workspaceId) +
      "/" +
      encodeURIComponent(reportId) +
      "/dismiss",
    {}
  );

export const applyWeeklyReportItemAction = (
  workspaceId: string,
  reportId: string,
  itemId: string,
  action: WeeklyReportAction
) =>
  apiClient.post<WeeklyReportActionResponse>(
    reportsBase(workspaceId) +
      "/" +
      encodeURIComponent(reportId) +
      "/items/" +
      encodeURIComponent(itemId) +
      "/actions",
    { action }
  );
