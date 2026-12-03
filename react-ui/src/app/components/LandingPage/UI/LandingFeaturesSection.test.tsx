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

  it("keeps each feature for three seconds, matches its image, and wraps around", () => {
    render(<LandingFeaturesSection />);
    advance(2999);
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
      if (index < LANDING_FEATURES.length) advance(3000);
    }
  });

  it("pauses while hovered and restarts with a full interval after leaving", () => {
    render(<LandingFeaturesSection />);
    const carousel = screen.getByRole("region");
    advance(2500);
    fireEvent.mouseEnter(carousel);
    advance(9000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    fireEvent.mouseLeave(carousel);
    advance(2999);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    advance(1);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
  });

  it("stops on focus and resumes only when requested", () => {
    render(<LandingFeaturesSection />);
    fireEvent.focus(selected(0)!);
    fireEvent.blur(selected(0)!);
    advance(9000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(
      screen.getByRole("button", { name: "landingPage.resumeFeatures" }),
    );
    advance(3000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
  });

  it("honors a pointer pause even though focusing the control also pauses", () => {
    render(<LandingFeaturesSection />);
    const pause = screen.getByRole("button", {
      name: "landingPage.pauseFeatures",
    });
    fireEvent.pointerDown(pause);
    fireEvent.focus(pause);
    fireEvent.click(pause);
    advance(6000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByRole("button", { name: "landingPage.resumeFeatures" }),
    ).toBeVisible();
  });

  it("preserves manual selection and previous/next controls", () => {
    render(<LandingFeaturesSection />);
    fireEvent.click(selected(3)!);
    advance(6000);
    expect(selected(3)).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "actions.previous" }));
    expect(selected(2)).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "actions.next" }));
    expect(selected(3)).toHaveAttribute("aria-pressed", "true");
  });

  it("pauses in a hidden tab without catching up on return", () => {
    render(<LandingFeaturesSection />);
    hidden = true;
    fireEvent(document, new Event("visibilitychange"));
    advance(12000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    hidden = false;
    fireEvent(document, new Event("visibilitychange"));
    advance(3000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
  });

  it("starts paused for reduced motion and permits explicit playback", () => {
    motion.matches = true;
    render(<LandingFeaturesSection />);
    advance(6000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(
      screen.getByRole("button", { name: "landingPage.resumeFeatures" }),
    );
    advance(3000);
    expect(selected(1)).toHaveAttribute("aria-pressed", "true");
  });

  it("reacts to reduced-motion changes and cleans up its timer and listener", () => {
    const view = render(<LandingFeaturesSection />);
    motion.matches = true;
    act(() => motion.addEventListener.mock.calls[0][1]());
    advance(6000);
    expect(selected(0)).toHaveAttribute("aria-pressed", "true");
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
    expect(motion.removeEventListener).toHaveBeenCalledWith(
      "change",
      motion.addEventListener.mock.calls[0][1],
    );
  });
});
