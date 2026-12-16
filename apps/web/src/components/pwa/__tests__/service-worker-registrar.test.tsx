import { act, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const authState = vi.hoisted(() => ({
  isAuthenticated: false,
  isLoading: false,
}));

vi.mock("@/context/AuthContext", () => ({
  useAuth: () => authState,
}));

import { ServiceWorkerRegistrar } from "../ServiceWorkerRegistrar";

describe("ServiceWorkerRegistrar", () => {
  const originalServiceWorker = Object.getOwnPropertyDescriptor(navigator, "serviceWorker");
  let register: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    authState.isAuthenticated = false;
    authState.isLoading = false;
    register = vi.fn().mockResolvedValue({
      addEventListener: vi.fn(),
      installing: null,
    });
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { register, controller: null },
    });
  });

  afterEach(() => {
    if (originalServiceWorker) {
      Object.defineProperty(navigator, "serviceWorker", originalServiceWorker);
    } else {
      delete (navigator as unknown as { serviceWorker?: unknown }).serviceWorker;
    }
  });

  it("skips registration before login and registers after authentication without remounting", async () => {
    const { rerender, unmount } = render(<ServiceWorkerRegistrar />);
    await act(async () => {
      window.dispatchEvent(new Event("load"));
    });
    expect(register).not.toHaveBeenCalled();

    authState.isAuthenticated = true;
    rerender(<ServiceWorkerRegistrar />);
    await act(async () => {
      window.dispatchEvent(new Event("load"));
    });

    await waitFor(() =>
      expect(register).toHaveBeenCalledWith("/sw.js", { scope: "/" }),
    );
    expect(register).toHaveBeenCalledTimes(1);
    unmount();
  });

  it("stays a no-op when service workers are unsupported", async () => {
    delete (navigator as unknown as { serviceWorker?: unknown }).serviceWorker;
    authState.isAuthenticated = true;
    const { unmount } = render(<ServiceWorkerRegistrar />);
    await act(async () => {
      window.dispatchEvent(new Event("load"));
    });
    expect(register).not.toHaveBeenCalled();
    unmount();
  });
});
