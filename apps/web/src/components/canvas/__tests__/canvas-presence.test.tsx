import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PresenceLayer } from "../PresenceLayer";
import { CanvasNodeAvatars } from "../CanvasSurface";

const peers = [
  {
    connectionId: "cn_a",
    userId: "u_a",
    displayName: "Alice",
    role: "owner",
    cursor: { x: 100, y: 50 },
    typing: true,
    focusNodeId: "segment:r",
  },
  {
    connectionId: "cn_b",
    userId: "u_b",
    displayName: "Bob",
    role: "editor",
    cursor: null,
    typing: false,
    focusNodeId: null,
  },
];

describe("canvas presence UI", () => {
  it("renders remote cursors with labels and typing indicators", () => {
    render(<PresenceLayer peers={peers} viewport={{ x: 10, y: 20, zoom: 2 }} />);
    expect(screen.getByLabelText("Collaborator presence")).toBeInTheDocument();
    expect(screen.getByLabelText("Alice's cursor")).toBeInTheDocument();
    expect(screen.getByText("Alice is typing…")).toBeInTheDocument();
    expect(screen.getByText("Alice")).toBeInTheDocument();
    const cursor = screen.getByLabelText("Alice's cursor");
    expect(cursor).toHaveStyle({ transform: "translate(210px, 120px)" });
  });

  it("renders compact inline typing and peer badges", () => {
    render(<PresenceLayer peers={peers} variant="inline" />);
    expect(screen.getByText("Alice is typing…")).toBeInTheDocument();
    expect(screen.getByLabelText("Alice is online and typing")).toBeInTheDocument();
    expect(screen.getByLabelText("Bob is online")).toBeInTheDocument();
  });

  it("renders avatar badges for peers focused on a canvas node", () => {
    render(<CanvasNodeAvatars peers={[peers[0]]} />);
    expect(screen.getByLabelText("Alice is focused on this node")).toHaveTextContent("AL");
  });

  it("is hidden when there are no collaborators", () => {
    const { container } = render(<PresenceLayer peers={[]} />);
    expect(container).toBeEmptyDOMElement();
    const { container: inline } = render(<PresenceLayer peers={[]} variant="inline" />);
    expect(inline).toBeEmptyDOMElement();
    const { container: avatars } = render(<CanvasNodeAvatars peers={[]} />);
    expect(avatars).toBeEmptyDOMElement();
  });
});
