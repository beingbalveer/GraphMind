/**
 * /w/{workspaceId}/mobile-review — Simplified mobile-first review queue.
 *
 * Rendered outside ChatContainer by the workspace layout so no graph canvas or
 * contextual rail is mounted, while the /w auth middleware remains in force.
 */
import { MobileReviewView } from "@/components/reviews/MobileReviewView";

export default async function MobileReviewPage({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = await params;
  return <MobileReviewView workspaceId={workspaceId} />;
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = await params;
  return {
    title: "Mobile Review — GraphMind",
    description: `Review due flashcards for workspace ${workspaceId} on your phone`,
  };
}
