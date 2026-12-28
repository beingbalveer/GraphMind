/**
 * /w/{workspaceId}/review — Daily FSRS spaced-repetition review queue.
 *
 * Rendered within the persistent WorkspaceShell by parent layout.tsx.
 * This page returns null to satisfy the Next.js App Router without re-mounting.
 */
export default function WorkspaceReviewPage() {
  return null;
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = await params;
  return {
    title: "Review Today — GraphMind",
    description: `Review due flashcards scheduled with FSRS in workspace ${workspaceId}`,
  };
}
