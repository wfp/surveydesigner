import React, { useEffect, useMemo, useState } from "react";
import { Cookies } from "react-cookie";
import { useTranslation } from "react-i18next";
import { Button, Callout, InlineLoading, Tag, Text } from "@wfp/react";
import { API } from "../../utils";
import {
  getDataForGeneration,
  getOrganizationHeaders,
} from "../../utils/generate";
import { parseApiError, renderApiErrorMessage } from "../../utils/apiError";
import {
  ExternalFileReportEntry,
  ExternalFilesReport,
  ExternalFileStatus,
} from "../../types/api";
import { SurveyFormState } from "../../redux/reducers/surveyFormReducer";
import { ModulesData } from "../../contexts/ModulesContext.interface";

const STATUS_TAG: Record<ExternalFileStatus, string> = {
  not_country_specific: "info",
  global: "info",
  country_rows: "success",
  override: "success",
  missing: "warning",
};

/**
 * The check of the survey's external files, for the survey as it is now:
 * `key` identifies the generation payload a result belongs to, so a result
 * for an earlier version of the survey is never taken for the current one.
 */
export type ExternalFilesState =
  | { status: "idle" }
  | { status: "loading"; key: string }
  | { status: "ready"; key: string; report: ExternalFilesReport }
  | { status: "error"; key: string };

export function missingCountryFiles(
  report: ExternalFilesReport | null,
): ExternalFileReportEntry[] {
  return report ? report.files.filter((file) => file.status === "missing") : [];
}

interface ExternalFilesPanelProps {
  surveyForm: SurveyFormState;
  modulesData: React.MutableRefObject<ModulesData>;
  onChange: (state: ExternalFilesState) => void;
}

/**
 * Lists the external CSV files the survey is exported with and what each one
 * contains for the selected country (Step 4).
 */
function ExternalFilesPanel({
  surveyForm,
  modulesData,
  onChange,
}: ExternalFilesPanelProps) {
  const { t } = useTranslation();
  const [report, setReport] = useState<ExternalFilesReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<React.ReactNode>(null);
  const [attempt, setAttempt] = useState(0);

  const payload = useMemo(
    () =>
      surveyForm.submodules?.length
        ? getDataForGeneration(surveyForm, modulesData)
        : null,
    [surveyForm, modulesData],
  );
  const payloadKey = payload ? JSON.stringify({ ...payload, name: "" }) : "";

  useEffect(() => {
    setReport(null);
    setError(null);
    if (!payload) {
      setLoading(false);
      onChange({ status: "idle" });
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    onChange({ status: "loading", key: payloadKey });
    const fail = async (err: unknown) => {
      const parsed = err ? await parseApiError(err) : null;
      if (cancelled) return;
      setError(
        parsed
          ? renderApiErrorMessage(parsed, t("generate.externalFiles.loadError"))
          : t("generate.externalFiles.loadError"),
      );
      onChange({ status: "error", key: payloadKey });
    };
    // Same headers as the XLSX download: the API is on another origin.
    const headers = {
      "X-CSRFToken": new Cookies().get("csrftoken"),
      ...getOrganizationHeaders(surveyForm),
    };
    Promise.resolve(
      API.post<ExternalFilesReport>("/external-files/", payload, { headers }),
    )
      .then((res) => {
        if (cancelled) return undefined;
        const data = res?.data;
        if (!data || !Array.isArray(data.files)) return fail(null);
        setReport(data);
        onChange({ status: "ready", key: payloadKey, report: data });
        return undefined;
      })
      .catch((err) => (cancelled ? undefined : fail(err)))
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [payloadKey, attempt]);

  if (loading) {
    return (
      <div className="external-files-panel">
        <InlineLoading description={t("generate.externalFiles.loading")} />
      </div>
    );
  }
  if (error) {
    return (
      <div className="external-files-panel">
        <Callout
          kind="error"
          lowContrast
          title={t("generate.externalFiles.title")}
          subtitle={
            <>
              {error}
              <div className="external-files-panel__retry">
                <Button
                  kind="secondary"
                  small
                  type="button"
                  onClick={() => setAttempt((value) => value + 1)}
                >
                  {t("generate.externalFiles.retry")}
                </Button>
              </div>
            </>
          }
        />
      </div>
    );
  }
  if (!report || !report.files.length) return null;

  const missing = missingCountryFiles(report);
  const target = report.country
    ? `${report.country.name} (${report.country.iso3})`
    : t("survey.globalCountry");

  const contentLabel = (file: ExternalFileReportEntry) => {
    const rows = file.rows ?? "-";
    switch (file.status) {
      case "country_rows":
        return t("generate.externalFiles.status.countryRows", {
          rows,
          country: file.country,
        });
      case "override":
        return t("generate.externalFiles.status.override", {
          rows,
          country: file.country,
        });
      case "missing":
        return t("generate.externalFiles.status.missing", {
          country: file.country,
        });
      case "global":
        return t("generate.externalFiles.status.global", { rows });
      default:
        return t("generate.externalFiles.status.notCountrySpecific", {
          rows,
        });
    }
  };

  return (
    <div className="external-files-panel" data-testid="external-files-panel">
      <div className="external-files-panel__header">
        <Text kind="h6">{t("generate.externalFiles.title")}</Text>
        <span className="external-files-panel__target">
          {t("generate.externalFiles.builtFor", { target })}
        </span>
      </div>
      {missing.length > 0 && (
        <Callout
          kind="warning"
          lowContrast
          title={t("generate.externalFiles.missingTitle", {
            count: missing.length,
            country: report.country?.name,
          })}
          subtitle={t("generate.externalFiles.missingBody", {
            files: missing.map((file) => file.filename).join(", "),
          })}
        />
      )}
      <table className="external-files-panel__table">
        <thead>
          <tr>
            <th>{t("generate.externalFiles.file")}</th>
            <th>{t("generate.externalFiles.usedBy")}</th>
            <th>{t("generate.externalFiles.content")}</th>
          </tr>
        </thead>
        <tbody>
          {report.files.map((file) => (
            <tr key={file.filename}>
              <td>
                <code>{file.filename}</code>
                {file.source && file.source !== file.filename && (
                  <div className="external-files-panel__source">
                    {file.source}
                  </div>
                )}
              </td>
              <td>
                {(file.kinds || [file.kind])
                  .map((kind) => t(`generate.externalFiles.kind.${kind}`))
                  .join(", ")}
              </td>
              <td>
                <Tag type={STATUS_TAG[file.status] || "info"}>
                  {contentLabel(file)}
                </Tag>
                {!!file.missing_columns?.length && (
                  <div className="external-files-panel__outdated">
                    {t("generate.externalFiles.outdated", {
                      columns: file.missing_columns.join(", "),
                    })}
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default ExternalFilesPanel;
