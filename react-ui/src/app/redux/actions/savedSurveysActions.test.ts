import { afterEach, describe, expect, it, vi } from "vitest";
import { API } from "../../utils";
import { createTestStore } from "../store";
import { getSavedSurveyCopy } from "./savedSurveysActions";

afterEach(() => vi.restoreAllMocks());

describe("copying a saved survey through the store", () => {
  it("unwraps the Axios response and retains the copied survey UUID", async () => {
    const copied = { uuid: "copied-survey", name: "Copied survey" };
    vi.spyOn(API, "get").mockResolvedValue({ status: 200, data: copied });
    const store = createTestStore();

    const response = await store
      .dispatch(getSavedSurveyCopy({ uuid: "original-survey" }))
      .unwrap();

    expect(response.data.uuid).toBe("copied-survey");
    expect(store.getState().savedSurveys.detail).toEqual(copied);
    expect(store.getState().notification.kind).toBe("success");
  });

  it("rejects a failed copy and keeps a readable error notification", async () => {
    vi.spyOn(API, "get").mockRejectedValue({
      response: {
        status: 400,
        data: { detail: "This survey cannot be copied." },
      },
    });
    const store = createTestStore();

    await expect(
      store.dispatch(getSavedSurveyCopy({ uuid: "original-survey" })).unwrap(),
    ).rejects.toBeDefined();

    expect(store.getState().savedSurveys.detail).toBeNull();
    expect(store.getState().notification.kind).toBe("error");
    expect(store.getState().notification.msg).toContain(
      "This survey cannot be copied.",
    );
  });
});
