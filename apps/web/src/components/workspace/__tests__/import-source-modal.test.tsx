import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ImportSourceModal, detectSourceKind } from "../ImportSourceModal";
import { FileLibraryView } from "@/components/library/FileLibraryView";
import { ApiError } from "@/lib/apiClient";
import * as workspaceApi from "@/lib/workspaceApi";
import type { WorkspaceImportResult } from "@/lib/workspaceApi";

const result: WorkspaceImportResult = {
  workspaceId: "ws-1",
  rootNodeId: "node-import",
  kind: "youtube",
  title: "Async Python",
  provenance: {
    kind: "youtube",
    title: "Async Python",
    source_url: "https://www.youtube.com/watch?v=abc123",
    fetched_at: "2026-12-15T00:00:00Z",
    chunk_count: 2,
    extraction_method: "youtube_captions",
  },
  createdNodes: 4,
  createdEdges: 3,
  createdConcepts: 3,
  chunkCount: 2,
  warnings: [],
  extractionMethod: "youtube_captions",
};

function renderModal(overrides: {
  importUrl?: (workspaceId: string, sourceUrl: string) => Promise<WorkspaceImportResult>;
  importFile?: (workspaceId: string, file: File) => Promise<WorkspaceImportResult>;
} = {}) {
  const onClose = vi.fn();
  const onImported = vi.fn();
  const importUrl = overrides.importUrl ?? vi.fn().mockResolvedValue(result);
  const importFile = overrides.importFile ?? vi.fn().mockResolvedValue(result);
  render(
    <ImportSourceModal
      isOpen
      workspaceId="ws-1"
      onClose={onClose}
      onImported={onImported}
      importUrl={importUrl}
      importFile={importFile}
    />,
  );
  return { onClose, onImported, importUrl, importFile };
}

describe("BD-120 ImportSourceModal", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens from the library toolbar and refreshes files and graph after import", async () => {
    const user = userEvent.setup();
    const fetchFiles = vi
      .spyOn(workspaceApi, "fetchWorkspaceFiles")
      .mockResolvedValue([]);
    const importUrl = vi
      .spyOn(workspaceApi, "importWorkspaceUrl")
      .mockResolvedValue(result);
    const onGraphChanged = vi.fn();
    render(
      <FileLibraryView workspaceId="ws-1" onGraphChanged={onGraphChanged} />,
    );
    await waitFor(() => expect(fetchFiles).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole("button", { name: /Import source/i }));
    await user.type(
      screen.getByLabelText("Source URL"),
      "https://example.com/article",
    );
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));

    await waitFor(() =>
      expect(importUrl).toHaveBeenCalledWith(
        "ws-1",
        "https://example.com/article",
      ),
    );
    await waitFor(() => expect(onGraphChanged).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(fetchFiles).toHaveBeenCalledTimes(2));
  });

  it("uses the exact YouTube host set matching backend classification", () => {
    expect(detectSourceKind("https://www.youtube.com/watch?v=abc")).toMatch(/YouTube/);
    expect(detectSourceKind("https://youtu.be/abc")).toMatch(/YouTube/);
    expect(detectSourceKind("https://music.youtube.com/watch?v=abc")).toMatch(/YouTube/);
    expect(detectSourceKind("https://evilyoutube.com/watch?v=abc")).toBe("Article URL");
    expect(detectSourceKind("https://github.com/acme/repo")).toBe("GitHub README");
  });

  it("validates URLs before calling the API and detects the source kind", async () => {
    const user = userEvent.setup();
    const { importUrl } = renderModal();

    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/enter a youtube, article/i);
    expect(importUrl).not.toHaveBeenCalled();

    const input = screen.getByLabelText("Source URL");
    await user.type(input, "ftp://example.com/file");
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/http/i);
    expect(importUrl).not.toHaveBeenCalled();

    await user.clear(input);
    await user.type(input, "https://www.youtube.com/watch?v=abc123");
    expect(screen.getByText(/Detected: YouTube video/i)).toBeInTheDocument();
    expect(importUrl).not.toHaveBeenCalled();
  });

  it("shows progress while importing and refreshes the parent after success", async () => {
    const user = userEvent.setup();
    let resolveImport: (value: WorkspaceImportResult) => void = () => {};
    const request = new Promise<WorkspaceImportResult>((resolve) => {
      resolveImport = resolve;
    });
    const importUrl = vi.fn().mockReturnValue(request);
    const { onImported, onClose } = renderModal({ importUrl });

    await user.type(screen.getByLabelText("Source URL"), "https://example.com/article");
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));

    expect(importUrl).toHaveBeenCalledWith("ws-1", "https://example.com/article");
    expect(await screen.findByRole("status")).toHaveTextContent(/importing source/i);
    expect(screen.getByRole("button", { name: /Importing source/ })).toBeDisabled();

    resolveImport(result);

    await waitFor(() => expect(onImported).toHaveBeenCalledWith(result));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("shows retryable errors and retries the last URL import", async () => {
    const user = userEvent.setup();
    const importUrl = vi
      .fn()
      .mockRejectedValueOnce(
        new ApiError(502, "This YouTube video has no public captions available to import", {
          code: "TRANSCRIPT_UNAVAILABLE",
          recoverable: true,
          nextAction: "retry",
        }),
      )
      .mockResolvedValueOnce(result);
    const { onImported, onClose } = renderModal({ importUrl });

    await user.type(
      screen.getByLabelText("Source URL"),
      "https://www.youtube.com/watch?v=abc123",
    );
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/no public captions/i);
    expect(alert).toHaveTextContent("TRANSCRIPT_UNAVAILABLE");
    const retryButton = screen.getByRole("button", { name: /Retry/ });

    fireEvent.click(retryButton);

    await waitFor(() => expect(importUrl).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(onImported).toHaveBeenCalledWith(result));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("imports an uploaded PDF/Markdown document and rejects unsupported extensions", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const importFile = vi.fn().mockResolvedValue({ ...result, kind: "document" });
    const { onImported } = renderModal({ importFile });

    await user.click(screen.getByRole("tab", { name: "Document" }));
    const fileInput = screen.getByLabelText("Choose document file") as HTMLInputElement;
    expect(screen.getByText(/No file selected/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/choose a pdf/i);
    expect(importFile).not.toHaveBeenCalled();

    const badFile = new File(["binary"], "payload.exe", { type: "application/octet-stream" });
    await user.upload(fileInput, badFile);
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/only pdf, txt and markdown/i);
    expect(importFile).not.toHaveBeenCalled();

    const pdfFile = new File(["%PDF-1.4"], "raft_notes.pdf", { type: "application/pdf" });
    await user.upload(fileInput, pdfFile);
    expect(screen.getByText(/raft_notes\.pdf/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Import$/ }));

    await waitFor(() => expect(importFile).toHaveBeenCalledTimes(1));
    expect(importFile).toHaveBeenCalledWith("ws-1", expect.any(File));
    await waitFor(() => expect(onImported).toHaveBeenCalled());
  });
});
