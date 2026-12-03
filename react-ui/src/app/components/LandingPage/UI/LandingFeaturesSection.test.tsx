import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "../../../utils/tests";
import { LandingFeaturesSection } from "./LandingFeaturesSection";
import { LANDING_FEATURES } from "./featuresData";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: { feature: string }) =>
      options?.feature ? `${options.feature} screenshot` : key,
  }),
}));

describe("landing feature rotation", () => {
  let hidden = false;
  let motion: {
    matches: boolean;
    addEventListener: ReturnType<typeof vi.fn>;
    removeEventListener: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    vi.useFakeTimers();
    hidden = false;
    vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
    motion = {
      matches: false,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    };
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => motion),
    );
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms));
  const selected = (index: number) =>
    document.getElementById(`landing-feature-${index}`);

  it("rotates every second, matches its image, and wraps around", () => {
    render(<LandingFeaturesSection />);
    advance(999);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    advance(1);
    for (let index = 1; index <= LANDING_FEATURES.length; index += 1) {
      const current = index % LANDING_FEATURES.length;
      expect(selected(current)).toHaveAttribute("aria-pressed", "true");
      expect(screen.getByRole("img")).toHaveAttribute(
        "src",
        `img/${LANDING_FEATURES[current].image}`,
      );
      expect(screen.getByRole("img")).toHaveAttribute(
        "alt",
        `${LANDING_FEATURES[current].titleKey} screenshot`,
      );
      if (index < LANDING_FEATURES.length) advance(1000);
    }
  });

  it("continues rotating while hovered or focused and has no pause control", () => {
    render(<LandingFeaturesSection />);
    const carousel = screen.getByRole("region");
    fireEvent.mouseEnter(carousel);
    fireEvent.focus(selected(0)!);
    advance(1000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.queryByText("landingPage.pauseFeatures"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("landingPage.resumeFeatures"),
    ).not.toBeInTheDocument();
  });

  it("pauses for two seconds after an arrow click then resumes every second", () => {
    render(<LandingFeaturesSection />);
    advance(750);
    const next = screen.getByRole("button", { name: "actions.next" });
    fireEvent.focus(next);
    fireEvent.click(next);
    advance(1999);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
    advance(1);
    expect(selected(2)).toHaveAttribute("aria-pressed", "true");
    advance(999);
    expect(selected(2)).toHaveAttribute("aria-pressed", "true");
    advance(1);
    expect(selected(3)).toHaveAttribute("aria-pressed", "true");
  });

  it("restarts the two-second pause after each arrow click, including wrapping", () => {
    render(<LandingFeaturesSection />);
    const previous = screen.getByRole("button", { name: "actions.previous" });
    fireEvent.click(previous);
    expect(selected(5)).toHaveAttribute("aria-pressed", "true");
    advance(1500);
    fireEvent.click(previous);
    advance(1999);
    expect(selected(4)).toHaveAttribute("aria-pressed", "true");
    advance(1);
    expect(selected(5)).toHaveAttribute("aria-pressed", "true");
    advance(1000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
  });

  it("also resumes after selecting a feature or clicking the screenshot", () => {
    render(<LandingFeaturesSection />);
    fireEvent.click(selected(3)!);
    advance(1999);
    expect(selected(3)).toHaveAttribute("aria-pressed", "true");
    advance(1);
    expect(selected(4)).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("img").closest("button")!);
    expect(selected(5)).toHaveAttribute("aria-pressed", "true");
    advance(2000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
  });

  it("pauses in a hidden tab without catching up on return", () => {
    render(<LandingFeaturesSection />);
    hidden = true;
    fireEvent(document, new Event("visibilitychange"));
    advance(12000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    hidden = false;
    fireEvent(document, new Event("visibilitychange"));
    advance(1000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
  });

  it("respects reduced motion while keeping manual controls available", () => {
    motion.matches = true;
    render(<LandingFeaturesSection />);
    advance(6000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "actions.next" }));
    advance(3000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
  });

  it("reacts to reduced-motion changes and cleans up its timer and listener", () => {
    const view = render(<LandingFeaturesSection />);
    motion.matches = true;
    act(() => motion.addEventListener.mock.calls[0][1]());
    advance(6000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    motion.matches = false;
    act(() => motion.addEventListener.mock.calls[0][1]());
    advance(1000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
    expect(motion.removeEventListener).toHaveBeenCalledWith(
      "change",
      motion.addEventListener.mock.calls[0][1],
    );
  });
});
