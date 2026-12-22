import React from "react";
import '@testing-library/jest-dom/extend-expect';
import { Provider } from "react-redux";
import { MemoryRouter } from "react-router-dom";
import { fireEvent, render, screen, within } from "../../utils/tests";
import Layout from "./index";
import { API } from "../../utils";
import { vi } from "vitest";
import { createTestStore } from "../../redux/store";

const store = createTestStore();

function Wrapper({ children }) {
  return (
    <MemoryRouter>
      <Provider store={store}>{children}</Provider>
    </MemoryRouter>
  );
}

describe("Layout", async () => {
  it("should match snapshot", () => {
    const { container } = render(
      <Layout title="TEST_TITLE" subTitle="TEST_SUBTITLE">
        TEST_CHILDREN
      </Layout>,
      { wrapper: Wrapper }
    );

    expect(container).toMatchSnapshot();
  });

  it("should set correct document title", () => {
    render(<Layout title="TEST_TITLE" />, { wrapper: Wrapper });

    expect(document.title).toMatchInlineSnapshot(
      '"TEST_TITLE | WFP Survey Designer"'
    );
  });

  it("shouldn't show loading indicator", async () => {
    render(<Layout />, { wrapper: Wrapper });

    const loadingIndicator = screen.queryByTestId("loading-indicator");

    expect(loadingIndicator).not.toBeInTheDocument();
  });

  it("should show loading indicator", async () => {
    const store = createTestStore({
      app: {
        isLoading: true,
      },
    });

    function Wrapper({ children }) {
      return (
        <MemoryRouter>
          <Provider store={store}>{children}</Provider>
        </MemoryRouter>
      );
    }

    render(<Layout />, { wrapper: Wrapper });

    const loadingIndicator = screen.getByTestId("loading-indicator");
    expect(loadingIndicator).toBeInTheDocument();
  });

  it("shows feedback only when signed in", () => {
    const { unmount } = render(<Layout title="TEST_TITLE" />, {
      wrapper: Wrapper,
    });
    expect(
      screen.queryByRole("button", { name: "feedback.entry.yes" })
    ).not.toBeInTheDocument();
    unmount();

    const signedIn = createTestStore({ auth: { is_logged: true } });
    render(<Layout title="TEST_TITLE" />, {
      wrapper: ({ children }) => (
        <MemoryRouter>
          <Provider store={signedIn}>{children}</Provider>
        </MemoryRouter>
      ),
    });
    expect(
      screen.getByRole("button", { name: "feedback.entry.yes" })
    ).toBeInTheDocument();
  });

  it("offers both thumbs again on the next wizard step", async () => {
    const request = vi.spyOn(API, "post").mockResolvedValue({ data: {} });
    const signedIn = createTestStore({ auth: { is_logged: true } });
    try {
      const { rerender } = render(
        <Layout feedback={{ page: "Define survey", pageKey: "survey" }} />,
        {
          wrapper: ({ children }) => (
            <MemoryRouter>
              <Provider store={signedIn}>{children}</Provider>
            </MemoryRouter>
          ),
        },
      );
      fireEvent.click(screen.getByText("feedback.entry.yes"));
      const dialog = within(await screen.findByRole("dialog"));
      fireEvent.change(dialog.getByLabelText("feedback.form.message"), {
        target: { value: "Clear" },
      });
      fireEvent.click(dialog.getByText("feedback.form.send"));
      fireEvent.click(await dialog.findByText("feedback.sent.back"));
      expect(screen.getByText("feedback.entry.thanks")).toBeVisible();

      rerender(<Layout feedback={{ page: "Design survey", pageKey: "modules" }} />);
      expect(screen.getByText("feedback.entry.no")).toBeVisible();
      expect(screen.getByText("feedback.entry.yes")).toBeVisible();
    } finally {
      request.mockRestore();
    }
  });
});
