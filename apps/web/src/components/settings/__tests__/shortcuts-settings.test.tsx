import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SettingsPage } from "../SettingsPage";
import type { LLMConfig } from "@/hooks/useModelConfig";
import { SHORTCUT_CATALOG } from "@/lib/shortcuts";

const config: LLMConfig = {
  provider: "gemini",
  model: "gemini-2.5-flash",
  temperature: 0.7,
  maxTokens: 4096,
  systemPrompt: "",
  geminiApiKey: "",
  openaiApiKey: "",
  anthropicApiKey: "",
  deepseekApiKey: "",
  ollamaBaseUrl: "http://localhost:11434",
};

describe("Settings shortcuts tab", () => {
  it("renders the real shared shortcut catalog including navigation and learning actions", () => {
    render(
      <SettingsPage
        config={config}
        onSaveConfig={vi.fn()}
        onResetDefaults={vi.fn()}
        onNavigateBack={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Shortcuts" }));

    for (const shortcut of SHORTCUT_CATALOG) {
      expect(screen.getByText(shortcut.label)).toBeInTheDocument();
      expect(screen.getByText(shortcut.combo)).toBeInTheDocument();
    }
    expect(screen.getByText("Focus search")).toBeVisible();
    expect(screen.getByText("Open prompt")).toBeVisible();
    expect(screen.getByText("Quick quiz")).toBeVisible();
    expect(screen.getByText("Revision queue")).toBeVisible();
    expect(screen.queryByText(/coming soon/i)).not.toBeInTheDocument();
  });
});
