import React, {
  useImperativeHandle,
  useMemo,
  useState,
  useEffect,
} from "react";

import { Button, Loading } from "@wfp/react";
type ButtonKind = React.ComponentProps<typeof Button>["kind"];
import { useAppDispatch } from "../../redux/store";
import { CellContext } from "@tanstack/react-table";
import { useTranslation } from "react-i18next";
import TableComponent, { DataColumn } from "../TableComponent";
import Filters from "../Filters";
import { fetchSavedSurveys } from "../../redux/actions/savedSurveysActions";

const loadingContent = (
  <div
    style={{
      display: "flex",
      justifyContent: "center",
      alignItems: "center",
      height: "100%",
    }}
  >
    <Loading withOverlay={false} />
  </div>
);

interface ActionComponentInterface {
  text: string;
  Component: any;
  kind: ButtonKind;
  onClick: (arg0: unknown) => unknown;
  id: string;
}

export interface ActionsInterface {
  edit: (id: string | number) => void;
  delete: (id: string | number) => void;
  share: (id: string | number) => void;
}

export const generateActions = (
  original: ColumnData,
  actions: ActionsInterface,
  t: (string: string) => string,
) => {
  const uuid = original.uuid;
  if (uuid === undefined) return null;
  const actionComponents: ActionComponentInterface[] = [
    {
      text: t("actions.edit"),
      Component: Button,
      kind: "primary",
      onClick: () => actions.edit(uuid),
      id: `edit-${original.uuid}`,
    },
    {
      text: t("actions.share"),
      Component: Button,
      kind: "primary",
      onClick: () => actions.share(uuid),
      id: `share-${original.uuid}`,
    },
    {
      text: t("actions.delete"),
      Component: Button,
      kind: "danger--primary",
      onClick: () => actions.delete(uuid),
      id: `delete-${original.uuid}`,
    },
  ];

  return (
    <div className="surveyActionsWrapper">
      {actionComponents.map(({ Component, text, id, ...props }) => (
        <div key={`action--wrapper--${id}`} className="survey-action">
          <Component
            key={`${typeof Component}-${id}`}
            data-testid={`saved-survey-${id}`}
            {...props}
            small
          >
            {text}
          </Component>
        </div>
      ))}
    </div>
  );
};

type ColumnData = {
  uuid?: string | number;
  updated_at?: string;
  [key: string]: unknown;
};

const SurveyTable = React.forwardRef(
  (
    {
      data = [],
      isFetching,
      count,
      actions,
    }: {
      data?: ColumnData[];
      isFetching: boolean;
      count: number;
      actions: ActionsInterface;
    },
    ref,
  ) => {
    const { t } = useTranslation();
    const dispatch = useAppDispatch();

    const [filters, setFilters] = useState({});
    const [paginationFilters, setPaginationFilters] = useState({});
    const [showFilters, setShowFilters] = useState(false);

    useEffect(() => {
      loadPage(paginationFilters);
    }, [paginationFilters]);

    useEffect(() => {
      loadPage(filters);
    }, [filters]);

    const loadPage = (filterParams: Record<string, unknown>) => {
      dispatch(fetchSavedSurveys(filterParams));
    };

    const updateFilters = (newFilters: object) => {
      setFilters(newFilters);
      setPaginationFilters(newFilters);
    };

    const clearFilters = () => {
      setFilters({});
      setPaginationFilters({});
      loadPage({});
    };

    useImperativeHandle(ref, () => ({
      clearFilters,
    }));

    const columns: DataColumn<ColumnData>[] = [
      {
        header: t("surveyTable.name"),
        accessorKey: "name",
      },
      {
        header: t("surveyTable.organizations"),
        accessorKey: "organizations",
      },
      {
        header: t("surveyTable.category"),
        accessorKey: "survey_category",
      },
      {
        header: t("surveyTable.type"),
        accessorKey: "survey_type",
      },
      {
        header: t("surveyTable.mode"),
        accessorKey: "survey_mode",
      },
      {
        header: t("surveyTable.context"),
        accessorKey: "attributes",
      },
      {
        header: t("surveyTable.lastSavedDate"),
        accessorKey: "sortable_updated_at", // Use sortable_updated_at for sorting
        cell: ({ row }) => (
          // Display formatted_updated_at
          <span>{row.original.updated_at}</span>
        ),
      },
      {
        header: "",
        accessorKey: "actions",
        cell: (d: CellContext<ColumnData, unknown>) =>
          generateActions(d.row.original, actions, t),
        enableSorting: false,
      },
    ];

    const filtersProps = {
      columns,
      filters,
      showFilters,
      setShowFilters,
      setFilters,
      updateFilters,
      clearFilters,
    };

    if (isFetching) {
      return loadingContent;
    }

    return (
      <div>
        <Filters {...filtersProps} />
        <div className="table" data-testid="saved-surveys-table">
          <TableComponent
            columns={columns}
            data={data}
            showPagination
            totalItems={count}
            sortBy={[{ id: "sortable_updated_at", desc: true }]}
            showSort
          />
        </div>
      </div>
    );
  },
);

SurveyTable.displayName = "SurveyTable";

export default SurveyTable;
