"use client";

import * as React from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { InlineFeedback } from "@/components/ui/feedback";
import { IconButton } from "@/components/ui/icon-button";
import { SegmentedTabs } from "@/components/ui/segmented-tabs";
import { Surface } from "@/components/ui/surface";
import { Textarea } from "@/components/ui/textarea";
import {
  ANNOTATION_TYPE_OPTIONS,
  type AnnotationType,
  type CreateAnnotationInput,
  type NodeAnnotation,
  type UpdateAnnotationInput,
} from "@/lib/annotationApi";
import { cn } from "@/lib/utils";
import { ANNOTATION_TYPE_META } from "./AnnotationIndicator";

const TYPE_BADGE_VARIANT: Record<
  AnnotationType,
  "secondary" | "info" | "warning" | "success"
> = {
  note: "secondary",
  insight: "info",
  confusion: "warning",
  mastery: "success",
};

const CONTENT_REQUIRED_TYPES: AnnotationType[] = ["note", "insight"];

export interface NodeAnnotationsProps {
  nodeId: string;
  annotations: NodeAnnotation[];
  onCreate?: (input: CreateAnnotationInput) => Promise<void> | void;
  onUpdate?: (
    annotationId: string,
    input: UpdateAnnotationInput
  ) => Promise<void> | void;
  onDelete?: (annotationId: string) => Promise<void> | void;
  canEdit?: boolean;
  className?: string;
}

export function NodeAnnotations({
  nodeId,
  annotations,
  onCreate,
  onUpdate,
  onDelete,
  canEdit = true,
  className,
}: NodeAnnotationsProps) {
  const [selectedType, setSelectedType] =
    React.useState<AnnotationType>("note");
  const [content, setContent] = React.useState("");
  const [editingId, setEditingId] = React.useState<string | null>(null);
  const [editType, setEditType] = React.useState<AnnotationType>("note");
  const [editContent, setEditContent] = React.useState("");
  const [pendingDeleteId, setPendingDeleteId] = React.useState<string | null>(
    null
  );
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => {
    setEditingId(null);
    setPendingDeleteId(null);
    setError(null);
  }, [nodeId]);

  const requireContent = (type: AnnotationType) =>
    CONTENT_REQUIRED_TYPES.includes(type);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onCreate || isSubmitting) return;
    if (requireContent(selectedType) && !content.trim()) {
      setError("Add some text for a note or insight.");
      return;
    }
    setIsSubmitting(true);
    setError(null);
    try {
      await onCreate({ type: selectedType, content: content.trim() });
      setContent("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not save annotation."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const startEdit = (annotation: NodeAnnotation) => {
    setEditingId(annotation.id);
    setEditType(annotation.type);
    setEditContent(annotation.content);
    setError(null);
  };

  const handleUpdate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!editingId || !onUpdate || isSubmitting) return;
    if (requireContent(editType) && !editContent.trim()) {
      setError("Add some text for a note or insight.");
      return;
    }
    setIsSubmitting(true);
    setError(null);
    try {
      await onUpdate(editingId, {
        type: editType,
        content: editContent.trim(),
      });
      setEditingId(null);
      setEditContent("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not update annotation."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!pendingDeleteId || !onDelete) return;
    try {
      await onDelete(pendingDeleteId);
      setPendingDeleteId(null);
      if (editingId === pendingDeleteId) {
        setEditingId(null);
        setEditContent("");
      }
    } catch (err) {
      setPendingDeleteId(null);
      setError(
        err instanceof Error ? err.message : "Could not delete annotation."
      );
    }
  };

  const typePickerValue = editingId ? editType : selectedType;
  const handleTypeChange = (next: AnnotationType) => {
    if (editingId) setEditType(next);
    else setSelectedType(next);
  };
  const formContent = editingId ? editContent : content;
  const handleContentChange = (value: string) => {
    if (editingId) setEditContent(value);
    else setContent(value);
  };

  const showForm = Boolean(editingId ? onUpdate : onCreate) && canEdit;

  return (
    <Surface
      variant="base"
      radius="widget"
      role="region"
      aria-label="Node annotations"
      className={cn(
        "space-y-2.5 border border-border-subtle bg-background-secondary p-3",
        className
      )}
    >
      {annotations.length > 0 ? (
        <ul className="space-y-2" aria-label="Saved annotations">
          {annotations.map((annotation) => {
            const meta = ANNOTATION_TYPE_META[annotation.type];
            const Icon = meta.Icon;
            return (
              <li
                key={annotation.id}
                className="rounded-lg border border-border-subtle bg-surface p-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 items-start gap-2">
                    <Badge
                      variant={TYPE_BADGE_VARIANT[annotation.type]}
                      className="shrink-0 gap-1"
                    >
                      <Icon aria-hidden className="size-3" />
                      {meta.label}
                    </Badge>
                    {annotation.content ? (
                      <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-foreground">
                        {annotation.content}
                      </p>
                    ) : (
                      <p className="text-xs italic text-foreground-muted">
                        No details added.
                      </p>
                    )}
                  </div>
                  {(onUpdate || onDelete) && canEdit ? (
                    <div className="flex shrink-0 items-center gap-0.5">
                      {onUpdate ? (
                        <IconButton
                          variant="ghost"
                          label={`Edit ${meta.label.toLowerCase()} annotation`}
                          title="Edit annotation"
                          onClick={() => startEdit(annotation)}
                          className="text-foreground-subtle hover:text-foreground shadow-none"
                        >
                          <Pencil aria-hidden className="size-3" />
                        </IconButton>
                      ) : null}
                      {onDelete ? (
                        <IconButton
                          variant="ghost"
                          label={`Delete ${meta.label.toLowerCase()} annotation`}
                          title="Delete annotation"
                          onClick={() => setPendingDeleteId(annotation.id)}
                          className="text-foreground-subtle hover:text-destructive shadow-none"
                        >
                          <Trash2 aria-hidden className="size-3" />
                        </IconButton>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="text-xs text-foreground-muted">
          No personal annotations yet.
        </p>
      )}

      {error ? (
        <InlineFeedback tone="destructive" title="Annotation error">
          {error}
        </InlineFeedback>
      ) : null}

      {showForm ? (
        <form
          onSubmit={editingId ? handleUpdate : handleCreate}
          className="space-y-2 border-t border-border-subtle pt-2.5"
        >
          <SegmentedTabs<AnnotationType>
            items={ANNOTATION_TYPE_OPTIONS}
            value={typePickerValue}
            onChange={handleTypeChange}
            size="sm"
            ariaLabel="Annotation type"
            className="w-full overflow-x-auto"
          />
          <Textarea
            value={formContent}
            onChange={(event) => handleContentChange(event.target.value)}
            aria-label="Annotation content"
            placeholder={
              requireContent(typePickerValue)
                ? "Write in your own words…"
                : "Add optional details (e.g. what is still unclear or what you can explain)…"
            }
            rows={2}
            maxLength={4000}
            className="min-h-16 text-sm"
          />
          <div className="flex items-center justify-end gap-1.5">
            {editingId ? (
              <Button
                type="button"
                variant="outline"
                size="xs"
                onClick={() => {
                  setEditingId(null);
                  setEditContent("");
                  setError(null);
                }}
              >
                Cancel
              </Button>
            ) : null}
            <Button
              type="submit"
              size="xs"
              loading={isSubmitting}
              loadingLabel="Saving annotation"
            >
              {editingId ? (
                "Save changes"
              ) : (
                <>
                  <Plus aria-hidden className="size-3" />
                  Add annotation
                </>
              )}
            </Button>
          </div>
        </form>
      ) : null}

      <ConfirmDialog
        isOpen={Boolean(pendingDeleteId)}
        onClose={() => setPendingDeleteId(null)}
        onConfirm={handleConfirmDelete}
        title="Delete annotation?"
        description="This personal annotation will be permanently removed."
        confirmText="Delete annotation"
      />
    </Surface>
  );
}
