import React from "react";
import {
  ColumnDef,
  SortingState,
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { Pagination, Table } from "@wfp/react";

export type DataColumn<T extends object> = ColumnDef<T> & {
  accessorKey: Extract<keyof T, string>;
  header: string;
};

interface Props<T extends object> {
  data: T[];
  columns: DataColumn<T>[];
  defaultPageSize?: number;
  showPagination?: boolean;
  totalItems?: number;
  showSort?: boolean;
  loadPage?: (filters: { page_size: number; page: number }) => void;
  sortBy?: SortingState;
}

export function TableComponent<T extends object>({
  data,
  columns,
  defaultPageSize = 10,
  showPagination = true,
  totalItems,
  showSort = false,
  loadPage,
  sortBy,
}: Props<T>) {
  const memoData = React.useMemo(
    () => (Array.isArray(data) ? data : []),
    [data],
  );
  const table = useReactTable({
    data: memoData,
    columns,
    initialState: {
      pagination: { pageIndex: 0, pageSize: defaultPageSize },
      sorting: sortBy || [],
    },
    enableSorting: showSort,
    sortDescFirst: false,
    manualPagination: !!loadPage,
    rowCount: totalItems,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
  });
  const { pageIndex, pageSize } = table.getState().pagination;

  const changePage = ({
    page,
    pageSize: nextPageSize,
  }: {
    page: number;
    pageSize: number;
  }) => {
    table.setPagination({ pageIndex: page - 1, pageSize: nextPageSize });
    loadPage?.({ page_size: nextPageSize, page });
  };

  return (
    <>
      <Table>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => {
                const sorted = header.column.getIsSorted();
                return (
                  <th
                    key={header.id}
                    colSpan={header.colSpan}
                    className="survey-table-header"
                    style={{ width: header.column.columnDef.size }}
                    aria-sort={
                      header.column.getCanSort()
                        ? sorted === "asc"
                          ? "ascending"
                          : sorted === "desc"
                            ? "descending"
                            : "none"
                        : undefined
                    }
                  >
                    {header.isPlaceholder ? null : header.column.getCanSort() ? (
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          width: "100%",
                          border: 0,
                          padding: 0,
                          background: "transparent",
                          font: "inherit",
                          color: "inherit",
                          cursor: "pointer",
                        }}
                      >
                        <span>
                          {flexRender(
                            header.column.columnDef.header,
                            header.getContext(),
                          )}
                        </span>
                        <span aria-hidden="true">
                          {sorted === "desc"
                            ? " ↓"
                            : sorted === "asc"
                              ? " ↑"
                              : "↑↓"}
                        </span>
                      </button>
                    ) : (
                      flexRender(
                        header.column.columnDef.header,
                        header.getContext(),
                      )
                    )}
                  </th>
                );
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id} className="survey-table-cell">
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </Table>
      {showPagination && (
        <Pagination
          pageSize={pageSize}
          pageSizes={[10, 20, 30]}
          page={pageIndex + 1}
          totalItems={totalItems ?? memoData.length}
          onChange={changePage}
        />
      )}
    </>
  );
}

export default TableComponent;
