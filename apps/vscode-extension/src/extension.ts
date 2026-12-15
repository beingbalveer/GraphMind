import * as vscode from "vscode";
import {
  GraphMindClientError,
  buildWebWorkspaceUrl,
  computeLineRange,
  explainSelection,
  type ExplainSelectionInput,
} from "./graphmindClient";

const TOKEN_SECRET_KEY = "graphmind.apiToken";
const DEFAULT_API_BASE_URL = "http://localhost:8300";
const DEFAULT_WEB_BASE_URL = "http://localhost:3300";

export function activate(context: vscode.ExtensionContext): void {
  const output = vscode.window.createOutputChannel("GraphMind");
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  status.text = "$(book) GraphMind";
  status.tooltip = "GraphMind: Explain in GraphMind";
  status.command = "graphmind.explainSelection";
  status.show();

  const setToken = vscode.commands.registerCommand("graphmind.setApiToken", async () => {
    const value = await vscode.window.showInputBox({
      prompt: "Enter your GraphMind API token (stored in VS Code SecretStorage)",
      placeHolder: "Paste token",
      password: true,
      ignoreFocusOut: true,
      validateInput: (candidate) =>
        candidate.trim() ? undefined : "Token cannot be empty.",
    });
    if (value === undefined) return;
    const token = value.trim();
    if (!token) return;
    await context.secrets.store(TOKEN_SECRET_KEY, token);
    vscode.window.showInformationMessage("GraphMind API token saved securely.");
  });

  const clearToken = vscode.commands.registerCommand("graphmind.clearApiToken", async () => {
    await context.secrets.delete(TOKEN_SECRET_KEY);
    vscode.window.showInformationMessage("GraphMind API token removed.");
  });

  const explain = vscode.commands.registerCommand("graphmind.explainSelection", async () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor) {
      vscode.window.showWarningMessage("Open an editor and select code or text first.");
      return;
    }
    const selectedText = editor.document.getText(editor.selection);
    if (!selectedText.trim()) {
      vscode.window.showWarningMessage("Select code or text to explain in GraphMind.");
      return;
    }

    const config = vscode.workspace.getConfiguration("graphmind");
    const apiBaseUrl = config.get<string>("apiBaseUrl", DEFAULT_API_BASE_URL);
    const webBaseUrl = config.get<string>("webBaseUrl", DEFAULT_WEB_BASE_URL);
    const workspaceId = config.get<string>("workspaceId", "").trim();
    const token = (await context.secrets.get(TOKEN_SECRET_KEY))?.trim();
    if (!token) {
      const action = await vscode.window.showWarningMessage(
        "GraphMind API token is not set. Run GraphMind: Set API Token.",
        "Set API Token",
      );
      if (action === "Set API Token") {
        await vscode.commands.executeCommand("graphmind.setApiToken");
      }
      return;
    }

    const lines = computeLineRange(editor.selection.start, editor.selection.end);
    const input: ExplainSelectionInput = {
      text: selectedText,
      filePath: editor.document.fileName,
      relativePath: vscode.workspace.asRelativePath(editor.document.uri),
      startLine: lines.startLine,
      endLine: lines.endLine,
      languageId: editor.document.languageId,
    };

    status.text = "$(sync~spin) GraphMind";
    try {
      const result = await vscode.window.withProgress(
        {
          location: vscode.ProgressLocation.Notification,
          title: "Sending selection to GraphMind…",
          cancellable: false,
        },
        async (progress) => {
          progress.report({ message: "Creating node in your active workspace…" });
          return explainSelection({ apiBaseUrl, token, workspaceId }, input);
        },
      );
      output.appendLine(
        `Created GraphMind node ${result.node.id} in workspace ${result.workspaceId} (${input.relativePath}:${input.startLine}-${input.endLine}).`,
      );
      status.text = "$(check) GraphMind";
      const action = await vscode.window.showInformationMessage(
        `GraphMind created a node in workspace ${result.workspaceId}.`,
        "Open in GraphMind",
      );
      if (action === "Open in GraphMind") {
        try {
          const url = buildWebWorkspaceUrl(webBaseUrl, result.workspaceId);
          await vscode.workspace.openExternal(vscode.Uri.parse(url));
        } catch (error) {
          const message =
            error instanceof GraphMindClientError
              ? error.message
              : "Could not build the GraphMind workspace URL.";
          vscode.window.showErrorMessage(`GraphMind: ${message}`);
        }
      }
    } catch (error) {
      const message =
        error instanceof GraphMindClientError
          ? error.message
          : "Unexpected error while calling GraphMind.";
      output.appendLine(`GraphMind error: ${message}`);
      vscode.window.showErrorMessage(`GraphMind: ${message}`);
      status.text = "$(warning) GraphMind";
    } finally {
      // Reset the transient progress indicator after showing the outcome.
      setTimeout(() => {
        status.text = "$(book) GraphMind";
      }, 2500);
    }
  });

  context.subscriptions.push(output, status, setToken, clearToken, explain);
}

export function deactivate(): void {
  // Disposables are registered on the extension context.
}
