import React from "react";
import "@testing-library/jest-dom";
import { vi } from "vitest";
import { API } from "../../utils";
import { fireEvent, render, screen, waitFor } from "../../utils/tests";
import ExternalFilesPanel, { missingCountryFiles } from "./ExternalFilesPanel";
import { ExternalFilesReport } from "../../types/api";
import { SurveyFormState } from "../../redux/reducers/surveyFormReducer";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
  }),
}));

const modulesData = {
  current: { modules_order: [1], submodules_order: { 1: [10] } },
} as never;

const surveyForm = {
  name: "Mali survey",
  submodules: [10],
  sub_questions: [],
  languages: [],
  type: null,
  organizations: [{ id: 2 }],
  country: { id: 4, name: "Mali", iso3: "MLI" },
} as unknown as SurveyFormState;

const report: ExternalFilesReport = {
  country: { id: 4, name: "Mali", iso3: "MLI" },
  files: [
    {
      filename: "admin1.csv",
      kind: "choices",
      kinds: ["choices"],
      source: "Admin 1",
      status: "missing",
      rows: 0,
      country: "MLI",
    },
    {
      filename: "crops.csv",
      kind: "pulldata",
      kinds: ["pulldata"],
      source: "crops.csv",
      status: "not_country_specific",
      rows: 12,
      country: "MLI",
    },
  ],
  warnings: [],
};

describe("ExternalFilesPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("lists each file and warns about files without rows for the country", async () => {
    document.cookie = "csrftoken=test-token";
    const post = vi
      .spyOn(API, "post")
      .mockResolvedValue({ data: report } as never);
    const onChange = vi.fn();

    render(
      <ExternalFilesPanel
        surveyForm={surveyForm}
        modulesData={modulesData}
        onChange={onChange}
      />,
    );

    await waitFor(() =>
      expect(screen.getByTestId("external-files-panel")).toBeInTheDocument(),
    );
    // Without these the API answers 403 (CSRF) or checks the wrong organizations.
    expect(post).toHaveBeenCalledWith(
      "/external-files/",
      expect.objectContaining({ country: 4 }),
      {
        headers: {
          "X-CSRFToken": "test-token",
          "Survey-Designer-Organizations": "2",
        },
      },
    );
    const key = onChange.mock.calls[0][0].key;
    expect(onChange.mock.calls.map(([state]) => state)).toEqual([
      { status: "loading", key },
      { status: "ready", key, report },
    ]);
    expect(JSON.parse(key).country).toBe(4);
    expect(screen.getByText("admin1.csv")).toBeInTheDocument();
    expect(screen.getByText("crops.csv")).toBeInTheDocument();
    expect(
      screen.getByText(/generate.externalFiles.missingTitle/),
    ).toBeInTheDocument();
  });

  it("renders nothing when the survey has no external files", async () => {
    vi.spyOn(API, "post").mockResolvedValue({
      data: { country: null, files: [], warnings: [] },
    } as never);

    const { container } = render(
      <ExternalFilesPanel
        surveyForm={surveyForm}
        modulesData={modulesData}
        onChange={vi.fn()}
      />,
    );

    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("ignores the result for an earlier version of the survey", async () => {
    let resolveFirst: (value: unknown) => void = () => {};
    vi.spyOn(API, "post")
      .mockReturnValueOnce(
        new Promise((resolve) => {
          resolveFirst = resolve;
        }) as never,
      )
      .mockResolvedValueOnce({ data: report } as never);
    const onChange = vi.fn();
    const chadSurvey = {
      ...surveyForm,
      country: { id: 5, name: "Chad", iso3: "TCD" },
    } as unknown as SurveyFormState;

    const { rerender } = render(
      <ExternalFilesPanel
        surveyForm={surveyForm}
        modulesData={modulesData}
        onChange={onChange}
      />,
    );
    rerender(
      <ExternalFilesPanel
        surveyForm={chadSurvey}
        modulesData={modulesData}
        onChange={onChange}
      />,
    );
    await waitFor(() =>
      expect(onChange).toHaveBeenLastCalledWith(
        expect.objectContaining({ status: "ready" }),
      ),
    );
    const ready = onChange.mock.lastCall?.[0];
    resolveFirst({ data: { ...report, files: [] } });
    await new Promise((resolve) => {
      setTimeout(resolve, 0);
    });

    expect(onChange.mock.lastCall?.[0]).toBe(ready);
    expect(JSON.parse(ready.key).country).toBe(5);
  });

  it("reports a failed check and checks again on request", async () => {
    const post = vi
      .spyOn(API, "post")
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ data: report } as never);
    const onChange = vi.fn();

    render(
      <ExternalFilesPanel
        surveyForm={surveyForm}
        modulesData={modulesData}
        onChange={onChange}
      />,
    );

    await waitFor(() =>
      expect(onChange).toHaveBeenLastCalledWith(
        expect.objectContaining({ status: "error" }),
      ),
    );
    fireEvent.click(screen.getByText("generate.externalFiles.retry"));
    await waitFor(() =>
      expect(onChange).toHaveBeenLastCalledWith(
        expect.objectContaining({ status: "ready", report }),
      ),
    );
    expect(post).toHaveBeenCalledTimes(2);
  });

  it("finds the files without country rows", () => {
    expect(missingCountryFiles(report).map((file) => file.filename)).toEqual([
      "admin1.csv",
    ]);
    expect(missingCountryFiles(null)).toEqual([]);
  });
});
