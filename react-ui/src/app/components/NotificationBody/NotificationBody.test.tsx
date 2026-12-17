import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen, within } from "../../utils/tests";
import NotificationBody from ".";

describe("notification and release Markdown body", () => {
  it("renders headings, emphasis, links, lists, and paragraphs", () => {
    const { container } = render(
      <NotificationBody
        body={`## What's new

**Faster** exports and *clearer* errors.

- Surveys
  - Validation
- Notifications

1. Preview
2. Publish

[Documentation](https://example.org/docs)`}
      />,
    );
    expect(
      screen.getByRole("heading", { level: 2, name: "What's new" }),
    ).toBeVisible();
    expect(container.querySelector("strong")).toHaveTextContent("Faster");
    expect(container.querySelector("em")).toHaveTextContent("clearer");
    expect(container.querySelector("ul ul")).toHaveTextContent("Validation");
    expect(container.querySelector("ol")).toHaveTextContent("Preview");
    expect(screen.getByRole("link", { name: "Documentation" })).toHaveAttribute(
      "href",
      "https://example.org/docs",
    );
  });

  it("renders GitHub tables, task lists, and strikethrough", () => {
    render(
      <NotificationBody
        body={`| Feature | Status |
| --- | --- |
| Preview | Ready |

- [x] Tested
- [ ] Pending

~~Old limitation~~`}
      />,
    );
    expect(
      within(screen.getByRole("table")).getByRole("cell", { name: "Ready" }),
    ).toBeInTheDocument();
    const tasks = screen.getAllByRole("checkbox");
    expect(tasks[0]).toBeChecked();
    expect(tasks[0]).toBeDisabled();
    expect(tasks[1]).not.toBeChecked();
    expect(screen.getByText("Old limitation").tagName).toBe("DEL");
  });

  it("preserves code and autolinks containing angle brackets", () => {
    const { container } = render(
      <NotificationBody
        body={
          'Use `<field>` and `a < b`.\n\n```html\n<input name="market">\n```\n\n<https://example.org/releases>'
        }
      />,
    );
    expect(screen.getByText("<field>").tagName).toBe("CODE");
    expect(screen.getByText("a < b").tagName).toBe("CODE");
    expect(container.querySelector("pre code")).toHaveTextContent(
      '<input name="market">',
    );
    expect(container.querySelector("input")).toBeNull();
    expect(screen.getByRole("link")).toHaveAttribute(
      "href",
      "https://example.org/releases",
    );
  });

  it("retains existing HTML formatting and mixed Markdown", () => {
    const { container } = render(
      <NotificationBody
        body={
          "<p>Existing <strong>release notes</strong><br>Second line</p>\n\n## New section\n\nText with <em>inline HTML</em> and **Markdown**."
        }
      />,
    );
    expect(container.querySelector("p strong")).toHaveTextContent(
      "release notes",
    );
    expect(container.querySelector("br")).not.toBeNull();
    expect(screen.getByRole("heading", { name: "New section" })).toBeVisible();
    expect(container.querySelector("em")).toHaveTextContent("inline HTML");
    expect(screen.getByText("Markdown").tagName).toBe("STRONG");
  });

  it.each([
    "",
    "Plain release notes",
    "تحديث جديد",
    "Nouvelles fonctionnalités",
  ])("accepts plain or empty localized content: %s", (body) => {
    const { container } = render(<NotificationBody body={body} />);
    expect(container.textContent).toBe(body);
  });

  it("removes active HTML and attributes even from an unsanitized API payload", () => {
    const { container } = render(
      <NotificationBody
        body={
          '<p onclick="alert(1)" style="color:red">Safe <strong>formatting</strong></p><script>alert(1)</script><iframe src="https://example.org"></iframe><img src="https://example.org/image.png" onerror="alert(1)"><svg onload="alert(1)"><foreignObject>bad</foreignObject></svg><a href="javascript:alert(1)">Unsafe HTML link</a>'
        }
      />,
    );
    expect(
      container.querySelector(
        "script, iframe, svg, foreignObject, [onclick], [onerror], [onload], [style]",
      ),
    ).toBeNull();
    expect(screen.getByText("formatting").tagName).toBe("STRONG");
    expect(screen.getByText("Unsafe HTML link")).not.toHaveAttribute(
      "href",
      expect.stringMatching(/^javascript:/),
    );
  });

  it("removes dangerous Markdown URLs while retaining safe links", () => {
    const { container } = render(
      <NotificationBody
        body={
          "[Unsafe](javascript:alert%281%29)\n\n![Image](data:text/html;base64,PHNjcmlwdD4=)\n\n[Safe](/help)"
        }
      />,
    );
    expect(
      container.querySelector('[href^="javascript:"], [src^="data:"]'),
    ).toBeNull();
    expect(screen.getByRole("link", { name: "Safe" })).toHaveAttribute(
      "href",
      "/help",
    );
  });
});
