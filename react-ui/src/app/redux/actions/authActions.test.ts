import { afterEach, describe, expect, it, vi } from "vitest";
import { API } from "../../utils";
import { createTestStore } from "../store";
import { loadUserData, logout } from "./authActions";

const user = { id: 42, display_name: "Test User" };

afterEach(() => {
  vi.restoreAllMocks();
});

describe("authentication through the Redux store", () => {
  it("clears the signed-in user before redirecting on logout", async () => {
    const location = { href: "" };
    vi.spyOn(window, "location", "get").mockReturnValue(location as Location);
    const store = createTestStore({ auth: { is_logged: true, user } });

    await store.dispatch(logout());

    expect(store.getState().auth).toEqual({
      is_logged: false,
      user: undefined,
    });
    expect(location.href).toBe(
      `${import.meta.env.VITE_APP_API_ENDPOINT}/auth/logout/`,
    );
  });

  it("loads the signed-in user and finishes the loading state", async () => {
    vi.spyOn(API, "get").mockResolvedValue({ status: 200, data: user });
    const store = createTestStore();

    const request = store.dispatch(loadUserData());
    expect(store.getState().app.isLoading).toBe(true);
    await request;

    expect(store.getState().auth).toEqual({ is_logged: true, user });
    expect(store.getState().app.isLoading).toBe(false);
  });

  it("clears a stale user and finishes loading when authentication fails", async () => {
    vi.spyOn(API, "get").mockRejectedValue(new Error("Session expired"));
    const store = createTestStore({ auth: { is_logged: true, user } });

    await store.dispatch(loadUserData());

    expect(store.getState().auth).toEqual({
      is_logged: false,
      user: undefined,
    });
    expect(store.getState().app.isLoading).toBe(false);
  });
});
