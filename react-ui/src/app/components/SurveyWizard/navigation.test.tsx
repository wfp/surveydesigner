import React from "react";
import { describe, expect, it, vi } from "vitest";
import { Provider } from "react-redux";
import { MemoryRouter } from "react-router-dom";
import { createTestStore } from "../../redux/store";
import { render, screen, userEvent } from "../../utils/tests";
import SurveyWizard from "./index";

vi.mock("../Layout", () => ({ default: ({ children }) => <div>{children}</div> }));

vi.mock("../Surveys", () => ({
  default: function Definition({ next }) {
    const [valid, setValid] = React.useState(false);
    React.useEffect(() => {
      next((proceed) => {
        if (valid) proceed?.();
      });
    }, [next, valid]);
    return (
      <button type="button" onClick={() => setValid(true)}>
        Complete definition
      </button>
    );
  },
}));

vi.mock("../Modules", () => ({
  default: () => <div>Selected submodules</div>,
}));

describe("wizard navigation after failed validation", () => {
  it("requires a fresh Next click after the form is corrected", async () => {
    const user = userEvent.setup();
    const store = createTestStore({
      savedSurveys: {
        data: [],
        isLoading: false,
        error: null,
        detail: null,
        initialRequest: false,
      },
      frontendContent: { data: [], isLoading: false, error: null },
    });
    const { container } = render(<SurveyWizard />, {
      wrapper: ({ children }) => (
        <MemoryRouter>
          <Provider store={store}>{children}</Provider>
        </MemoryRouter>
      ),
    });
    const next = () =>
      container.querySelector<HTMLButtonElement>(".wfp--form-controls__next")!;

    await user.click(next());
    await user.click(
      screen.getByRole("button", { name: "Complete definition" }),
    );
    expect(
      screen.getByRole("button", { name: "Complete definition" }),
    ).toBeVisible();
    expect(screen.queryByText("Selected submodules")).not.toBeInTheDocument();

    await user.click(next());
    expect(await screen.findByText("Selected submodules")).toBeVisible();
  }, 15000);
});
