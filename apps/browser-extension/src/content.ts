import { buildCapturePayload, buildPagePayload, type PageCapture } from "./capture";

const BUTTON_ID = "graphmind-clipper-action";
let pendingSelection = "";
let hideTimer: number | undefined;

function getButton(): HTMLButtonElement | null {
  return document.getElementById(BUTTON_ID) as HTMLButtonElement | null;
}

function hideButton(): void {
  const button = getButton();
  if (button) button.style.display = "none";
}

function ensureButton(): HTMLButtonElement {
  const existing = getButton();
  if (existing) return existing;
  const button = document.createElement("button");
  button.id = BUTTON_ID;
  button.type = "button";
  button.textContent = "Add to GraphMind";
  button.setAttribute("aria-label", "Add selected text to GraphMind");
  button.style.cssText = [
    "position: fixed",
    "right: 16px",
    "bottom: 16px",
    "z-index: 2147483647",
    "min-height: 44px",
    "padding: 10px 16px",
    "border: 2px solid #ffffff",
    "border-radius: 999px",
    "background: #111827",
    "color: #ffffff",
    "font: 600 14px/1.2 system-ui, -apple-system, sans-serif",
    "box-shadow: 0 4px 16px rgba(0, 0, 0, 0.28)",
    "cursor: pointer",
    "display: none",
  ].join(";");
  button.addEventListener("mousedown", (event) => event.preventDefault());
  button.addEventListener("click", () => {
    void handleAddClick(button);
  });
  document.body.appendChild(button);
  return button;
}

async function handleAddClick(button: HTMLButtonElement): Promise<void> {
  let payload: PageCapture;
  try {
    payload = buildCapturePayload({
      selection: pendingSelection || window.getSelection()?.toString() || "",
      url: window.location.href,
      title: document.title,
    });
  } catch (error) {
    button.textContent = error instanceof Error ? error.message : "Nothing selected";
    return;
  }
  button.disabled = true;
  button.textContent = "Saving…";
  try {
    const response = (await chrome.runtime.sendMessage({
      type: "CAPTURE_SELECTION",
      payload,
    })) as { ok?: boolean; error?: string } | undefined;
    if (response?.ok) {
      button.textContent = "Added to GraphMind";
      if (hideTimer) window.clearTimeout(hideTimer);
      hideTimer = window.setTimeout(hideButton, 2200);
    } else {
      button.textContent = `Could not add: ${response?.error ?? "Unknown error"}`;
    }
  } catch (error) {
    button.textContent = `Could not add: ${
      error instanceof Error ? error.message : "extension unavailable"
    }`;
  } finally {
    button.disabled = false;
  }
}

function updateButton(): void {
  const selection = window.getSelection()?.toString() ?? "";
  if (!selection.trim()) {
    hideButton();
    return;
  }
  pendingSelection = selection;
  if (!document.body) return;
  const button = ensureButton();
  button.textContent = "Add to GraphMind";
  button.style.display = "inline-flex";
  button.style.alignItems = "center";
  button.style.justifyContent = "center";
}

let updateTimer: number | undefined;
function scheduleUpdate(): void {
  if (updateTimer) window.clearTimeout(updateTimer);
  updateTimer = window.setTimeout(updateButton, 60);
}

document.addEventListener("mouseup", scheduleUpdate);
document.addEventListener("keyup", scheduleUpdate);
document.addEventListener("scroll", () => {
  if (window.getSelection()?.toString().trim()) return;
  hideButton();
});

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  const data = message as { type?: string } | null;
  if (!data || data.type !== "GET_PAGE_CAPTURE") return false;
  try {
    const capture = buildPagePayload({
      selection: window.getSelection()?.toString() || pendingSelection,
      url: window.location.href,
      title: document.title,
    });
    sendResponse({ ok: true, capture });
  } catch (error) {
    sendResponse({
      ok: false,
      error: error instanceof Error ? error.message : "Unable to capture page",
    });
  }
  return false;
});
