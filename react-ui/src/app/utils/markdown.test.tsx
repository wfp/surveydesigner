import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "./tests";
import { renderTextWithImageMarkdown, renderTooltipMarkdown } from "./index";

describe("survey help Markdown", () => {
  it("keeps GFM tables and the WFP link renderer", () => {
    render(
      renderTooltipMarkdown(
        [
          {
            id: 1,
            key: "help",
            message:
              "[Documentation](https://example.com/help)\n\n| Field | Value |\n| --- | --- |\n| Organization | WFP |",
          },
        ],
        "help",
      ),
    );
    expect(screen.getByRole("table")).toHaveTextContent("OrganizationWFP");
    expect(screen.getByRole("link", { name: "Documentation" })).toHaveAttribute(
      "target",
      "_blank",
    );
    expect(screen.getByRole("link", { name: "Documentation" })).toHaveAttribute(
      "href",
      "https://example.com/help",
    );
  });

  it("keeps image URLs, accessible labels, and the application image wrapper", () => {
    render(
      renderTextWithImageMarkdown(
        [
          {
            id: 2,
            key: "guide",
            message: "![Survey steps](/survey-steps.png)",
          },
        ],
        "guide",
      ),
    );
    const image = screen.getByRole("img", { name: "Survey steps" });
    expect(image).toHaveAttribute("src", "/survey-steps.png");
    expect(image.parentElement).toHaveClass("img-wrapper");
  });
});
