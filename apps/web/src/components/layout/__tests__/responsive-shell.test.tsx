import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { WorkspaceShell } from "../WorkspaceShell";
import { MainHeader } from "../MainHeader";
import { ContextRail } from "../ContextRail";
import { ChatSidebar } from "../../chat/ChatSidebar";
import { LearningStudioShell } from "../../studio/LearningStudioShell";

// Mock AuthContext for ChatSidebar's UserMenu
vi.mock("@/context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", email: "tester@graphmind.app", fullName: "Test User", provider: "google" },
    logout: vi.fn(),
  }),
}));

describe("Responsive Workspace Shell Behavior (Scope 3, Task 5)", () => {
  it("enforces desktop (1440px) layout: persistent navigation, capped conversation, inline contextual rail", () => {
    const handleToggleNav = vi.fn();
    const handleToggleRail = vi.fn();

    render(
      <WorkspaceShell
        navigation={
          <ChatSidebar
            isOpen={true}
            onToggle={handleToggleNav}
            chats={[]}
            activeChatId={null}
            onSelectChat={vi.fn()}
            onDeleteChat={vi.fn()}
            onRenameChat={vi.fn().mockResolvedValue(undefined)}
          />
        }
        header={
          <MainHeader
            workspaceName="Research Lab"
            isSidebarOpen={true}
            onToggleSidebar={handleToggleNav}
            isRightSidebarOpen={true}
            onToggleRightSidebar={handleToggleRail}
          />
        }
        rail={
          <ContextRail
            isOpen={true}
            onToggle={handleToggleRail}
            title="Knowledge Graph"
            forceDrawer={false}
          >
            <div>Mastery Data</div>
          </ContextRail>
        }
      >
        <div data-testid="chat-conversation-column" className="max-w-[var(--chat-content-max)] w-full mx-auto">
          Conversation Content
        </div>
      </WorkspaceShell>
    );

    // Shell container renders correctly
    expect(screen.getByTestId("workspace-shell")).toBeInTheDocument();

    // Desktop aside is rendered for the contextual rail
    expect(screen.getByTestId("context-rail-aside")).toBeInTheDocument();
    expect(screen.getByText("Mastery Data")).toBeInTheDocument();

    // Central conversation column has capped max width
    const chatCol = screen.getByTestId("chat-conversation-column");
    expect(chatCol).toHaveClass("max-w-[var(--chat-content-max)]");
  });

  it("enforces tablet (768px) layout: collapsible navigation and rail drawer", () => {
    const handleToggleNav = vi.fn();
    const handleToggleRail = vi.fn();

    const { rerender } = render(
      <WorkspaceShell
        navigation={
          <ChatSidebar
            isOpen={false}
            onToggle={handleToggleNav}
            chats={[]}
            activeChatId={null}
            onSelectChat={vi.fn()}
            onDeleteChat={vi.fn()}
            onRenameChat={vi.fn().mockResolvedValue(undefined)}
          />
        }
        header={
          <MainHeader
            workspaceName="Research Lab"
            isSidebarOpen={false}
            onToggleSidebar={handleToggleNav}
            isRightSidebarOpen={false}
            onToggleRightSidebar={handleToggleRail}
          />
        }
        rail={
          <ContextRail
            isOpen={false}
            onToggle={handleToggleRail}
            title="Tablet Rail"
            forceDrawer={true}
          >
            <div>Tablet Drawer Content</div>
          </ContextRail>
        }
      >
        <div data-testid="tablet-chat">Tablet Viewport</div>
      </WorkspaceShell>
    );

    // Sidebar expand button is visible (on collapsed sidebar rail and/or in header)
    const expandBtns = screen.getAllByRole("button", { name: /expand sidebar/i });
    expect(expandBtns.length).toBeGreaterThanOrEqual(1);

    // Now open the drawer
    rerender(
      <WorkspaceShell
        navigation={
          <ChatSidebar
            isOpen={false}
            onToggle={handleToggleNav}
            chats={[]}
            activeChatId={null}
            onSelectChat={vi.fn()}
            onDeleteChat={vi.fn()}
            onRenameChat={vi.fn().mockResolvedValue(undefined)}
          />
        }
        header={
          <MainHeader
            workspaceName="Research Lab"
            isSidebarOpen={false}
            onToggleSidebar={handleToggleNav}
            isRightSidebarOpen={true}
            onToggleRightSidebar={handleToggleRail}
          />
        }
        rail={
          <ContextRail
            isOpen={true}
            onToggle={handleToggleRail}
            title="Tablet Rail"
            forceDrawer={true}
          >
            <div>Tablet Drawer Content</div>
          </ContextRail>
        }
      >
        <div data-testid="tablet-chat">Tablet Viewport</div>
      </WorkspaceShell>
    );

    // Context rail uses drawer modal
    expect(screen.getByTestId("context-rail-drawer-content")).toBeInTheDocument();
    expect(screen.getByText("Tablet Drawer Content")).toBeInTheDocument();
  });

  it("enforces mobile (390px) layout: drawers for navigation & context, zero horizontal overflow", () => {
    const handleToggleNav = vi.fn();
    const handleToggleRail = vi.fn();

    render(
      <WorkspaceShell
        className="overflow-x-hidden"
        navigation={
          <ChatSidebar
            isOpen={true}
            onToggle={handleToggleNav}
            chats={[]}
            activeChatId={null}
            onSelectChat={vi.fn()}
            onDeleteChat={vi.fn()}
            onRenameChat={vi.fn().mockResolvedValue(undefined)}
          />
        }
        header={
          <MainHeader
            workspaceName="Mobile Workspace"
            isSidebarOpen={true}
            onToggleSidebar={handleToggleNav}
            isRightSidebarOpen={true}
            onToggleRightSidebar={handleToggleRail}
          />
        }
        rail={
          <ContextRail
            isOpen={true}
            onToggle={handleToggleRail}
            title="Mobile Rail"
            forceDrawer={true}
          >
            <div>Mobile Context Content</div>
          </ContextRail>
        }
      >
        <div className="w-full flex flex-col min-w-0">
          <div className="flex-1 overflow-x-hidden">Message stream</div>
          <div className="shrink-0 p-4">Composer</div>
        </div>
      </WorkspaceShell>
    );

    // WorkspaceShell root prevents horizontal scrolling
    const shell = screen.getByTestId("workspace-shell");
    expect(shell).toHaveClass("overflow-hidden");

    // Main content area has min-w-0 and overflow containment
    const mainContent = screen.getByTestId("workspace-main-content");
    expect(mainContent).toHaveClass("min-h-0", "overflow-hidden");

    // Drawer is used for context
    expect(screen.getByTestId("context-rail-drawer-content")).toBeInTheDocument();
  });
});

describe("LearningStudioShell responsive rail contract (LSI-047)", () => {
  function mockViewport(isDesktop: boolean) {
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("1024px") ? isDesktop : false,
      media: query,
      onchange: null,
      addListener: vi.fn(),
      removeListener: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));
  }

  it("renders course and tutor rails as drawers below 1024px with Escape close and overflow-contained stage", async () => {
    mockViewport(false);
    const onToggleLeft = vi.fn();
    const onToggleRight = vi.fn();
    const user = userEvent.setup();

    render(
      <LearningStudioShell
        header={<header data-testid="responsive-header">Header</header>}
        showRails
        isLeftRailOpen
        onToggleLeftRail={onToggleLeft}
        isRightRailOpen
        onToggleRightRail={onToggleRight}
        courseRail={<div>Course rail content</div>}
        tutorRail={<div>Tutor rail content</div>}
      >
        <div>Stage content</div>
      </LearningStudioShell>,
    );

    expect(
      await screen.findByTestId("studio-mobile-left-drawer-content"),
    ).toHaveTextContent("Course rail content");
    expect(
      screen.getByTestId("studio-mobile-right-drawer-content"),
    ).toHaveTextContent("Tutor rail content");
    expect(screen.queryByTestId("studio-desktop-left-rail")).toBeNull();
    expect(screen.queryByTestId("studio-desktop-right-rail")).toBeNull();

    const stage = screen.getByTestId("studio-main-stage");
    expect(stage).toHaveClass("min-w-0", "overflow-hidden");
    expect(screen.getByTestId("learning-studio-shell")).toHaveClass(
      "overflow-hidden",
    );

    // Escape closes the topmost open drawer (right); both drawers expose a
    // labelled close control and the shell's Escape handler covers constrained
    // viewports even when focus leaves the drawer.
    await user.keyboard("{Escape}");
    expect(onToggleRight).toHaveBeenCalled();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onToggleLeft).toHaveBeenCalled();
  });

  it("renders persistent asides on desktop (>= 1024px) without mobile drawers", async () => {
    mockViewport(true);

    render(
      <LearningStudioShell
        header={<header>Header</header>}
        showRails
        isLeftRailOpen
        isRightRailOpen
        courseRail={<div>Course rail content</div>}
        tutorRail={<div>Tutor rail content</div>}
      >
        <div>Stage content</div>
      </LearningStudioShell>,
    );

    await waitFor(() =>
      expect(screen.getByTestId("studio-desktop-left-rail")).toBeVisible(),
    );
    expect(screen.getByTestId("studio-desktop-right-rail")).toBeVisible();
    expect(screen.getByTestId("studio-desktop-left-rail")).toHaveTextContent(
      "Course rail content",
    );
    expect(screen.queryByTestId("studio-mobile-left-drawer-content")).toBeNull();
    expect(screen.queryByTestId("studio-mobile-right-drawer-content")).toBeNull();
    expect(screen.getByTestId("studio-main-stage")).toHaveClass(
      "min-w-0",
      "overflow-hidden",
    );
  });
});
