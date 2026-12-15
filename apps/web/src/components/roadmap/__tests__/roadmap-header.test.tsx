import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { buildCanvasUrl, buildWorkspaceUrl } from "@/lib/urls";
import { curriculumFixture } from "./fixtures";
import { RoadmapHeader } from "../RoadmapHeader";

const { push, replace } = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace }),
}));

describe("RoadmapHeader view toggle", () => {
  beforeEach(() => {
    push.mockClear();
    replace.mockClear();
  });

  it("uses a compact icon toggle to switch between roadmap and canvas", () => {
    const view = {
      ...curriculumFixture(),
      workspaceId: "workspace-test",
      canvasAnchorChatId: "anchor-test",
    };
    const { rerender } = render(<RoadmapHeader view={view} mode="page" />);

    expect(screen.getByText("Roadmap")).toBeVisible();
    const canvasButton = screen.getByRole("button", { name: "Switch to canvas" });
    fireEvent.click(canvasButton);
    expect(push).toHaveBeenLastCalledWith(
      buildCanvasUrl("workspace-test", "anchor-test"),
    );

    rerender(<RoadmapHeader view={view} mode="canvas" />);
    const roadmapButton = screen.getByRole("button", { name: "Switch to roadmap" });
    expect(roadmapButton).toHaveClass("bg-surface-hover");
    fireEvent.click(roadmapButton);
    expect(push).toHaveBeenLastCalledWith(buildWorkspaceUrl("workspace-test"));
    expect(replace).not.toHaveBeenCalled();
  });

  it("uses back/forward-safe canonical route pushes for keyboard List⇄Canvas switching", async () => {
    const user = userEvent.setup();
    const view = {
      ...curriculumFixture(),
      workspaceId: "workspace-test",
      canvasAnchorChatId: "anchor-test",
    };
    const { rerender } = render(<RoadmapHeader view={view} mode="page" />);

    const canvasButton = screen.getByRole("button", { name: "Switch to canvas" });
    canvasButton.focus();
    await user.keyboard("{Enter}");
    expect(push).toHaveBeenLastCalledWith(
      buildCanvasUrl("workspace-test", "anchor-test"),
    );
    expect(replace).not.toHaveBeenCalled();

    // Route-driven browser back/forward state: canvas view rerenders with mode="canvas".
    rerender(<RoadmapHeader view={view} mode="canvas" />);
    const roadmapButton = screen.getByRole("button", { name: "Switch to roadmap" });
    roadmapButton.focus();
    await user.keyboard(" ");
    expect(push).toHaveBeenLastCalledWith(buildWorkspaceUrl("workspace-test"));
    expect(replace).not.toHaveBeenCalled();
    expect(buildCanvasUrl("workspace-test", "anchor-test")).toBe(
      "/w/workspace-test/chat/anchor-test/canvas",
    );
    expect(buildWorkspaceUrl("workspace-test")).not.toMatch(/[?&](?:workspaceId|chatId)=/);
  });
});
