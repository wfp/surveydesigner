import React from "react";
import "@testing-library/jest-dom";
import { MemoryRouter } from "react-router-dom";
import { render, screen } from "../../utils/tests";
import LandingPage from "./index";

const originalEnv = import.meta.env.VITE_APP_API_ENDPOINT;

describe("LandingPage", async () => {
  beforeEach(() => {
    import.meta.env.VITE_APP_API_ENDPOINT = "";
  });

  afterEach(() => {
    import.meta.env.VITE_APP_API_ENDPOINT = originalEnv;
  });

  it("should match snapshot", () => {
    const { container } = render(<LandingPage />, { wrapper: MemoryRouter });

    expect(container).toMatchSnapshot();
  });

  it("links the header to distinct sections and both calls to action to login", () => {
    render(<LandingPage />, { wrapper: MemoryRouter });

    expect(
      screen.getByRole("link", { name: "landingPage.navOverview" }),
    ).toHaveAttribute("href", "#overview");
    expect(
      screen.getByRole("link", { name: "landingPage.navHowItWorks" }),
    ).toHaveAttribute("href", "#about");
    expect(document.getElementById("overview")).toBeInTheDocument();
    expect(document.getElementById("about")).toBeInTheDocument();
    for (const name of ["actions.login", "landingPage.heroPrimaryCta"]) {
      expect(screen.getByRole("button", { name })).toHaveAttribute(
        "href",
        "/auth/login/",
      );
    }
  });
});
