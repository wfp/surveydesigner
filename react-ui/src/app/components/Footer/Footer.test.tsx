import React from "react";
import "@testing-library/jest-dom";
import { render, screen } from "../../utils/tests";
import Footer from "./index";

describe("Footer", async () => {
  it("should render footer", () => {
    render(<Footer />, {});
    const year = new Date().getFullYear();
    expect(
      screen.getByText(
        (content) =>
          content.includes(String(year)) &&
          content.includes("footer.wfp") &&
          content.includes("footer.version"),
      ),
    ).toBeInTheDocument();
  });

  it("should match snapshot", () => {
    const { container } = render(<Footer />, {});
    expect(container).toMatchSnapshot();
  });

  it("keeps support content without placeholder links", () => {
    const { container } = render(<Footer />, {});
    expect(container.querySelector('a[href="#"]')).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "footer.overview" }),
    ).toHaveAttribute("href", "/#overview");
    expect(screen.getByRole("link", { name: "footer.faq" })).toHaveAttribute(
      "href",
      "/help",
    );
    for (const key of [
      "documentation",
      "releaseNotes",
      "contactTeam",
      "serviceStatus",
    ]) {
      expect(screen.getByText(`footer.${key}`)).toBeInTheDocument();
      expect(
        screen.queryByRole("link", { name: `footer.${key}` }),
      ).not.toBeInTheDocument();
    }
  });
});
