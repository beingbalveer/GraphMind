"use client";

import React, { useEffect, useRef, useState } from "react";
import { AlertCircle, FilePlus, Link2, Loader2, RefreshCw, Upload } from "lucide-react";
import { ApiError } from "@/lib/apiClient";
import {
  importWorkspaceFile,
  importWorkspaceUrl,
  type WorkspaceImportResult,
} from "@/lib/workspaceApi";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal, ModalBody, ModalFooter, ModalHeader } from "@/components/ui/modal";
import { SegmentedTabs } from "@/components/ui/segmented-tabs";
import { formatBytes } from "@/lib/utils";

type ImportMode = "url" | "file";

export interface ImportSourceModalProps {
  isOpen: boolean;
  workspaceId: string;
  onClose: () => void;
  /** Called after a successful import so the library/graph can refresh. */
  onImported?: (result: WorkspaceImportResult) => void | Promise<void>;
  /** Overridable for deterministic component tests. */
  importUrl?: (workspaceId: string, sourceUrl: string) => Promise<WorkspaceImportResult>;
  importFile?: (workspaceId: string, file: File) => Promise<WorkspaceImportResult>;
}

const ALLOWED_DOCUMENT_EXTENSIONS = [".pdf", ".txt", ".md", ".markdown"];

const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
  "youtu.be",
  "www.youtu.be",
  "youtube-nocookie.com",
  "www.youtube-nocookie.com",
]);

export function detectSourceKind(sourceUrl: string): string | null {
  try {
    const parsed = new URL(sourceUrl.trim());
    const host = parsed.hostname.toLowerCase();
    if (YOUTUBE_HOSTS.has(host)) {
      return "YouTube video (public captions required)";
    }
    if (host === "github.com" || host === "www.github.com") {
      return "GitHub README";
    }
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return "Article URL";
    }
    return null;
  } catch {
    return null;
  }
}

function errorMessageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message || "The source could not be imported.";
  }
  if (error instanceof Error && error.message) return error.message;
  return "The source could not be imported. Please try again.";
}

export function ImportSourceModal({
  isOpen,
  workspaceId,
  onClose,
  onImported,
  importUrl = importWorkspaceUrl,
  importFile = importWorkspaceFile,
}: ImportSourceModalProps) {
  const [mode, setMode] = useState<ImportMode>("url");
  const [sourceUrl, setSourceUrl] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isImporting, setIsImporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<string | null>(null);
  const [lastAttempt, setLastAttempt] = useState<ImportMode | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!isOpen) {
      setMode("url");
      setSourceUrl("");
      setSelectedFile(null);
      setIsImporting(false);
      setError(null);
      setErrorCode(null);
      setLastAttempt(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }, [isOpen]);

  const detectedKind = mode === "url" ? detectSourceKind(sourceUrl) : null;

  const clearError = () => {
    setError(null);
    setErrorCode(null);
  };

  const runUrlImport = async () => {
    const trimmed = sourceUrl.trim();
    if (!trimmed) {
      setError("Enter a YouTube, article or GitHub README URL.");
      setErrorCode("VALIDATION_ERROR");
      setLastAttempt(null);
      return;
    }
    let valid = false;
    try {
      const parsed = new URL(trimmed);
      valid = parsed.protocol === "http:" || parsed.protocol === "https:";
    } catch {
      valid = false;
    }
    if (!valid) {
      setError("Enter a public http:// or https:// URL.");
      setErrorCode("VALIDATION_ERROR");
      setLastAttempt(null);
      return;
    }
    clearError();
    setIsImporting(true);
    setLastAttempt("url");
    try {
      const result = await importUrl(workspaceId, trimmed);
      await onImported?.(result);
      onClose();
    } catch (err) {
      setError(errorMessageFor(err));
      setErrorCode(err instanceof ApiError ? err.code ?? null : null);
    } finally {
      setIsImporting(false);
    }
  };

  const runFileImport = async () => {
    if (!selectedFile) {
      setError("Choose a PDF, TXT or Markdown document to import.");
      setErrorCode("VALIDATION_ERROR");
      setLastAttempt(null);
      return;
    }
    const lowerName = selectedFile.name.toLowerCase();
    if (!ALLOWED_DOCUMENT_EXTENSIONS.some((extension) => lowerName.endsWith(extension))) {
      setError("Only PDF, TXT and Markdown documents can be imported.");
      setErrorCode("UNSUPPORTED_SOURCE");
      setLastAttempt(null);
      return;
    }
    clearError();
    setIsImporting(true);
    setLastAttempt("file");
    try {
      const result = await importFile(workspaceId, selectedFile);
      await onImported?.(result);
      onClose();
    } catch (err) {
      setError(errorMessageFor(err));
      setErrorCode(err instanceof ApiError ? err.code ?? null : null);
    } finally {
      setIsImporting(false);
    }
  };

  const submit = async () => {
    if (isImporting) return;
    if (mode === "url") {
      await runUrlImport();
    } else {
      await runFileImport();
    }
  };

  const retry = async () => {
    if (isImporting) return;
    if (lastAttempt === "file") {
      await runFileImport();
    } else if (lastAttempt === "url") {
      await runUrlImport();
    }
  };

  const handleFileSelected = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    setSelectedFile(file);
    clearError();
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} size="lg" ariaLabel="Import source">
      <ModalHeader
        title="Import source"
        description="Seed a provenance-tagged graph draft from a URL or document"
        icon={<FilePlus className="size-4" />}
        onClose={onClose}
      />
      <ModalBody className="space-y-4">
        <SegmentedTabs
          ariaLabel="Import source type"
          size="sm"
          value={mode}
          onChange={(next) => {
            setMode(next as ImportMode);
            clearError();
          }}
          items={[
            { id: "url", label: "URL", icon: Link2 },
            { id: "file", label: "Document", icon: Upload },
          ]}
        />

        {mode === "url" ? (
          <div className="space-y-2">
            <label className="block text-sm font-medium text-foreground" htmlFor="import-source-url">
              Source URL
            </label>
            <Input
              id="import-source-url"
              aria-label="Source URL"
              type="url"
              inputMode="url"
              placeholder="https://www.youtube.com/watch?v=... or https://example.com/article"
              value={sourceUrl}
              onChange={(event) => {
                setSourceUrl(event.target.value);
                clearError();
              }}
              disabled={isImporting}
              invalid={Boolean(error) && !lastAttempt}
              autoComplete="off"
            />
            <div className="flex flex-wrap items-center gap-2 text-xs text-foreground-muted">
              <span>Supports YouTube, article and GitHub README URLs.</span>
              {detectedKind && <Badge variant="secondary">Detected: {detectedKind}</Badge>}
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            <p className="text-sm text-foreground-muted">
              Upload a PDF, TXT or Markdown document (up to 20MB).
            </p>
            <input
              ref={fileInputRef}
              type="file"
              aria-label="Choose document file"
              accept=".pdf,.txt,.md,.markdown,application/pdf,text/plain,text/markdown"
              className="hidden"
              onChange={handleFileSelected}
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => fileInputRef.current?.click()}
                disabled={isImporting}
              >
                <Upload />
                Choose file
              </Button>
              {selectedFile ? (
                <span className="text-xs text-foreground-muted">
                  {selectedFile.name} ({formatBytes(selectedFile.size)})
                </span>
              ) : (
                <span className="text-xs text-foreground-muted">No file selected</span>
              )}
            </div>
          </div>
        )}

        {isImporting && (
          <div role="status" className="flex items-center gap-2 rounded-lg border border-border bg-background-secondary px-3 py-2 text-xs text-foreground-muted">
            <Loader2 className="size-3.5 animate-spin motion-reduce:animate-none" />
            <span>Importing source and extracting concepts…</span>
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
          >
            <span className="flex items-center gap-1.5">
              <AlertCircle className="size-3.5 shrink-0" />
              <span>
                {error}
                {errorCode ? ` (${errorCode})` : ""}
              </span>
            </span>
            {lastAttempt && (
              <Button
                type="button"
                variant="outline"
                size="xs"
                onClick={() => void retry()}
                disabled={isImporting}
              >
                <RefreshCw />
                Retry
              </Button>
            )}
          </div>
        )}
      </ModalBody>
      <ModalFooter>
        <Button type="button" variant="ghost" onClick={onClose} disabled={isImporting}>
          Cancel
        </Button>
        <Button
          type="button"
          variant="default"
          onClick={() => void submit()}
          loading={isImporting}
          loadingLabel="Importing source"
          disabled={isImporting}
        >
          <FilePlus />
          Import
        </Button>
      </ModalFooter>
    </Modal>
  );
}
