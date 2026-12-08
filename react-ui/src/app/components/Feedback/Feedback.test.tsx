import React from "react";
import "@testing-library/jest-dom";
import { within } from "@testing-library/react";
import { vi } from "vitest";
import { API } from "../../utils";
import { render, screen, userEvent, waitFor } from "../../utils/tests";
import Feedback from "./index";

vi.mock("../../utils", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../utils")>()),
  API: { post: vi.fn(), get: vi.fn() },
}));

const get = vi.mocked(API.get);
const post = API.post as unknown as ReturnType<typeof vi.fn>;

const location = {
  pageKey: "modules",
  page: "Step 2 of 4 · Design your survey",
  surveyName: "Household Food Security Survey",
  surveyUuid: "123e4567-e89b-12d3-a456-426655440000",
};

// No i18n instance in unit tests: t() returns the key.
const send = () => screen.getByRole("button", { name: "feedback.form.send" });

async function typeMessage(text: string) {
  await userEvent.type(
    await screen.findByLabelText("feedback.form.message"),
    text,
  );
}

describe("Feedback", () => {
  beforeEach(() => {
    get.mockReset();
    get.mockResolvedValue({
      data: [
        { code: "CUSTOM", label: "Module layout" },
        { code: "EXPORT_PROBLEM", label: "Export problem" },
      ],
    });
    post.mockReset();
    post.mockResolvedValue({ data: {} });
  });

  it("sends feedback with topics and context from thumbs down", async () => {
    render(<Feedback {...location} />);

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(get).not.toHaveBeenCalled();
    await userEvent.click(
      screen.getByRole("button", { name: "feedback.entry.no" }),
    );

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(
      screen.getByText("feedback.form.categories.title"),
    ).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith(
      "feedback/topics/",
      expect.objectContaining({
        params: { page_key: "modules" },
      }),
    );
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    expect(
      within(screen.getByRole("dialog"))
        .getAllByRole("button", { pressed: false })
        .map((button) => button.textContent),
    ).toEqual(["Module layout", "Export problem"]);
    expect(
      screen.getByText(
        "Step 2 of 4 · Design your survey · Household Food Security Survey · feedback.form.contextBrowser",
      ),
    ).toBeInTheDocument();
    expect(send()).toBeDisabled();

    const topic = screen.getByRole("button", {
      name: "Export problem",
    });
    await userEvent.click(topic);
    expect(topic).toHaveAttribute("aria-pressed", "true");
    await typeMessage("  The XLSForm export drops my labels  ");
    expect(screen.getByText("feedback.form.count")).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("checkbox", { name: "feedback.form.contact" }),
    );
    await userEvent.click(send());

    expect(await screen.findByText("feedback.sent.title")).toBeInTheDocument();
    expect(post).toHaveBeenCalledTimes(1);
    const [url, payload] = post.mock.calls[0];
    expect(url).toBe("feedback/");
    expect(payload).toEqual({
      message: "The XLSForm export drops my labels",
      topics: ["EXPORT_PROBLEM"],
      sentiment: "NEGATIVE",
      context: {
        page: location.page,
        page_key: location.pageKey,
        survey_name: location.surveyName,
        survey_uuid: location.surveyUuid,
        page_url: window.location.href,
      },
      can_contact: true,
    });

    await userEvent.click(
      screen.getByRole("button", { name: "feedback.sent.back" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("accepts a message if optional topics cannot load", async () => {
    get.mockRejectedValueOnce(new Error("Network Error"));
    render(<Feedback page="Help" />);
    await userEvent.click(
      screen.getByRole("button", { name: "feedback.entry.no" }),
    );
    expect(
      await screen.findByText("feedback.form.topicsUnavailable"),
    ).toBeVisible();
    await typeMessage("Hello");
    await userEvent.click(send());
    await screen.findByText("feedback.sent.title");
    expect(post.mock.calls[0][1]).toMatchObject({
      topics: [],
      context: {
        page: "Help",
        page_key: "general",
        page_url: window.location.href,
      },
    });
  });

  it("refreshes topic choices and retains the message after an admin changes the list", async () => {
    post.mockRejectedValueOnce({
      isAxiosError: true,
      response: { data: { topics: ["Unavailable"] } },
    });
    render(<Feedback {...location} />);
    await userEvent.click(
      screen.getByRole("button", { name: "feedback.entry.no" }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "Module layout" }),
    );
    await typeMessage("Hello");
    get.mockResolvedValueOnce({ data: [] });
    await userEvent.click(send());
    expect(
      await screen.findByText("feedback.form.topicsChanged"),
    ).toBeVisible();
    expect(screen.queryByText("Module layout")).not.toBeInTheDocument();
    expect(screen.getByLabelText("feedback.form.message")).toHaveValue("Hello");
    await userEvent.click(send());
    await screen.findByText("feedback.sent.title");
    expect(post.mock.calls[1][1].topics).toEqual([]);
  });

  it("keeps the form and shows an error when sending fails", async () => {
    post.mockRejectedValueOnce(new Error("Network Error"));
    render(<Feedback {...location} />);
    await userEvent.click(
      screen.getByRole("button", { name: "feedback.entry.no" }),
    );
    await typeMessage("Hello");
    await userEvent.click(send());

    expect(await screen.findByText("feedback.form.error")).toBeInTheDocument();
    expect(screen.queryByText("feedback.sent.title")).not.toBeInTheDocument();
    expect(screen.getByLabelText("feedback.form.message")).toHaveValue("Hello");
    expect(send()).toBeEnabled();
  });

  it("opens the simple form from thumbs up and thanks the user after", async () => {
    render(<Feedback {...location} />);

    expect(
      screen.getByText("feedback.entry.thumbsQuestion"),
    ).toBeInTheDocument();
    const yes = screen.getByRole("button", { name: "feedback.entry.yes" });
    await userEvent.click(yes);

    expect(await screen.findByText("feedback.form.simple.title")).toBeVisible();
    expect(get).not.toHaveBeenCalled();
    expect(yes).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByText("feedback.form.topic")).not.toBeInTheDocument();

    await typeMessage("Works great");
    await userEvent.click(send());
    await screen.findByText("feedback.sent.title");
    expect(post.mock.calls[0][1]).toMatchObject({
      topics: [],
      sentiment: "POSITIVE",
    });

    await userEvent.click(
      screen.getByRole("button", { name: "feedback.sent.back" }),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "feedback.entry.thanks",
    );
    expect(
      screen.queryByRole("button", { name: "feedback.entry.yes" }),
    ).not.toBeInTheDocument();
  });

  it("does not thank the user when the form is cancelled", async () => {
    render(<Feedback {...location} />);
    await userEvent.click(
      screen.getByRole("button", { name: "feedback.entry.no" }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "actions.cancel" }),
    );

    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(post).not.toHaveBeenCalled();
  });

  it("works from the keyboard: focus, Tab wrap, Escape and focus return", async () => {
    render(<Feedback {...location} />);
    const trigger = screen.getByRole("button", {
      name: "feedback.entry.no",
    });
    trigger.focus();
    await userEvent.keyboard("{Enter}");

    const message = await screen.findByLabelText("feedback.form.message");
    await waitFor(() => expect(message).toHaveFocus());

    const dialog = screen.getByRole("dialog");
    const closeButton = dialog.querySelector<HTMLElement>(".wfp--modal-close");
    screen.getByRole("button", { name: "actions.cancel" }).focus();
    await userEvent.tab();
    expect(closeButton).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(
      screen.getByRole("button", { name: "actions.cancel" }),
    ).toHaveFocus();

    await userEvent.keyboard("{Escape}");
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(trigger).toHaveFocus();
    expect(post).not.toHaveBeenCalled();
  });
});
