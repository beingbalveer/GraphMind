import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as vscode from "vscode";
import { activate } from "../src/extension";

type CommandHandler = (...args: unknown[]) => unknown;

const state = vi.hoisted(() => ({
  handlers: new Map<string, (...args: unknown[]) => unknown>(),
  config: {
    apiBaseUrl: "http://localhost:8300",
    webBaseUrl: "http://localhost:3300",
    workspaceId: "ws_1",
  } as Record<string, string>,
  token: " tok " as string | undefined,
  openExternal: vi.fn(async (target: { toString(): string }) => {
    void target;
    return true;
  }),
  showInformationMessage: vi.fn(
    async (): Promise<string | undefined> => "Open in GraphMind",
  ),
  showWarningMessage: vi.fn(async (): Promise<string | undefined> => undefined),
  showErrorMessage: vi.fn(async (): Promise<string | undefined> => undefined),
  executed: [] as string[],
  outputLines: [] as string[],
}));

vi.mock("vscode", () => ({
  window: {
    activeTextEditor: undefined,
    createOutputChannel: vi.fn(() => ({
      appendLine: vi.fn((line: string) => state.outputLines.push(line)),
      show: vi.fn(),
      dispose: vi.fn(),
    })),
    createStatusBarItem: vi.fn(() => ({
      text: "",
      tooltip: undefined,
      command: undefined,
      show: vi.fn(),
      hide: vi.fn(),
      dispose: vi.fn(),
    })),
    showInputBox: vi.fn(async () => undefined),
    showInformationMessage: state.showInformationMessage,
    showWarningMessage: state.showWarningMessage,
    showErrorMessage: state.showErrorMessage,
    withProgress: vi.fn(
      async (
        _options: unknown,
        task: (
          progress: { report: (value: { message?: string }) => void },
          token: unknown,
        ) => Promise<unknown>,
      ) => task({ report: vi.fn() }, undefined),
    ),
  },
  workspace: {
    getConfiguration: vi.fn(() => ({
      get: vi.fn((section: string) => state.config[section]),
    })),
    asRelativePath: vi.fn(() => "src/app.ts"),
  },
  env: {
    openExternal: state.openExternal,
  },
  commands: {
    registerCommand: vi.fn((command: string, handler: CommandHandler) => {
      state.handlers.set(command, handler);
      return { dispose: vi.fn() };
    }),
    executeCommand: vi.fn(async (command: string) => {
      state.executed.push(command);
    }),
  },
  Uri: {
    parse: vi.fn((value: string) => ({
      fsPath: value,
      path: value,
      scheme: "http",
      toString: () => value,
    })),
  },
  StatusBarAlignment: { Left: 1, Right: 2 },
  ProgressLocation: { Notification: 15 },
}));

function makeContext(): vscode.ExtensionContext {
  return {
    subscriptions: [],
    secrets: {
      get: vi.fn(async () => state.token),
      store: vi.fn(async () => undefined),
      delete: vi.fn(async () => true),
    },
  };
}

describe("VS Code extension activation", () => {
  beforeEach(() => {
    state.handlers.clear();
    state.outputLines.length = 0;
    state.executed.length = 0;
    state.config = {
      apiBaseUrl: "http://localhost:8300",
      webBaseUrl: "http://localhost:3300",
      workspaceId: "ws_1",
    };
    state.token = " tok ";
    vi.clearAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vscode.window.activeTextEditor = undefined;
  });

  it("creates a node and opens the workspace with vscode.env.openExternal", async () => {
    vscode.window.activeTextEditor = {
      document: {
        uri: {
          fsPath: "/repo/src/app.ts",
          path: "/repo/src/app.ts",
          scheme: "file",
          toString: () => "file:///repo/src/app.ts",
        },
        fileName: "/repo/src/app.ts",
        languageId: "typescript",
        getText: () => "const x = compute();",
      },
      selection: {
        start: { line: 11, character: 0 },
        end: { line: 13, character: 0 },
      },
    };

    const fetchMock = vi.fn(
      async (url: string, init?: RequestInit) => {
        expect(url).toBe("http://localhost:8300/api/v1/workspaces/ws_1/nodes");
        expect(init?.method).toBe("POST");
        expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer tok");
        return {
          ok: true,
          status: 201,
          statusText: "Created",
          json: async () => ({
            id: "node-1",
            workspaceId: "ws_1",
            role: "user",
            content: "const x = compute();",
          }),
        };
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    activate(makeContext());
    const explain = state.handlers.get("graphmind.explainSelection");
    expect(explain).toBeTypeOf("function");

    await explain?.();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(state.openExternal).toHaveBeenCalledTimes(1);
    const opened = state.openExternal.mock.calls[0][0];
    expect(opened.toString()).toBe("http://localhost:3300/w/ws_1");
    expect((vscode.workspace as unknown as Record<string, unknown>).openExternal).toBeUndefined();
    expect(state.showErrorMessage).not.toHaveBeenCalled();
    expect(state.outputLines[0]).toContain("Created GraphMind node node-1");
  });
});
