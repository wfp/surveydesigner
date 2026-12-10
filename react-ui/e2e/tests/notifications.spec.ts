import { expect, test, Page } from "@playwright/test";

test.use({ timezoneId: "Europe/Berlin" });

const notice = {
  id: 1,
  release_id: 10,
  language: "en",
  title: "Survey validation improved",
  abstract: "More useful validation messages before publication.",
  publish_at: "2026-11-03T12:00:00Z",
  expires_at: null,
  is_read: false,
  is_dismissed: false,
};

// Exercise the real app/router/design-system UI against the consumer API contract.
// Backend authorization, CSRF, lifecycle, and storage are tested in Django.
async function consumerAPI(page: Page, signedIn = true, markdownBody?: string) {
  let items = [{ ...notice }];
  const acknowledgements: {
    id: number;
    action: string;
    csrf: string | undefined;
  }[] = [];
  let listRequests = 0;
  let failLists = false;
  let failWrites = false;
  await page.addInitScript(() => {
    localStorage.setItem("i18nextLng", "en");
    localStorage.setItem(
      "cookie-consent.v1",
      JSON.stringify({ essential: true, analytics: false }),
    );
  });
  await page.context().route("**/api/**", async (route) => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    const headers = {
      "access-control-allow-origin": new URL(page.url()).origin,
      "access-control-allow-credentials": "true",
      "access-control-allow-headers":
        "content-type,x-csrftoken,accept-language",
      "access-control-allow-methods": "GET,POST,OPTIONS",
    };
    const respond = (json: unknown, status = 200) =>
      route.fulfill({ status, json, headers });
    if (request.method() === "OPTIONS")
      return route.fulfill({ status: 204, headers });
    if (pathname === "/api/accounts/user/")
      return respond(
        signedIn
          ? {
              email: "reader@example.org",
              display_name: "Survey Designer",
              sites: [],
              can_access_cms: false,
              read_only_member: false,
            }
          : { detail: "Not authenticated" },
        signedIn ? 200 : 403,
      );
    if (pathname === "/api/notifications/history/") {
      if (failLists) return respond({ detail: "Temporarily unavailable" }, 503);
      const pageNumber = Number(
        new URL(request.url()).searchParams.get("page") || 1,
      );
      return respond({
        count: items.length,
        next:
          pageNumber * 10 < items.length ? "?page=" + (pageNumber + 1) : null,
        previous: pageNumber > 1 ? "?page=" + (pageNumber - 1) : null,
        results: items.slice((pageNumber - 1) * 10, pageNumber * 10),
      });
    }
    if (pathname === "/api/notifications/") {
      listRequests += 1;
      return respond(
        failLists
          ? { detail: "Temporarily unavailable" }
          : new URL(request.url()).searchParams.get("include_dismissed") ===
              "true"
            ? items
            : items.filter((item) => !item.is_dismissed),
        failLists ? 503 : 200,
      );
    }
    const action = pathname.match(
      /^\/api\/notifications\/(\d+)\/acknowledge\/$/,
    );
    if (action) {
      if (failWrites) return respond({ detail: "Try again" }, 503);
      const id = Number(action[1]);
      const { action: operation } = request.postDataJSON();
      acknowledgements.push({
        id,
        action: operation,
        csrf: request.headers()["x-csrftoken"],
      });
      items = items.map((item) =>
        item.id === id
          ? {
              ...item,
              is_read: true,
              is_dismissed: item.is_dismissed || operation === "dismiss",
            }
          : item,
      );
      return respond({
        id,
        state: operation === "dismiss" ? "dismissed" : "read",
        dismissed: operation === "dismiss",
        read_at: "2026-11-03T12:05:00Z",
      });
    }
    const detail = pathname.match(/^\/api\/notifications\/(\d+)\/$/);
    if (detail)
      return respond({
        ...(items.find((item) => item.id === Number(detail[1])) || notice),
        body: "<p>Improved <strong>validation</strong> for your surveys.</p>",
        body_markdown: markdownBody,
      });
    if (pathname === "/api/releases/")
      return respond([
        {
          id: 10,
          business_version: "2.1.0",
          title: "Survey Designer 2.1.0",
          language: "en",
          tags: [],
          released_at: notice.publish_at,
          published_at: notice.publish_at,
        },
      ]);
    if (pathname.startsWith("/api/releases/"))
      return respond({
        id: 10,
        business_version: "2.1.0",
        title: "Survey Designer 2.1.0",
        body: "<p>Release notes remain available after dismissal.</p>",
        body_markdown: markdownBody,
        language: "en",
        released_at: notice.publish_at,
        published_at: notice.publish_at,
      });
    return respond([]);
  });
  return {
    acknowledgements,
    get listRequests() {
      return listRequests;
    },
    addNotification() {
      items = [{ ...notice, id: 2, title: "Another update" }, ...items];
    },
    failLists(value: boolean) {
      failLists = value;
    },
    failWrites(value: boolean) {
      failWrites = value;
    },
  };
}

for (const path of ["/notifications/1", "/releases/latest"]) {
  test(`renders Markdown safely in ${path}`, async ({ page }) => {
    await consumerAPI(
      page,
      true,
      [
        "## What's new",
        "",
        "- **Faster exports**",
        "- [Help](/help)",
        "",
        "| Feature | Status |",
        "| --- | --- |",
        "| Preview | Ready |",
        "",
        "```html",
        '<input name="market">',
        "```",
        "",
        '<p onclick="alert(1)">Existing HTML</p>',
        "<script>window.markdownScriptExecuted = true</script>",
      ].join("\n"),
    );
    await page.goto(path, { waitUntil: "domcontentloaded" });
    const body = page.locator(".notification-content__body");
    await expect(
      body.getByRole("heading", { name: "What's new" }),
    ).toBeVisible();
    await expect(body.locator("strong")).toHaveText("Faster exports");
    await expect(body.getByRole("link", { name: "Help" })).toHaveAttribute(
      "href",
      "/help",
    );
    await expect(body.getByRole("cell", { name: "Ready" })).toBeVisible();
    await expect(body.locator("pre code")).toHaveText(
      '<input name="market">\n',
    );
    await expect(body.getByText("Existing HTML")).toBeVisible();
    await expect(body.locator("script, [onclick], input")).toHaveCount(0);
    expect(
      await page.evaluate(
        () =>
          (window as Window & { markdownScriptExecuted?: boolean })
            .markdownScriptExecuted,
      ),
    ).toBeUndefined();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(
      body.getByRole("heading", { name: "What's new" }),
    ).toBeVisible();
    expect(
      await body.evaluate(
        (element) => element.scrollWidth <= element.clientWidth,
      ),
    ).toBe(true);
  });
}

test("notifications retain read items, dismiss only the selected item, and keep release notes", async ({
  page,
  context,
  baseURL,
}, testInfo) => {
  const api = await consumerAPI(page);
  await context.addCookies([
    { name: "csrftoken", value: "browser-test-token", url: baseURL! },
  ]);
  await page.clock.install();
  await page.goto("/notifications");
  const bell = page.getByRole("button", { name: "Notifications: 1 unread" });
  await expect(bell).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("notification-list-desktop.png"),
  });
  await bell.click();
  const panel = page.getByRole("region", { name: "Notifications" });
  await expect(panel).toBeVisible();
  await expect(panel.locator("time").first()).toContainText("1:00 PM");
  expect(api.acknowledgements).toHaveLength(0);
  api.addNotification();
  await page.clock.fastForward(300_001);
  await expect(
    panel.getByRole("link", { name: "Another update" }),
  ).toBeVisible();
  expect(api.acknowledgements).toHaveLength(0);
  await page.screenshot({
    path: testInfo.outputPath("notification-panel-desktop.png"),
  });
  const detailOpened = context.waitForEvent("page");
  await panel.getByRole("link", { name: notice.title }).click();
  const detail = await detailOpened;
  await expect(page).toHaveURL(/\/notifications$/);
  await expect(detail.getByRole("article")).toContainText(
    "Improved validation",
  );
  await expect
    .poll(() => api.acknowledgements)
    .toEqual([{ id: 1, action: "read", csrf: "browser-test-token" }]);
  await expect(
    detail.getByRole("button", { name: "Dismiss", exact: true }),
  ).toBeEnabled();
  await detail.screenshot({
    path: testInfo.outputPath("notification-detail-desktop.png"),
  });
  await page.bringToFront();
  // Opening the original panel reconciles read state from the other tab.
  await page.getByRole("button", { name: /^Notifications/ }).click();
  await expect(panel.getByText("Read", { exact: true })).toBeVisible();
  await expect(panel.getByRole("link", { name: notice.title })).toBeVisible();
  await panel.getByRole("button", { name: `Dismiss ${notice.title}` }).click();
  await expect(panel.getByRole("link", { name: notice.title })).toHaveCount(0);
  await expect(
    panel.getByRole("link", { name: "Another update" }),
  ).toBeVisible();
  const historyOpened = context.waitForEvent("page");
  await panel.getByRole("link", { name: "View all notifications" }).click();
  const history = await historyOpened;
  await expect(page).toHaveURL(/\/notifications$/);
  await expect(history.getByRole("link", { name: notice.title })).toBeVisible();
  await detail.getByRole("link", { name: "Release notes" }).click();
  await expect(detail.getByRole("article")).toContainText(
    "remain available after dismissal",
  );
});

test("notification failures remain recoverable", async ({ page }) => {
  const api = await consumerAPI(page);
  api.failLists(true);
  await page.goto("/notifications");
  await expect(page.getByRole("alert")).toContainText("could not be loaded");
  api.failLists(false);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("link", { name: notice.title })).toBeVisible();
  api.failWrites(true);
  await page.getByRole("button", { name: /^Notifications/ }).click();
  const panel = page.getByRole("region", { name: "Notifications" });
  await panel.getByRole("button", { name: `Dismiss ${notice.title}` }).click();
  await expect(panel.getByRole("alert")).toContainText("could not be saved");
  await expect(panel.getByRole("link", { name: notice.title })).toBeVisible();
  api.failWrites(false);
  await panel.getByRole("button", { name: `Dismiss ${notice.title}` }).click();
  await expect(
    panel.getByText("You're all caught up. No notifications to show."),
  ).toBeVisible();
});

test("mobile panel supports keyboard opening and Escape", async ({
  page,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await consumerAPI(page);
  await page.goto("/notifications");
  await expect(page.getByRole("link", { name: notice.title })).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("notification-list-mobile.png"),
  });
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  const bell = page.getByRole("button", { name: "Notifications: 1 unread" });
  await bell.focus();
  await bell.press("Enter");
  const panel = page.getByRole("region", { name: "Notifications" });
  await expect(panel).toBeVisible();
  const box = await panel.boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  await page.screenshot({
    path: testInfo.outputPath("notification-panel-mobile.png"),
  });
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(bell).toBeFocused();
});

test("signed-out users never request notifications", async ({ page }) => {
  const api = await consumerAPI(page, false);
  await page.goto("/");
  await expect(page.getByRole("button", { name: /Notifications/ })).toHaveCount(
    0,
  );
  expect(api.listRequests).toBe(0);
});
