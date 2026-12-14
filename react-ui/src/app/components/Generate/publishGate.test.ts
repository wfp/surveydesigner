import { ExternalFilesReport } from "../../types/api";
import { ExternalFilesState } from "./ExternalFilesPanel";
import { publishGate, PublishGateInput } from "./publishGate";

const missingReport: ExternalFilesReport = {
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
  ],
  warnings: [],
};
const coveredReport: ExternalFilesReport = {
  ...missingReport,
  files: [{ ...missingReport.files[0], status: "country_rows", rows: 3 }],
};

const ona = { skip_projects: false };
const kobo = { skip_projects: true };
const project = { id: 1 };

function gate(overrides: Partial<PublishGateInput>) {
  return publishGate({
    site: ona,
    project,
    countrySelected: true,
    files: { status: "ready", key: "v1", report: coveredReport },
    acknowledgedKey: null,
    ...overrides,
  });
}

describe("publishGate", () => {
  it("allows publishing a country survey whose files have rows", () => {
    expect(gate({}).allowSending).toBe(true);
  });

  it("needs a project except on Kobo", () => {
    expect(gate({ project: null }).allowSending).toBe(false);
    expect(gate({ site: kobo, project: null }).allowSending).toBe(true);
    expect(gate({ site: null }).allowSending).toBe(false);
  });

  it.each<ExternalFilesState>([
    { status: "loading", key: "v1" },
    { status: "error", key: "v1" },
  ])("waits for the files check of a country survey ($status)", (files) => {
    const result = gate({ files });
    expect(result.allowSending).toBe(false);
    expect(result.waitingForFilesCheck).toBe(true);
    // A Global survey has no country files to wait for.
    expect(gate({ files, countrySelected: false }).allowSending).toBe(true);
  });

  it("needs missing files accepted for the current version of the survey", () => {
    const files: ExternalFilesState = {
      status: "ready",
      key: "v2",
      report: missingReport,
    };

    expect(gate({ files }).allowSending).toBe(false);
    // Accepted for an earlier version of the survey: ask again.
    expect(gate({ files, acknowledgedKey: "v1" }).allowSending).toBe(false);
    expect(gate({ files, acknowledgedKey: "v2" }).allowSending).toBe(true);
    // Accepted, then the survey changed and is being checked again.
    expect(
      gate({ files: { status: "loading", key: "v3" }, acknowledgedKey: "v2" })
        .allowSending,
    ).toBe(false);
  });
});
