import { createSlice, PayloadAction } from "@reduxjs/toolkit";
import { AxiosError } from "axios";
import { Surveys } from "../../types/api";

interface SurveysState {
  isLoading: boolean;
  error: AxiosError | null;
  data: Surveys | null;
  // Organization scope (see organizationScopeKey) the data was loaded for;
  // null when unknown.
  scope?: string | null;
}

const initialState: SurveysState = {
  isLoading: false,
  error: null,
  data: null,
};

export const surveysSlice = createSlice({
  name: "surveys",
  initialState,
  reducers: {
    getSurveys: (state, action: PayloadAction<boolean | undefined>) => ({
      ...state,
      data: action.payload ? state.data : null,
      error: null,
      isLoading: true,
    }),
    setSurveys: {
      reducer: (
        state,
        action: PayloadAction<Surveys, string, { scope: string | null }>,
      ) => ({
        ...state,
        data: action.payload,
        scope: action.meta.scope,
        error: null,
        isLoading: false,
      }),
      prepare: (data: Surveys, scope?: string) => ({
        payload: data,
        meta: { scope: scope ?? null },
      }),
    },
    setSurveysError: (state, action: PayloadAction<AxiosError>) => ({
      ...state,
      error: action.payload,
      isLoading: false,
    }),
  },
});

export default surveysSlice.reducer;

export const surveysActions = surveysSlice.actions;
