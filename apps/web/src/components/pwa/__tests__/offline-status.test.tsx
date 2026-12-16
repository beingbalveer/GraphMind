import "fake-indexeddb/auto";
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const canvasApi = vi.hoisted(() => ({
  readCanvasLayout: vi.fn(),
  writeCanvasLayout: vi.fn(),
}));
vi.mock("@/lib/canvasApi", () => canvasApi);
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ isAuthenticated: true, isLoading: false }),
}));

import { OfflineStatus } from "../OfflineStatus";
import { ServiceWorkerRegistrar } from "../ServiceWorkerRegistrar";
import { MainHeader } from "@/components/layout/MainHeader";
import { ChatInput } from "@/components/chat/ChatInput";
import { __resetOfflineStorageForTests } from "@/lib/offline/db";
import {
  getOfflineStatus,
  resetOfflineStatusForTests,
  setQueueStatus,
} from "@/lib/offline/status";
import {
  enqueueCanvasWrite,
  flushPendingCanvasWrites,
  listPendingCanvasWrites,
  __resetSyncQueueForTests,
} from "@/lib/offline/syncQueue";

beforeEach(async () => {
  window.localStorage.clear();
  canvasApi.readCanvasLayout.mockReset();
  canvasApi.writeCanvasLayout.mockReset();
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
  __resetSyncQueueForTests();
});

afterEach(async () => {
  await __resetOfflineStorageForTests();
  resetOfflineStatusForTests();
  __resetSyncQueueForTests();
});

describe("OfflineStatus", () => {
  it("announces online status in the header", async () => {
    render(<OfflineStatus />);
    const status = screen.getByTestId("offline-status");
    await waitFor(() => expect(status).toHaveAttribute("data-online", "true"));
    expect(status).toHaveTextContent("Online");
    expect(status).toHaveAttribute("role", "status");
    expect(status).toHaveAttribute("aria-live", "polite");
  });

  it("reacts to browser offline/online events and reports queued canvas writes", async () => {
    render(<OfflineStatus />);
    const status = screen.getByTestId("offline-status");
    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    await waitFor(() => expect(status).toHaveTextContent("Offline"));
    expect(status).toHaveAttribute("data-online", "false");

    act(() => {
      setQueueStatus(2, false);
    });
    await waitFor(() => expect(status).toHaveTextContent("Offline · 2 queued"));

    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    await waitFor(() => expect(status).toHaveAttribute("data-online", "true"));
    expect(getOfflineStatus().online).toBe(true);
  });

  it("surfaces syncing, cached, and conflict states accessibly", async () => {
    render(<OfflineStatus />);
    const status = screen.getByTestId("offline-status");
    act(() => setQueueStatus(1, false));
    await waitFor(() => expect(status).toHaveTextContent("Syncing 1"));

    act(() => setQueueStatus(0, true));
    await waitFor(() => expect(status).toHaveTextContent("Sync conflict"));
    expect(status).toHaveAttribute("data-conflict", "true");

    act(() => setQueueStatus(0, false));
    await waitFor(() => expect(status).toHaveTextContent("Online"));
  });

  it("explains degraded offline behavior when offline storage is unavailable", async () => {
    render(<OfflineStatus />);
    const status = screen.getByTestId("offline-status");
    act(() => {
      resetOfflineStatusForTests({ online: false, storageAvailable: false });
    });
    await waitFor(() => expect(status).toHaveTextContent("Offline · limited"));
    expect(status).toHaveAttribute("data-storage-available", "false");
    expect(status.getAttribute("title")).toMatch(/offline storage is unavailable/i);
  });

  it("is present in the workspace header", async () => {
    render(<MainHeader workspaceName="Offline check" />);
    expect(screen.getByTestId("offline-status")).toBeInTheDocument();
  });

  it("flushes queued canvas layout writes on startup and when the browser reconnects", async () => {
    const layout = {
      version: "spine-v1" as const,
      topologyKey: "t",
      viewport: null,
      positions: { a: { x: 1, y: 2 } },
      collapsedNodeIds: [],
      focusMode: false,
      focusNodeId: null,
    };
    canvasApi.writeCanvasLayout.mockImplementation(
      async (_workspaceId, _chatId, _kind, _revision, sent) => ({
        layout: sent,
        revision: 1,
      }),
    );
    const descriptor = Object.getOwnPropertyDescriptor(navigator, "onLine");
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: false,
    });
    try {
      await enqueueCanvasWrite({
        workspaceId: "w-offline",
        chatId: "chat1",
        kind: "conversation",
        layout,
        baseRevision: 0,
        operationId: "op-reconnect",
      });
      render(<OfflineStatus />);
      await waitFor(() => expect(screen.getByTestId("offline-status")).toHaveAttribute("data-online", "false"));
      expect(screen.getByTestId("offline-status")).toHaveTextContent("Offline · 1 queued");
      expect(canvasApi.writeCanvasLayout).not.toHaveBeenCalled();

      Object.defineProperty(navigator, "onLine", {
        configurable: true,
        value: true,
      });
      act(() => {
        window.dispatchEvent(new Event("online"));
      });
      await waitFor(() =>
        expect(canvasApi.writeCanvasLayout).toHaveBeenCalledWith(
          "w-offline",
          "chat1",
          "conversation",
          0,
          layout,
        ),
      );
      await waitFor(async () => expect(await listPendingCanvasWrites()).toEqual([]));
      expect(screen.getByTestId("offline-status")).toHaveAttribute("data-online", "true");
      await flushPendingCanvasWrites();
    } finally {
      if (descriptor) Object.defineProperty(navigator, "onLine", descriptor);
      else delete (navigator as unknown as { onLine?: boolean }).onLine;
    }
  });

  it("disables the chat composer while offline", async () => {
    const onSend = vi.fn();
    render(
      <ChatInput
        onSendMessage={onSend}
        onStopStreaming={vi.fn()}
        isStreaming={false}
        offline
      />,
    );
    expect(screen.getByRole("textbox")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();
    expect(screen.getByText(/you're offline/i)).toBeInTheDocument();
  });
});

describe("ServiceWorkerRegistrar", () => {
  it("is a safe no-op when service workers are unsupported", () => {
    expect(() => render(<ServiceWorkerRegistrar />)).not.toThrow();
  });

  it("registers the app-shell worker when supported", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(navigator, "serviceWorker");
    const register = vi.fn().mockResolvedValue({
      addEventListener: vi.fn(),
      installing: null,
    });
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { register, controller: null },
    });
    try {
      render(<ServiceWorkerRegistrar />);
      await waitFor(() =>
        expect(register).toHaveBeenCalledWith("/sw.js", { scope: "/" }),
      );
    } finally {
      if (descriptor) Object.defineProperty(navigator, "serviceWorker", descriptor);
      else delete (navigator as unknown as { serviceWorker?: unknown }).serviceWorker;
    }
  });

  it("swallows registration failures", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(navigator, "serviceWorker");
    const register = vi.fn().mockRejectedValue(new Error("blocked"));
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { register, controller: null },
    });
    try {
      render(<ServiceWorkerRegistrar />);
      await waitFor(() => expect(register).toHaveBeenCalled());
    } finally {
      if (descriptor) Object.defineProperty(navigator, "serviceWorker", descriptor);
      else delete (navigator as unknown as { serviceWorker?: unknown }).serviceWorker;
    }
  });
});
