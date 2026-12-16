import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PublishRoadmapDialog } from "../PublishRoadmapDialog";
import { RoadmapWorkspace } from "../RoadmapWorkspace";
import { curriculumFixture } from "./fixtures";
import {
  getPublicationState,
  publishRoadmap,
  unpublishRoadmap,
  type RoadmapPublicationState,
} from "@/lib/publicationApi";

vi.mock("@/lib/publicationApi", () => ({
  getPublicationState: vi.fn(),
  publishRoadmap: vi.fn(),
  unpublishRoadmap: vi.fn(),
}));
vi.mock("@/lib/roadmapApi", () => ({
  listRoadmapJobs: vi.fn().mockResolvedValue([]),
}));
vi.mock("../RoadmapCanvas", () => ({
  RoadmapCanvas: () => <div>Curriculum canvas</div>,
}));

const unpublished: RoadmapPublicationState = {
  published: false,
  templateId: null,
  slug: null,
  snapshotVersion: null,
  authorLabel: null,
  title: null,
  summary: null,
  category: null,
  level: null,
  tags: [],
  topicCount: null,
  publishedAt: null,
  unpublishedAt: null,
};

const published: RoadmapPublicationState = {
  published: true,
  templateId: "my-drawing",
  slug: "my-drawing",
  snapshotVersion: "rev-123",
  authorLabel: "Ada Lovelace",
  title: "Drawing",
  summary: "A hands-on drawing roadmap.",
  category: "visual-arts",
  level: "beginner",
  tags: ["drawing", "practice"],
  topicCount: 3,
  publishedAt: "2026-12-15T10:00:00Z",
  unpublishedAt: null,
};

describe("PublishRoadmapDialog", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("requires explicit confirmation and publishes the owner's metadata to the gallery", async () => {
    const user = userEvent.setup();
    vi.mocked(getPublicationState).mockResolvedValue(unpublished);
    vi.mocked(publishRoadmap).mockResolvedValue(published);
    const onClose = vi.fn();

    render(
      <PublishRoadmapDialog workspaceId="ws-1" title="Drawing" onClose={onClose} />,
    );

    expect(
      await screen.findByRole("heading", { name: "What becomes public" }),
    ).toBeVisible();
    const publishButton = screen.getByRole("button", { name: "Publish to gallery" });
    expect(publishButton).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Public slug"), {
      target: { value: "my-drawing" },
    });
    fireEvent.change(screen.getByLabelText("Category"), {
      target: { value: "visual-arts" },
    });
    fireEvent.change(screen.getByLabelText("Public summary"), {
      target: { value: "A hands-on drawing roadmap." },
    });
    fireEvent.change(screen.getByLabelText("Tags"), {
      target: { value: "drawing, practice" },
    });
    expect(publishButton).toBeDisabled();

    await user.click(
      screen.getByRole("switch", { name: "Confirm what becomes public" }),
    );
    expect(publishButton).toBeEnabled();
    await user.click(publishButton);

    await waitFor(() =>
      expect(publishRoadmap).toHaveBeenCalledWith("ws-1", {
        slug: "my-drawing",
        category: "visual-arts",
        level: "beginner",
        summary: "A hands-on drawing roadmap.",
        tags: ["drawing", "practice"],
      }),
    );
    expect(await screen.findByText("Published")).toBeVisible();
    expect(screen.getByTestId("publication-slug-value")).toHaveTextContent("my-drawing");
    expect(screen.getByText("Ada Lovelace")).toBeVisible();
    expect(screen.getByRole("link", { name: "View public page" })).toHaveAttribute(
      "href",
      "/learn/my-drawing",
    );
  });

  it("shows the published status and unpublishes after confirmation", async () => {
    const user = userEvent.setup();
    vi.mocked(getPublicationState).mockResolvedValue(published);
    vi.mocked(unpublishRoadmap).mockResolvedValue(unpublished);

    render(
      <PublishRoadmapDialog workspaceId="ws-1" title="Drawing" onClose={vi.fn()} />,
    );

    expect(await screen.findByTestId("publication-published-state")).toBeVisible();
    expect(screen.getByText("Ada Lovelace")).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: "Unpublish from gallery" }),
    );
    expect(await screen.findByText("Remove from public gallery?")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Remove listing" }));

    await waitFor(() => expect(unpublishRoadmap).toHaveBeenCalledWith("ws-1"));
    expect(
      await screen.findByRole("heading", { name: "What becomes public" }),
    ).toBeVisible();
  });

  it("recovers from a publication load failure with retry", async () => {
    vi.mocked(getPublicationState)
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(unpublished);
    render(
      <PublishRoadmapDialog workspaceId="ws-1" title="Drawing" onClose={vi.fn()} />,
    );
    const error = await screen.findByTestId("publication-load-error");
    expect(error).toHaveTextContent(/couldn't load the gallery status/i);
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(
      await screen.findByRole("heading", { name: "What becomes public" }),
    ).toBeVisible();
    expect(getPublicationState).toHaveBeenCalledTimes(2);
  });

  it("shows the publish action only to the workspace owner", async () => {
    const user = userEvent.setup();
    vi.mocked(getPublicationState).mockResolvedValue(unpublished);
    const view = { ...curriculumFixture(), isOwner: true };
    const { unmount } = render(
      <RoadmapWorkspace view={view} mode="page" onSaved={vi.fn()} />,
    );
    await user.click(screen.getByRole("button", { name: "Roadmap actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Publish to gallery" }));
    expect(await screen.findByText("Publish to public gallery")).toBeVisible();
    unmount();

    render(
      <RoadmapWorkspace
        view={{ ...curriculumFixture(), isOwner: false }}
        mode="page"
        onSaved={vi.fn()}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Roadmap actions" }));
    expect(
      screen.queryByRole("menuitem", { name: "Publish to gallery" }),
    ).not.toBeInTheDocument();
  });
});
