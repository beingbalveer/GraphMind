# GraphMind VS Code Extension

Explain selected code or text in GraphMind. The extension creates a persisted node in your active GraphMind workspace with file and line metadata, then offers a link to open the workspace in the GraphMind web app.

## Commands

- **GraphMind: Explain in GraphMind** (`graphmind.explainSelection`) — available from the command palette and the editor right-click context menu when text is selected. Sends the selection with `{ source: "vscode", filePath, relativePath, startLine, endLine, languageId }` metadata to `POST /api/v1/workspaces/{workspaceId}/nodes`.
- **GraphMind: Set API Token** (`graphmind.setApiToken`) — stores a GraphMind bearer token in VS Code **SecretStorage** (not in settings or logs).
- **GraphMind: Clear API Token** (`graphmind.clearApiToken`) — removes the stored token.

## Settings

| Setting | Default | Purpose |
| --- | --- | --- |
| `graphmind.apiBaseUrl` | `http://localhost:8300` | GraphMind API origin (without `/api/v1`). |
| `graphmind.webBaseUrl` | `http://localhost:3300` | GraphMind web app origin used for the **Open in GraphMind** action. |
| `graphmind.workspaceId` | `""` | Target workspace ID. When empty, the first workspace returned by `GET /api/v1/workspaces` is used. |

## Build and test

From the repository root:

```bash
pnpm --filter @graphmind/vscode-extension typecheck
pnpm --filter @graphmind/vscode-extension lint
pnpm --filter @graphmind/vscode-extension test
pnpm --filter @graphmind/vscode-extension build
```

The build emits `apps/vscode-extension/dist/extension.js`, the entry point declared in `package.json`.

## Run locally (F5)

1. Run `pnpm install` at the repository root, then build the extension (`pnpm --filter @graphmind/vscode-extension build`).
2. Open `apps/vscode-extension` in VS Code and press **F5** to launch the Extension Development Host.
3. In the Extension Development Host, run **GraphMind: Set API Token** and paste a valid bearer token for the GraphMind API.
4. Confirm `graphmind.apiBaseUrl` points to your running GraphMind API (default `http://localhost:8300`; the web proxy origin `http://localhost:3300` also works when signed in via a token).
5. Open any file, select code or text, right-click, and choose **GraphMind: Explain in GraphMind** (or run it from the command palette).
6. The status bar shows progress and the result; use **Open in GraphMind** in the confirmation notification to open the workspace.

## Error handling

- Empty selection or no active editor → warning notification, no request sent.
- Missing token → warning with **Set API Token** action; token is never logged.
- 401/403/404/422 → clear error notification and an entry in the **GraphMind** output channel.
- Network failure or invalid base URL → actionable error notification; transient status is reset after completion.
- No workspace available → error explaining that `graphmind.workspaceId` can be set or a workspace created.

## Tests

Unit tests in `tests/graphmindClient.test.ts` mock `fetch` and cover the node API contract, workspace resolution, 1-based line metadata, error mapping, and input validation. `tests/extension.test.ts` mocks VS Code and `fetch` to cover command registration, node creation, and the **Open in GraphMind** action via `vscode.env.openExternal`. No network calls are made.

## Limitations

- A bearer token is required; VS Code cannot reuse the browser's HttpOnly session cookie.
- The command creates a single node; it does not open a GraphMind chat or stream an AI explanation inline.
- VS Code Marketplace packaging/publishing and signed `.vsix` artifacts are out of scope.
