import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatInput } from "@/components/chat/ChatInput";
import { useChatStream } from "@/hooks/useChatStream";

function streamResponse(content: string) {
  return new Response(
    `event: token\ndata: ${JSON.stringify({ content })}\n\nevent: done\ndata: [DONE]\n\n`,
    { status: 200 }
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  globalThis.localStorage?.clear();
});

describe("Socratic Dialogue Mode", () => {
  it("renders an accessible pressed toggle and reports changes", async () => {
    const user = userEvent.setup();
    const onSocraticModeChange = vi.fn();
    render(
      <ChatInput
        onSendMessage={vi.fn()}
        onStopStreaming={vi.fn()}
        isStreaming={false}
        socraticMode={false}
        onSocraticModeChange={onSocraticModeChange}
      />
    );

    const toggle = screen.getByRole("button", { name: "Socratic mode" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await user.click(toggle);
    expect(onSocraticModeChange).toHaveBeenCalledWith(true);
  });

  it("strips a /socratic prefix and sends the cleaned prompt with the mode flag", () => {
    const onSendMessage = vi.fn();
    const onSocraticModeChange = vi.fn();
    render(
      <ChatInput
        onSendMessage={onSendMessage}
        onStopStreaming={vi.fn()}
        isStreaming={false}
        onSocraticModeChange={onSocraticModeChange}
      />
    );

    const input = screen.getByRole("textbox");
    fireEvent.change(input, {
      target: { value: "/socratic Explain database indexes" },
    });
    fireEvent.submit(input.closest("form") as HTMLFormElement);

    expect(onSocraticModeChange).toHaveBeenCalledWith(true);
    expect(onSendMessage).toHaveBeenCalledWith(
      "Explain database indexes",
      [],
      null,
      { socraticMode: true }
    );
  });

  it("forwards the Socratic toggle and tutor style in the chat stream payload", async () => {
    const fetcher = vi.fn().mockResolvedValue(streamResponse("ok"));
    vi.stubGlobal("fetch", fetcher);
    const hook = renderHook(() => useChatStream());

    await act(async () => {
      await hook.result.current.sendMessage("Guide me", "mock", "model-x", {
        workspaceId: "ws-1",
        socraticMode: true,
        tutorStyle: "socratic",
      });
    });

    const payload = JSON.parse(fetcher.mock.calls[0][1].body);
    expect(payload).toMatchObject({
      prompt: "Guide me",
      socratic_mode: true,
      tutor_style: "socratic",
    });
  });

  it("writes the chosen Socratic mode into the first-message root metadata", async () => {
    const fetcher = vi.fn().mockResolvedValue(streamResponse("ok"));
    vi.stubGlobal("fetch", fetcher);
    const hook = renderHook(() => useChatStream());

    await act(async () => {
      await hook.result.current.sendMessage("Direct answer please", "mock", "model-x", {
        workspaceId: "ws-1",
        socraticMode: false,
        tutorStyle: "socratic",
      });
    });

    const payload = JSON.parse(fetcher.mock.calls[0][1].body);
    const rootNode = payload.tree.nodes[payload.tree.rootNodeId];
    expect(payload.socratic_mode).toBe(false);
    expect(rootNode.metadata.socraticMode).toBe(false);
  });
});
