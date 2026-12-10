import React from "react";
import "@testing-library/jest-dom";
import { Provider } from "react-redux";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { createInstance } from "i18next";
import { I18nextProvider } from "react-i18next";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import translations from "../../../locales/en/translations.json";
import { createTestStore } from "../../redux/store";
import { NotificationsProvider } from "../../contexts/NotificationsContext";
import * as api from "../../utils/notifications";
import NotificationBell from ".";
import Nav from "../Nav";
import NotificationsPage, {
  NotificationContentPage,
} from "../../views/Notifications";

vi.mock("../../utils/notifications", async () => ({
  ...(await vi.importActual<object>("../../utils/notifications")),
  fetchNotifications: vi.fn(),
  fetchNotificationHistory: vi.fn(),
  fetchNotification: vi.fn(),
  fetchRelease: vi.fn(),
  acknowledgeNotification: vi.fn(),
}));
vi.mock("../Layout", () => ({
  default: ({ children }: React.PropsWithChildren) => <main>{children}</main>,
}));
const notice: api.NotificationDetail = {
  id: 1,
  release_id: 2,
  language: "en",
  title: "Validation improved",
  abstract: "Survey checks",
  body: "<p><strong>Safer surveys</strong></p>",
  publish_at: "2026-11-03T12:00:00Z",
  expires_at: null,
  is_read: false,
};
const read: api.NotificationAcknowledgement = {
  id: 1,
  state: "read",
  read_at: "2026-11-03T12:01:00Z",
  dismissed: false,
};
const release: api.ReleaseDetail = {
  id: 2,
  business_version: "2.1.0",
  language: "en",
  title: "Release 2.1.0",
  body: "<p>Release improvements</p>",
  released_at: "2026-11-03T12:00:00Z",
  published_at: "2026-11-03T12:00:00Z",
};
function setup({ loggedIn = true, path = "/", nav = false } = {}) {
  const i18n = createInstance();
  void i18n.init({
    lng: "en",
    resources: { en: { translation: translations } },
    initImmediate: false,
  });
  const store = createTestStore({
    auth: {
      is_logged: loggedIn,
      user: { email: "test@example.org", display_name: "Tester" },
    },
  });
  return render(
    <Provider store={store}>
      <I18nextProvider i18n={i18n}>
        <MemoryRouter initialEntries={[path]}>
          <NotificationsProvider>
            {nav ? <Nav /> : <NotificationBell />}
            <button type="button">Outside</button>
            <Routes>
              <Route path="/" element={<div />} />
              <Route path="/notifications" element={<NotificationsPage />} />
              <Route
                path="/notifications/:id"
                element={<NotificationContentPage />}
              />
              <Route
                path="/releases/:id"
                element={<NotificationContentPage release />}
              />
            </Routes>
          </NotificationsProvider>
        </MemoryRouter>
      </I18nextProvider>
    </Provider>,
  );
}
const bell = () => screen.getByRole("button", { name: /Notifications/ });
beforeEach(() => {
  vi.resetAllMocks();
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    value: "visible",
  });
  vi.mocked(api.fetchNotifications).mockResolvedValue([notice]);
  vi.mocked(api.fetchNotificationHistory).mockResolvedValue({
    count: 1,
    next: null,
    previous: null,
    results: [notice],
  });
  vi.mocked(api.fetchNotification).mockResolvedValue(notice);
  vi.mocked(api.fetchRelease).mockResolvedValue(release);
  vi.mocked(api.acknowledgeNotification).mockResolvedValue(read);
});
afterEach(cleanup);

describe("notification UI", () => {
  it("pages through history and returns to the previous page", async () => {
    vi.mocked(api.fetchNotificationHistory).mockImplementation(
      async (_language, _signal, page = 1) => ({
        count: 11,
        next: page === 1 ? "/api/notifications/history/?page=2" : null,
        previous: page === 2 ? "/api/notifications/history/?page=1" : null,
        results: [
          { ...notice, title: page === 1 ? "First page" : "Last page" },
        ],
      }),
    );
    setup({ path: "/notifications" });
    await screen.findByRole("link", { name: "First page" });
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByRole("link", { name: "Last page" });
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    expect(screen.getByText("Page 2 (11 total)")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(
      await screen.findByRole("link", { name: "First page" }),
    ).toBeVisible();
  });
  it.each([false, true])(
    "opens panel links in new tabs for read=%s without acknowledging",
    async (isRead) => {
      vi.mocked(api.fetchNotifications).mockResolvedValue([
        { ...notice, is_read: isRead },
      ]);
      setup();
      await waitFor(() => expect(api.fetchNotifications).toHaveBeenCalled());
      fireEvent.click(bell());
      const item = await screen.findByRole("link", { name: notice.title });
      const all = screen.getByRole("link", { name: "View all notifications" });
      for (const link of [item, all]) {
        expect(link).toHaveAttribute("target", "_blank");
        expect(link).toHaveAttribute("rel", "noopener noreferrer");
      }
      expect(item).toHaveAttribute("href", "/notifications/1");
      expect(all).toHaveAttribute("href", "/notifications");
      expect(
        screen.queryByRole("link", { name: /releases|latest release/i }),
      ).not.toBeInTheDocument();
      expect(api.acknowledgeNotification).not.toHaveBeenCalled();
    },
  );

  it("lists only notifications and links to their associated release notes", async () => {
    setup({ path: "/notifications" });
    const item = await screen.findByRole("link", { name: notice.title });
    expect(item).not.toHaveAttribute("target", "_blank");
    expect(screen.getByRole("link", { name: "Release notes" })).toHaveAttribute(
      "href",
      "/releases/2",
    );
    expect(
      screen.queryByRole("link", { name: /all releases|latest release/i }),
    ).not.toBeInTheDocument();
  });
  it("keeps dismissed items in history while the bell panel stays clear", async () => {
    const dismissed = {
      ...notice,
      is_read: true,
      is_dismissed: true,
      tags: [{ id: 1, name: "Codebook upgrade" }],
    };
    vi.mocked(api.fetchNotifications).mockResolvedValue([]);
    vi.mocked(api.fetchNotificationHistory).mockResolvedValue({
      count: 1,
      next: null,
      previous: null,
      results: [dismissed],
    });
    setup({ path: "/notifications" });
    expect(
      await screen.findByRole("link", { name: notice.title }),
    ).toBeVisible();
    expect(screen.getByText("Codebook upgrade")).toBeVisible();
    expect(
      screen.queryByRole("button", { name: `Dismiss ${notice.title}` }),
    ).not.toBeInTheDocument();
    fireEvent.click(bell());
    expect(
      await screen.findByText(
        "You're all caught up. No notifications to show.",
      ),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: notice.title })).toBeVisible();
  });

  it("shows multiple release tags beside release content", async () => {
    vi.mocked(api.fetchRelease).mockResolvedValueOnce({
      ...release,
      tags: [
        { id: 1, name: "Product" },
        { id: 2, name: "Codebook upgrade" },
      ],
    });
    setup({ path: "/releases/latest" });
    expect(await screen.findByText("Product")).toBeVisible();
    expect(screen.getByText("Codebook upgrade")).toBeVisible();
  });

  it.each([false, true])(
    "renders Markdown in the %s release detail route",
    async (isRelease) => {
      const body = "## Nouveautés\n\n- **Export** amélioré\n- [Aide](/help)";
      const payload = {
        language: "fr",
        body: "Legacy response",
        body_markdown: body,
      };
      if (isRelease) {
        vi.mocked(api.fetchRelease).mockResolvedValueOnce({
          ...release,
          ...payload,
        });
      } else {
        vi.mocked(api.fetchNotification).mockResolvedValueOnce({
          ...notice,
          ...payload,
        });
      }
      setup({ path: isRelease ? "/releases/latest" : "/notifications/1" });
      const heading = await screen.findByRole("heading", {
        name: "Nouveautés",
      });
      expect(heading.closest("article")).toHaveAttribute("lang", "fr");
      expect(screen.getByRole("link", { name: "Aide" })).toHaveAttribute(
        "href",
        "/help",
      );
      expect(screen.getByText("Export").tagName).toBe("STRONG");
      expect(screen.queryByText("Legacy response")).not.toBeInTheDocument();
      if (isRelease) expect(api.acknowledgeNotification).not.toHaveBeenCalled();
      else
        await waitFor(() =>
          expect(api.acknowledgeNotification).toHaveBeenCalledWith(
            1,
            "read",
            expect.any(AbortSignal),
          ),
        );
    },
  );

  it("hides the bell and makes no requests for signed-out users", async () => {
    setup({ loggedIn: false, nav: true });
    expect(
      screen.queryByRole("button", { name: /Notifications/ }),
    ).not.toBeInTheDocument();
    expect(api.fetchNotifications).not.toHaveBeenCalled();
  });

  it("opens a labelled panel with unread state without marking anything read", async () => {
    setup();
    await screen.findByRole("button", { name: "Notifications: 1 unread" });
    fireEvent.click(bell());
    expect(
      await screen.findByRole("region", { name: "Notifications" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: notice.title }),
    ).toBeInTheDocument();
    expect(screen.getByText("New")).toBeInTheDocument();
    expect(bell()).toHaveAttribute("aria-expanded", "true");
    expect(api.acknowledgeNotification).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(bell()).toHaveFocus();
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
  });

  it("closes on outside click or keyboard focus leaving the panel", async () => {
    setup();
    await screen.findByRole("button", { name: "Notifications: 1 unread" });
    fireEvent.click(bell());
    fireEvent.mouseDown(document.body);
    expect(bell()).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(bell());
    act(() => screen.getByRole("button", { name: "Outside" }).focus());
    expect(bell()).toHaveAttribute("aria-expanded", "false");
  });

  it("opens the exact notification, marks it read, and retains it in the list", async () => {
    vi.mocked(api.acknowledgeNotification).mockImplementationOnce(async () => {
      vi.mocked(api.fetchNotifications).mockResolvedValue([
        { ...notice, is_read: true },
      ]);
      return read;
    });
    setup({ path: "/notifications/1" });
    expect(await screen.findByText("Safer surveys")).toBeInTheDocument();
    await waitFor(() =>
      expect(api.acknowledgeNotification).toHaveBeenCalledWith(
        1,
        "read",
        expect.any(AbortSignal),
      ),
    );
    expect(api.fetchNotification).toHaveBeenCalledWith(
      1,
      "en",
      expect.any(AbortSignal),
    );
    fireEvent.click(bell());
    expect(await screen.findByText("Read")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: notice.title }),
    ).toBeInTheDocument();
  });

  it("shows read failure and allows retry without discarding content", async () => {
    vi.mocked(api.acknowledgeNotification).mockRejectedValueOnce(
      new Error("offline"),
    );
    setup({ path: "/notifications/1" });
    expect(await screen.findByText("Safer surveys")).toBeInTheDocument();
    fireEvent.click(
      await screen.findByRole("button", { name: "Try marking as read again" }),
    );
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Try marking as read again" }),
      ).not.toBeInTheDocument(),
    );
    expect(api.acknowledgeNotification).toHaveBeenCalledTimes(2);
  });

  it("keeps a notification after failed dismiss and removes it after retry", async () => {
    vi.mocked(api.acknowledgeNotification).mockRejectedValueOnce(
      new Error("offline"),
    );
    setup();
    await screen.findByRole("button", { name: "Notifications: 1 unread" });
    fireEvent.click(bell());
    fireEvent.click(
      screen.getByRole("button", { name: `Dismiss ${notice.title}` }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "could not be saved",
    );
    expect(
      screen.getByRole("link", { name: notice.title }),
    ).toBeInTheDocument();
    vi.mocked(api.acknowledgeNotification).mockResolvedValueOnce({
      ...read,
      dismissed: true,
      state: "dismissed",
    });
    fireEvent.click(
      screen.getByRole("button", { name: `Dismiss ${notice.title}` }),
    );
    expect(
      await screen.findByText(
        "You're all caught up. No notifications to show.",
      ),
    ).toBeInTheDocument();
  });

  it("provides a recoverable loading error", async () => {
    vi.mocked(api.fetchNotifications)
      .mockRejectedValueOnce(new Error("offline"))
      .mockRejectedValueOnce(new Error("offline"));
    setup();
    await waitFor(() =>
      expect(api.fetchNotifications).toHaveBeenCalledTimes(1),
    );
    fireEvent.click(bell());
    expect(
      await screen.findByText(
        "Notifications could not be loaded. Please try again.",
      ),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.queryByRole("status")).not.toBeInTheDocument(),
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("link", { name: notice.title }),
    ).toBeInTheDocument();
  });

  it("shows loading while the first request is pending", async () => {
    vi.mocked(api.fetchNotifications).mockReturnValueOnce(
      new Promise(() => {}),
    );
    setup();
    fireEvent.click(bell());
    expect(screen.getByRole("status")).toHaveTextContent(
      "Loading notifications",
    );
    expect(api.fetchNotifications).toHaveBeenCalledTimes(1);
  });

  it("renders localized release content without writing notification state", async () => {
    vi.mocked(api.fetchRelease).mockResolvedValueOnce({
      ...release,
      language: "fr",
      title: "Version française",
    });
    setup({ path: "/releases/latest" });
    expect(
      await screen.findByRole("heading", { name: "Version française" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Release improvements").closest("article"),
    ).toHaveAttribute("lang", "fr");
    expect(api.fetchRelease).toHaveBeenCalledWith(
      "latest",
      "en",
      expect.any(AbortSignal),
    );
    expect(api.acknowledgeNotification).not.toHaveBeenCalled();
  });

  it("handles unavailable details and retries", async () => {
    vi.mocked(api.fetchNotification).mockRejectedValueOnce(
      new Error("not found"),
    );
    setup({ path: "/notifications/1" });
    expect(await screen.findByRole("alert")).toHaveTextContent("unavailable");
    expect(api.acknowledgeNotification).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Safer surveys")).toBeInTheDocument();
  });
});
