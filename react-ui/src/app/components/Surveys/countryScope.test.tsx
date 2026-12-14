import React from "react";
import "@testing-library/jest-dom";
import { Provider } from "react-redux";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { act, render, screen, waitFor } from "../../utils/tests";
import { API } from "../../utils";
import Survey from "./index";
import { createTestStore } from "../../redux/store";
import { organizationScopeKey } from "../../redux/actions/surveysActions";
import { SavedSurvey } from "../../types/api";

const kenya = { id: 7, name: "Kenya", iso3: "KEN", regional_bureau: "RBN" };
const chad = { id: 8, name: "Chad", iso3: "TCD", regional_bureau: "RBD" };

const savedSurvey = {
  name: "Kenya survey",
  survey_category: null,
  survey_type: null,
  survey_mode: null,
  country: kenya,
  attributes: [],
  organizations: [{ id: 1, name: "Kenya office" }],
  indicators: [],
  modules_order: [],
  submodules: [],
  submodules_order: [],
  indicator_areas_order: [],
  indicators_order: {},
  languages: [],
} as unknown as SavedSurvey;

describe("Survey country", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("keeps a saved survey's country while its organizations' options load", async () => {
    let resolveSurveys: (value: unknown) => void = () => {};
    vi.spyOn(API, "get").mockImplementation(((url: string) =>
      url === "/surveys/"
        ? new Promise((resolve) => {
            resolveSurveys = resolve;
          })
        : Promise.resolve({ data: [] })) as never);
    // Options left over from another organization, which has no Kenya.
    const store = createTestStore({
      surveys: {
        isLoading: false,
        error: null,
        data: { categories: [], modes: [], countries: [chad] },
        scope: organizationScopeKey([{ id: 2 }]),
      },
      organizations: {
        isLoading: false,
        error: null,
        data: [
          { id: 1, name: "Kenya office" },
          { id: 2, name: "Chad office" },
        ],
      },
    });

    render(
      <Survey
        next={vi.fn()}
        selectedSurveyToEdit={savedSurvey}
        onModuleCriteriaChange={vi.fn()}
      />,
      {
        wrapper: ({ children }) => (
          <MemoryRouter>
            <Provider store={store}>{children}</Provider>
          </MemoryRouter>
        ),
      },
    );
    await act(async () => {
      resolveSurveys({
        data: { categories: [], modes: [], countries: [kenya] },
      });
    });

    await waitFor(() => expect(screen.getByText("Kenya")).toBeInTheDocument());
    expect(store.getState().surveys.scope).toBe("1");
  });
});
