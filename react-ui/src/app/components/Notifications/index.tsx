import React, { useEffect, useRef, useState } from "react";
import { Button, Loading, Tag } from "@wfp/react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faBell, faXmark } from "@fortawesome/free-solid-svg-icons";
import { Link, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useNotifications } from "../../contexts/NotificationsContext";
import {
  fetchNotificationHistory,
  formatNotificationDate,
  SurveyNotification,
} from "../../utils/notifications";
import ReleaseTags from "./ReleaseTags";

export function NotificationFeed({
  onNavigate,
  compact = false,
}: {
  onNavigate?: () => void;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const {
    notifications: panelNotifications,
    loading: panelLoading,
    error: panelError,
    actionError,
    pendingIds,
    language,
    refresh: panelRefresh,
    acknowledge,
    account,
  } = useNotifications();
  const [history, setHistory] = useState<{
    items: SurveyNotification[];
    key: string;
    loading: boolean;
    error: unknown;
    count: number;
    next: boolean;
    previous: boolean;
  }>({
    items: [],
    key: "",
    loading: true,
    error: null,
    count: 0,
    next: false,
    previous: false,
  });
  const [attempt, setAttempt] = useState(0);
  const identity = `${account}:${language}`;
  const [pagination, setPagination] = useState({ identity, page: 1 });
  const page = pagination.identity === identity ? pagination.page : 1;
  const historyKey = `${identity}:${page}`;
  useEffect(() => {
    if (compact || !account) return;
    const controller = new AbortController();
    setHistory((current) => ({
      ...current,
      items: current.key === historyKey ? current.items : [],
      count: current.key.startsWith(`${identity}:`) ? current.count : 0,
      next: current.key.startsWith(`${identity}:`) && current.next,
      previous: current.key.startsWith(`${identity}:`) && current.previous,
      key: historyKey,
      loading: true,
      error: null,
    }));
    fetchNotificationHistory(language, controller.signal, page)
      .then((result) => {
        if (!controller.signal.aborted)
          setHistory({
            items: result.results,
            count: result.count,
            next: !!result.next,
            previous: !!result.previous,
            key: historyKey,
            loading: false,
            error: null,
          });
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          if (page > 1 && error?.response?.status === 404) {
            setPagination({ identity, page: 1 });
          } else
            setHistory((current) => ({
              ...current,
              key: historyKey,
              loading: false,
              error,
            }));
        }
      });
    return () => controller.abort();
  }, [
    compact,
    account,
    language,
    panelNotifications,
    attempt,
    historyKey,
    page,
    identity,
  ]);
  const notifications = compact
    ? panelNotifications
    : history.key === historyKey
      ? history.items
      : [];
  const loading = compact
    ? panelLoading
    : history.loading || history.key !== historyKey;
  const error = compact ? panelError : history.error;
  const refresh = compact
    ? panelRefresh
    : () => setAttempt((value) => value + 1);
  return (
    <div className="notification-feed-wrapper" aria-busy={loading}>
      {loading && notifications.length === 0 && (
        <div className="notification-feed__status" role="status">
          <Loading small withOverlay={false} />
          {t("notifications.loading")}
        </div>
      )}
      {!!error && (
        <div className="notification-feedback" role="alert">
          <p>{t("notifications.loadError")}</p>
          <Button
            small
            kind="secondary"
            onClick={() => {
              refresh();
            }}
          >
            {t("notifications.retry")}
          </Button>
        </div>
      )}
      {!!actionError && (
        <p className="notification-feedback" role="alert">
          {t("notifications.actionError")}
        </p>
      )}
      {!loading && !error && notifications.length === 0 && (
        <div className="notification-feed__empty">
          <FontAwesomeIcon icon={faBell} aria-hidden="true" />
          <p>{t("notifications.empty")}</p>
        </div>
      )}
      <ul
        className={`notification-feed${compact ? " notification-feed--compact" : ""}`}
      >
        {notifications.map((item) => (
          <li
            lang={item.language}
            dir="auto"
            key={item.id}
            className={`notification-feed__item${item.is_read ? "" : " notification-feed__item--unread"}`}
          >
            <div className="notification-feed__content">
              <div className="notification-feed__meta">
                <Tag
                  className="notification-feed__badge"
                  type={item.is_read ? "custom" : "info"}
                >
                  {t(item.is_read ? "notifications.read" : "notifications.new")}
                </Tag>
                <time dateTime={item.publish_at}>
                  {formatNotificationDate(item.publish_at, language)}
                </time>
              </div>
              <Link
                className="notification-feed__title"
                to={`/notifications/${item.id}`}
                target={compact ? "_blank" : undefined}
                rel={compact ? "noopener noreferrer" : undefined}
                onClick={onNavigate}
              >
                {item.title}
              </Link>
              <ReleaseTags tags={item.tags} />
              {!compact && item.release_id && (
                <Link to={`/releases/${item.release_id}`}>
                  {t("notifications.releaseNotes")}
                </Link>
              )}
              {item.abstract && (
                <p className="notification-feed__summary">{item.abstract}</p>
              )}
            </div>
            {compact && (
              <Button
                small
                kind="ghost"
                className="notification-feed__dismiss"
                icon={<FontAwesomeIcon icon={faXmark} aria-hidden="true" />}
                title={t("notifications.dismiss")}
                disabled={pendingIds.includes(item.id)}
                aria-label={t("notifications.dismissNamed", {
                  title: item.title,
                })}
                onClick={() => {
                  acknowledge(item.id, "dismiss");
                }}
              >
                {compact ? undefined : t("notifications.dismiss")}
              </Button>
            )}
          </li>
        ))}
      </ul>
      {!compact &&
        history.key.startsWith(`${identity}:`) &&
        history.count > 0 && (
          <nav
            className="notification-history-pagination"
            aria-label={t("notifications.pagination")}
          >
            <Button
              small
              kind="secondary"
              disabled={loading || !!error || !history.previous}
              onClick={() =>
                setPagination({ identity, page: Math.max(1, page - 1) })
              }
            >
              {t("actions.previous")}
            </Button>
            <span aria-live="polite">
              {t("notifications.historyPage", { page, count: history.count })}
            </span>
            <Button
              small
              kind="secondary"
              disabled={loading || !!error || !history.next}
              onClick={() => setPagination({ identity, page: page + 1 })}
            >
              {t("actions.next")}
            </Button>
          </nav>
        )}
    </div>
  );
}

export default function NotificationBell() {
  const { t } = useTranslation();
  const { notifications, refresh } = useNotifications();
  const [open, setOpen] = useState(false);
  const [panelTop, setPanelTop] = useState(80);
  const wrapper = useRef<HTMLLIElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const location = useLocation();
  const unread = notifications.filter((item) => !item.is_read).length;

  useEffect(() => {
    setOpen(false);
  }, [location.pathname]);
  useEffect(() => {
    if (!open) return undefined;
    const positionPanel = () => {
      if (trigger.current)
        setPanelTop(trigger.current.getBoundingClientRect().bottom + 8);
    };
    positionPanel();
    const outside = (event: MouseEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    };
    const focusOutside = (event: FocusEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    document.addEventListener("focusin", focusOutside);
    window.addEventListener("resize", positionPanel);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", escape);
      document.removeEventListener("focusin", focusOutside);
      window.removeEventListener("resize", positionPanel);
    };
  }, [open]);

  return (
    <li className="wfp--main-navigation__item notification-menu" ref={wrapper}>
      <Button
        ref={trigger}
        kind="ghost"
        className="notification-menu__trigger"
        aria-label={
          unread
            ? t("notifications.unreadCount", { count: unread })
            : t("notifications.title")
        }
        aria-expanded={open}
        aria-controls="notification-panel"
        onClick={() => {
          if (!open) refresh();
          setOpen(!open);
        }}
      >
        <span className="notification-menu__icon">
          <FontAwesomeIcon icon={faBell} aria-hidden="true" />
          {unread > 0 && (
            <span className="notification-menu__marker" aria-hidden="true" />
          )}
        </span>
        <span>{t("notifications.title")}</span>
      </Button>
      {open && (
        <section
          id="notification-panel"
          aria-labelledby="notification-panel-heading"
          className="notification-menu__panel"
          style={
            {
              "--notification-panel-top": `${panelTop}px`,
            } as React.CSSProperties
          }
        >
          <div className="notification-menu__heading">
            <h2 id="notification-panel-heading">{t("notifications.title")}</h2>
            <Button
              small
              kind="ghost"
              className="notification-menu__close"
              aria-label={t("notifications.close")}
              title={t("notifications.close")}
              icon={<FontAwesomeIcon icon={faXmark} aria-hidden="true" />}
              onClick={() => {
                setOpen(false);
                trigger.current?.focus();
              }}
            />
          </div>
          <div className="notification-menu__body">
            <NotificationFeed compact onNavigate={() => setOpen(false)} />
          </div>
          <div className="notification-menu__links">
            <Link
              to="/notifications"
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => setOpen(false)}
            >
              {t("notifications.viewAll")}
            </Link>
          </div>
        </section>
      )}
    </li>
  );
}
