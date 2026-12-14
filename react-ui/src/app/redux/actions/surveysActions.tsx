import { Surveys } from "../../types/api";
import { API } from "../../utils";
import { surveysActions } from "../reducers/surveysReducer";
import { createAppAsyncThunk } from "../store";

/** The organizations a request is scoped to, as a comparable key. */
export function organizationScopeKey(organizations: { id: number }[]) {
  return organizations
    .map(({ id }) => id)
    .sort((a, b) => a - b)
    .join(",");
}

export const fetchSurveys = createAppAsyncThunk<void, boolean | undefined>(
  "surveys/FETCH_SURVEYS",
  (preserveCurrentData, { dispatch, getState }) => {
    const requestedOrganizationScope = organizationScopeKey(
      getState().surveyForm.organizations,
    );
    dispatch(surveysActions.getSurveys(preserveCurrentData));
    API.get<Surveys>("/surveys/")
      .then((res) => {
        // A copied survey can trigger an initial request before its
        // organizations are committed to Redux. Ignore that response if the
        // selected organization scope has since changed.
        if (
          organizationScopeKey(getState().surveyForm.organizations) !==
          requestedOrganizationScope
        ) {
          return;
        }
        dispatch(
          surveysActions.setSurveys(res.data, requestedOrganizationScope),
        );
      })
      .catch((err) => {
        if (
          organizationScopeKey(getState().surveyForm.organizations) !==
          requestedOrganizationScope
        ) {
          return;
        }
        dispatch(surveysActions.setSurveysError(err));
      });
  },
);
