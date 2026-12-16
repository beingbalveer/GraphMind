/**
 * /w/{workspaceId}/stats — Learning dashboard and streak consistency view.
 *
 * Rendered within the persistent WorkspaceShell by parent layout.tsx.
 */
export default function LearningStatsRoutePage() {
  return null;
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ workspaceId: string }>;
}) {
  const { workspaceId } = await params;
  return {
    title: "Learning Stats — GraphMind",
    description: `Daily learning session, weekly consistency, and streak progress for workspace ${workspaceId}`,
  };
}
