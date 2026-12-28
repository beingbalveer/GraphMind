"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, CheckCircle2, Globe2, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { Modal, ModalBody, ModalFooter, ModalHeader } from "@/components/ui/modal";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { useWorkspacePublication } from "@/hooks/useWorkspacePublication";
import type { PublicRoadmapLevel } from "@/lib/publicCatalogApi";
import { buildPublicRoadmapUrl } from "@/lib/urls";

export interface PublishRoadmapDialogProps {
  workspaceId: string;
  title: string;
  onClose: () => void;
}

function suggestedSlug(title: string): string {
  const slug = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);
  return slug || "my-roadmap";
}

/** Owner-only, explicit opt-in public gallery publishing and unpublishing (§8.1). */
export function PublishRoadmapDialog({
  workspaceId,
  title,
  onClose,
}: PublishRoadmapDialogProps) {
  const publication = useWorkspacePublication(workspaceId);
  const [slug, setSlug] = useState(() => suggestedSlug(title));
  const [category, setCategory] = useState("general");
  const [level, setLevel] = useState<PublicRoadmapLevel>("beginner");
  const [summary, setSummary] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [confirmUnpublish, setConfirmUnpublish] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const current = publication.publication;
  useEffect(() => {
    if (!current) return;
    setSlug(current.slug ?? current.templateId ?? suggestedSlug(title));
    setCategory(current.category ?? "general");
    setLevel(current.level ?? "beginner");
    setSummary(current.summary ?? "");
    setTagsText((current.tags ?? []).join(", "));
  }, [current, title]);

  const isPublished = current?.published === true;
  const tags = tagsText
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean)
    .slice(0, 20);
  const canPublish = Boolean(slug.trim() && category.trim() && confirmed);

  const handlePublish = async () => {
    setFeedback(null);
    const result = await publication.publish({
      slug: slug.trim(),
      category: category.trim(),
      level,
      summary: summary.trim() || null,
      tags,
    });
    if (result) setFeedback("Published to the public gallery.");
  };

  const handleUnpublish = async () => {
    setFeedback(null);
    const result = await publication.unpublish();
    if (result) {
      setConfirmed(false);
      setFeedback("Removed from the public gallery.");
    }
  };

  const closeDialog = () => {
    if (publication.action === null) onClose();
  };

  return (
    <>
      <Modal
        isOpen
        onClose={closeDialog}
        size="lg"
        ariaLabel="Publish to public gallery"
      >
        <ModalHeader
          icon={<Globe2 className="size-4" />}
          title="Publish to public gallery"
          description="Share this roadmap on /learn as a public template others can read and fork."
          onClose={closeDialog}
        />
        <ModalBody className="space-y-5">
          {publication.isLoading ? (
            <p role="status" className="text-sm text-foreground-muted">
              Loading gallery status…
            </p>
          ) : publication.loadError ? (
            <div
              data-testid="publication-load-error"
              role="alert"
              className="flex items-start justify-between gap-4 rounded-xl border border-destructive/30 bg-destructive/10 p-4"
            >
              <div className="flex items-start gap-2">
                <AlertCircle className="mt-0.5 size-4 shrink-0 text-destructive" />
                <p className="text-sm text-destructive">{publication.loadError}</p>
              </div>
              <Button size="sm" variant="outline" onClick={publication.retry}>
                Retry
              </Button>
            </div>
          ) : isPublished && current?.slug ? (
            <div className="space-y-4">
              <div
                data-testid="publication-published-state"
                className="rounded-xl border border-border-subtle bg-surface p-4"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="success">Published</Badge>
                  {current.level && (
                    <Badge variant="secondary">{current.level}</Badge>
                  )}
                </div>
                <h3 className="mt-3 text-base font-medium text-foreground">
                  {current.title ?? title}
                </h3>
                <p className="mt-1 text-sm text-foreground-muted">
                  {current.summary ?? "No public summary provided."}
                </p>
                <dl className="mt-4 grid gap-2 text-xs text-foreground-muted sm:grid-cols-2">
                  <div>
                    <dt className="font-medium text-foreground">Public slug</dt>
                    <dd data-testid="publication-slug-value">{current.slug}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-foreground">Snapshot version</dt>
                    <dd>{current.snapshotVersion ?? "latest"}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-foreground">Author label</dt>
                    <dd>{current.authorLabel ?? "GraphMind learner"}</dd>
                  </div>
                  <div>
                    <dt className="font-medium text-foreground">Topic count</dt>
                    <dd>{current.topicCount ?? "—"}</dd>
                  </div>
                </dl>
                {current.tags.length > 0 && (
                  <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Public tags">
                    {current.tags.map((tag) => (
                      <li key={tag}>
                        <Badge variant="outline" className="text-2xs font-normal">
                          {tag}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="mt-4">
                  <Link
                    href={buildPublicRoadmapUrl(current.slug)}
                    className="inline-flex text-sm font-medium text-primary hover:underline"
                  >
                    View public page
                  </Link>
                </div>
              </div>
              <p className="flex items-start gap-2 text-xs text-foreground-muted">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" />
                Only the vetted public snapshot is readable. Private workspace
                names, ids, chats, progress, and account details stay private.
              </p>
            </div>
          ) : (
            <div className="space-y-5">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label
                    htmlFor="publication-slug"
                    className="text-sm font-medium text-foreground"
                  >
                    Public slug
                  </label>
                  <Input
                    id="publication-slug"
                    aria-label="Public slug"
                    value={slug}
                    maxLength={64}
                    onChange={(event) => setSlug(event.target.value)}
                  />
                  <p className="text-xs text-foreground-subtle">
                    Lowercase letters, digits, and hyphens. Used in /learn/&lt;slug&gt;.
                  </p>
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="publication-category"
                    className="text-sm font-medium text-foreground"
                  >
                    Category
                  </label>
                  <Input
                    id="publication-category"
                    aria-label="Category"
                    value={category}
                    maxLength={64}
                    onChange={(event) => setCategory(event.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="publication-level"
                    className="text-sm font-medium text-foreground"
                  >
                    Level
                  </label>
                  <Select
                    value={level}
                    onValueChange={(value) => setLevel(value as PublicRoadmapLevel)}
                  >
                    <SelectTrigger id="publication-level" aria-label="Level">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="beginner">Beginner</SelectItem>
                      <SelectItem value="intermediate">Intermediate</SelectItem>
                      <SelectItem value="advanced">Advanced</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="publication-tags"
                    className="text-sm font-medium text-foreground"
                  >
                    Tags
                  </label>
                  <Input
                    id="publication-tags"
                    aria-label="Tags"
                    value={tagsText}
                    placeholder="drawing, practice"
                    onChange={(event) => setTagsText(event.target.value)}
                  />
                  <p className="text-xs text-foreground-subtle">
                    Comma-separated, up to 20 tags.
                  </p>
                </div>
              </div>
              <div className="space-y-1.5">
                <label
                  htmlFor="publication-summary"
                  className="text-sm font-medium text-foreground"
                >
                  Public summary
                </label>
                <Textarea
                  id="publication-summary"
                  aria-label="Public summary"
                  value={summary}
                  maxLength={2000}
                  className="min-h-20"
                  onChange={(event) => setSummary(event.target.value)}
                />
              </div>
              <div className="rounded-xl border border-border-subtle bg-surface p-4">
                <h3 className="text-sm font-medium text-foreground">
                  What becomes public
                </h3>
                <ul className="mt-2 space-y-1.5 text-xs text-foreground-muted">
                  <li className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" />
                    Roadmap title, summary, category, level, tags, phases, topics,
                    lessons, exercises, and verified sources.
                  </li>
                  <li className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" />
                    An author label frozen from your display name (never your
                    email, user id, or workspace id).
                  </li>
                  <li className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" />
                    Anyone can read the frozen snapshot and fork a private copy;
                    your workspace stays private and unpublishing withdraws it.
                  </li>
                </ul>
                <div className="mt-4 flex items-center gap-3">
                  <Switch
                    aria-label="Confirm what becomes public"
                    checked={confirmed}
                    onCheckedChange={setConfirmed}
                  />
                  <span className="text-sm text-foreground">
                    I understand what becomes public on the gallery
                  </span>
                </div>
              </div>
            </div>
          )}

          {publication.actionError && (
            <p role="alert" className="text-sm text-destructive">
              {publication.actionError}
            </p>
          )}
          <p role="status" aria-live="polite" className="text-xs text-success">
            {feedback}
          </p>
        </ModalBody>
        <ModalFooter>
          <Button variant="outline" onClick={closeDialog}>
            Close
          </Button>
          {isPublished ? (
            <Button
              variant="destructive"
              loading={publication.action === "unpublish"}
              loadingLabel="Removing from gallery"
              onClick={() => setConfirmUnpublish(true)}
            >
              Unpublish from gallery
            </Button>
          ) : (
            <Button
              loading={publication.action === "publish"}
              loadingLabel="Publishing to gallery"
              disabled={!canPublish || publication.isLoading || Boolean(publication.loadError)}
              onClick={() => void handlePublish()}
            >
              Publish to gallery
            </Button>
          )}
        </ModalFooter>
      </Modal>
      <ConfirmDialog
        isOpen={confirmUnpublish}
        onClose={() => setConfirmUnpublish(false)}
        onConfirm={handleUnpublish}
        title="Remove from public gallery?"
        description="This immediately withdraws the public listing and its /learn page. Learners who already forked it keep their private copy and its provenance. You can publish again later."
        confirmText="Remove listing"
        variant="destructive"
        isLoading={publication.action === "unpublish"}
      />
    </>
  );
}
