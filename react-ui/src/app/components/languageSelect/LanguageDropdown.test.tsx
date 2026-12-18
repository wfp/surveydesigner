import React from "react";
import { beforeEach, describe, expect, it } from "vitest";
import { render, screen, userEvent, waitFor, within } from "../../utils/tests";
import i18n from "../../../locales/i18n";
import { LanguageDropdown } from "./LanguageDropdown";

beforeEach(async () => {
  localStorage.clear();
  await i18n.changeLanguage("en");
});

describe("language selection", () => {
  it("supports arrow navigation, selection, persistence, and focus restoration", async () => {
    const user = userEvent.setup();
    render(<LanguageDropdown />);
    const trigger = screen.getByRole("button", {
      name: "Select language",
      hidden: true,
    });
    expect(trigger.querySelector('[data-icon="chevron-down"]')).not.toBeNull();
    trigger.focus();
    await user.keyboard("{ArrowDown}");
    expect(
      within(screen.getByRole("listbox", { hidden: true }))
        .getByText("English")
        .closest("button"),
    ).toHaveFocus();
    expect(
      within(screen.getByRole("listbox", { hidden: true }))
        .getByText("English")
        .closest("button"),
    ).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowDown}{Enter}");
    await waitFor(() => expect(i18n.language).toBe("fr"));
    expect(localStorage.getItem("langCode")).toBe("fr");
    expect(
      screen.queryByRole("listbox", { hidden: true }),
    ).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveTextContent("French");
  });

  it("supports Home, End and Escape without changing the language", async () => {
    const user = userEvent.setup();
    render(<LanguageDropdown />);
    const trigger = screen.getByRole("button", {
      name: "Select language",
      hidden: true,
    });
    await user.click(trigger);
    await user.keyboard("{End}");
    expect(
      within(screen.getByRole("listbox", { hidden: true }))
        .getByText("Russian")
        .closest("button"),
    ).toHaveFocus();
    await user.keyboard("{Home}");
    expect(
      within(screen.getByRole("listbox", { hidden: true }))
        .getByText("English")
        .closest("button"),
    ).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(i18n.language).toBe("en");
  });

  it("closes on outside click and lets Tab leave the selector", async () => {
    const user = userEvent.setup();
    render(
      <>
        <LanguageDropdown />
        <button type="button">Outside</button>
      </>,
    );
    const trigger = screen.getByRole("button", {
      name: "Select language",
      hidden: true,
    });
    await user.click(trigger);
    await user.click(
      screen.getByRole("button", { name: "Outside", hidden: true }),
    );
    expect(
      screen.queryByRole("listbox", { hidden: true }),
    ).not.toBeInTheDocument();
    await user.click(trigger);
    await user.tab();
    expect(
      screen.getByRole("button", { name: "Outside", hidden: true }),
    ).toHaveFocus();
    expect(
      screen.queryByRole("listbox", { hidden: true }),
    ).not.toBeInTheDocument();
  });
});
