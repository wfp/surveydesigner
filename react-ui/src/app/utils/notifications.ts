import { Cookies } from "react-cookie";
import { API } from ".";

export interface SurveyNotification {
  tags?: ReleaseTag[];
  is_dismissed?: boolean;
  id: number;
  release_id: number | null;
  language: string;
  title: string;
  abstract: string;
  publish_at: string;
  expires_at: string | null;
  is_read: boolean;
}

export interface NotificationDetail extends SurveyNotification {
  body: string;
  body_markdown?: string;
}

export interface ReleaseDetail {
  tags?: ReleaseTag[];
  id: number;
  business_version: string;
  language: string;
  title: string;
  body: string;
  body_markdown?: string;
  released_at: string | null;
  published_at: string;
}

export type NotificationAction = "read" | "dismiss";
export interface NotificationAcknowledgement {
  id: number;
  state: "read" | "dismissed";
  read_at: string;
  dismissed: boolean;
}

export class UnexpectedResponseError extends Error {
  constructor(endpoint: string) {
    super(`Unexpected response from ${endpoint}`);
    this.name = "UnexpectedResponseError";
  }
}

export interface ReleaseTag {
  id: number;
  name: string;
}

export const fetchNotifications = async (
  lang: string,
  signal: AbortSignal,
  includeDismissed = false,
) => {
  const { data } = await API.get<SurveyNotification[]>("/notifications/", {
    params: { lang, ...(includeDismissed ? { include_dismissed: true } : {}) },
    signal,
  });
  // A proxy (e.g. CloudFront's SPA fallback) can answer an API error with
  // index.html and status 200. Treat anything but a list as a failed request,
  // so callers keep their retry/error handling instead of crashing on it.
  if (!Array.isArray(data))
    throw new UnexpectedResponseError("/notifications/");
  return data;
};

export const fetchNotification = async (
  id: number,
  lang: string,
  signal: AbortSignal,
) =>
  (
    await API.get<NotificationDetail>(`/notifications/${id}/`, {
      params: { lang },
      signal,
    })
  ).data;

export interface NotificationHistoryPage {
  count: number;
  next: string | null;
  previous: string | null;
  results: SurveyNotification[];
}

export async function fetchNotificationHistory(
  lang: string,
  signal: AbortSignal,
  page = 1,
): Promise<NotificationHistoryPage> {
  const { data } = await API.get<NotificationHistoryPage>(
    "/notifications/history/",
    { params: { lang, page }, signal },
  );
  if (
    !data ||
    !Array.isArray(data.results) ||
    !Number.isInteger(data.count) ||
    data.count < 0 ||
    !(data.next === null || typeof data.next === "string") ||
    !(data.previous === null || typeof data.previous === "string")
  )
    throw new UnexpectedResponseError("/notifications/history/");
  return data;
}

export const fetchRelease = async (
  id: number | "latest",
  lang: string,
  signal: AbortSignal,
) =>
  (
    await API.get<ReleaseDetail>(`/releases/${id}/`, {
      params: { lang },
      signal,
    })
  ).data;

export const acknowledgeNotification = async (
  id: number,
  action: NotificationAction,
  signal: AbortSignal,
) =>
  (
    await API.post<NotificationAcknowledgement>(
      `/notifications/${id}/acknowledge/`,
      { action },
      { signal, headers: { "X-CSRFToken": new Cookies().get("csrftoken") } },
    )
  ).data;

export function formatNotificationDate(value: string, language: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  try {
    return new Intl.DateTimeFormat(language, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(date);
  } catch {
    return new Intl.DateTimeFormat("en", {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(date);
  }
}
