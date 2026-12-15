import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, userEvent, within } from "../../utils/tests";
import TableComponent, { DataColumn } from "./index";

const data = Array.from({ length: 12 }, (_, index) => ({
  name: `Survey ${String(index + 1).padStart(2, "0")}`,
  saved: index,
}));
const columns: DataColumn<(typeof data)[number]>[] = [
  { accessorKey: "name", header: "Name" },
  {
    accessorKey: "saved",
    header: "Saved",
    cell: ({ row }) => <span>Saved {row.original.saved}</span>,
  },
];

describe("survey table migration", () => {
  it("renders custom cells and supports keyboard sorting", async () => {
    const user = userEvent.setup();
    render(
      <TableComponent
        data={data}
        columns={columns}
        showSort
        showPagination={false}
      />,
    );
    const name = screen.getByRole("button", { name: "Name" });
    name.focus();
    await user.keyboard("{Enter}{Enter}");
    const rows = screen.getAllByRole("row");
    expect(within(rows[1]).getByText("Survey 12")).toBeInTheDocument();
    expect(within(rows[1]).getByText("Saved 11")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Name" })).toHaveAttribute(
      "aria-sort",
      "descending",
    );
  });

  it("paginates client data and changes page size", async () => {
    const user = userEvent.setup();
    render(<TableComponent data={data} columns={columns} />);
    expect(screen.queryByText("Survey 11")).not.toBeInTheDocument();
    await user.click(
      document.querySelector<HTMLButtonElement>(
        ".wfp--pagination__button--forward",
      )!,
    );
    expect(screen.getByText("Survey 11")).toBeInTheDocument();
    expect(screen.queryByText("Survey 01")).not.toBeInTheDocument();
    await user.selectOptions(screen.getAllByRole("combobox")[0], "20");
    expect(screen.getByText("Survey 01")).toBeInTheDocument();
    expect(screen.getByText("Survey 12")).toBeInTheDocument();
  });

  it("requests server pages without slicing the returned page again", async () => {
    const user = userEvent.setup();
    const loadPage = vi.fn();
    const view = render(
      <TableComponent
        data={data.slice(0, 10)}
        columns={columns}
        totalItems={12}
        loadPage={loadPage}
      />,
    );
    await user.click(
      document.querySelector<HTMLButtonElement>(
        ".wfp--pagination__button--forward",
      )!,
    );
    expect(loadPage).toHaveBeenCalledWith({ page: 2, page_size: 10 });
    view.rerender(
      <TableComponent
        data={data.slice(10)}
        columns={columns}
        totalItems={12}
        loadPage={loadPage}
      />,
    );
    expect(screen.getByText("Survey 11")).toBeInTheDocument();
    expect(screen.getByText("Survey 12")).toBeInTheDocument();
  });
});
