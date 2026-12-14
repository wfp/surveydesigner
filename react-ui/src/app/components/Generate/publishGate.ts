import { ExternalFileReportEntry, ExternalFilesReport } from "../../types/api";
import { ExternalFilesState, missingCountryFiles } from "./ExternalFilesPanel";

export interface PublishGateInput {
  site: { skip_projects?: boolean } | null;
  project: unknown;
  /** The survey is built for a country (not Global). */
  countrySelected: boolean;
  files: ExternalFilesState;
  /** The survey version (files.key) whose missing files the user accepted. */
  acknowledgedKey: string | null;
}

export interface PublishGate {
  report: ExternalFilesReport | null;
  missingFiles: ExternalFileReportEntry[];
  acknowledged: boolean;
  waitingForFilesCheck: boolean;
  needsConfirmation: boolean;
  allowSending: boolean;
}

/**
 * Whether Step 4 may publish the survey.
 *
 * - Kobo has no projects (each API key is one); Ona and MoDa need a project.
 * - A country survey is published only once its external files have been
 *   checked for the survey as it is now, so a file without rows for the
 *   country can't slip through while the check is running or has failed.
 * - Files without rows for the country must be accepted, for this version of
 *   the survey: any change to it asks again.
 */
export function publishGate({
  site,
  project,
  countrySelected,
  files,
  acknowledgedKey,
}: PublishGateInput): PublishGate {
  const report = files.status === "ready" ? files.report : null;
  const missingFiles = missingCountryFiles(report);
  const acknowledged =
    files.status === "ready" && acknowledgedKey === files.key;
  const waitingForFilesCheck =
    countrySelected && (files.status === "loading" || files.status === "error");
  const needsConfirmation = missingFiles.length > 0 && !acknowledged;
  const hasProject = !!site?.skip_projects || !!project;
  return {
    report,
    missingFiles,
    acknowledged,
    waitingForFilesCheck,
    needsConfirmation,
    allowSending:
      !!site && hasProject && !waitingForFilesCheck && !needsConfirmation,
  };
}
