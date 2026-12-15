import * as React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Button } from "../button";
import { ConfirmDialog } from "../confirm-dialog";

describe("ConfirmDialog", () => {
  it("closes a non-loading confirmation on Escape and restores trigger focus", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });

    function Harness() {
      const [open, setOpen] = React.useState(false);
      return (
        <>
          <Button onClick={() => setOpen(true)}>Delete item</Button>
          <ConfirmDialog
            isOpen={open}
            onClose={() => setOpen(false)}
            onConfirm={vi.fn()}
            title="Delete item permanently?"
            description="This cannot be undone."
            confirmText="Delete item"
          />
        </>
      );
    }

    render(<Harness />);
    const trigger = screen.getByRole("button", { name: "Delete item" });
    await user.click(trigger);

    expect(
      screen.getByRole("alertdialog", { name: "Delete item permanently?" }),
    ).toBeVisible();

    await user.keyboard("{Escape}");

    expect(
      screen.queryByRole("alertdialog", { name: "Delete item permanently?" }),
    ).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("keeps a loading confirmation open and disables both actions", async () => {
    const user = userEvent.setup({ pointerEventsCheck: 0 });
    const onClose = vi.fn();

    render(
      <ConfirmDialog
        isOpen
        onClose={onClose}
        onConfirm={vi.fn()}
        title="Delete branch"
        description="This cannot be undone."
        isLoading
      />
    );

    expect(screen.getByRole("alertdialog", { name: "Delete branch" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Processing" })).toBeDisabled();

    await user.keyboard("{Escape}");

    expect(onClose).not.toHaveBeenCalled();
  });
});
