import { useState } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { ToastProvider, useToast } from "@/components/ui/toast";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function Notices({ undo }: { undo?: () => Promise<void> }) {
  const toast = useToast();
  return (
    <>
      <button
        onClick={() =>
          toast.success("Grade updated", {
            duration: 5000,
            undo: undo ? { label: "Undo", run: undo } : undefined,
          })
        }
      >
        Update
      </button>
      <button onClick={() => toast.info("Report exported")}>Export</button>
      <button
        onClick={() => {
          for (let i = 1; i <= 5; i++) toast.error("Failed import " + i);
        }}
      >
        Batch
      </button>
    </>
  );
}

describe("Notification queue", () => {
  it("resumes the remaining time after hover and does not restart it when another message arrives", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Notices />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText("Update"));
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    const card = screen.getByRole("status");
    fireEvent.mouseEnter(card);
    act(() => {
      vi.advanceTimersByTime(7000);
    });
    expect(card).toBeInTheDocument();
    fireEvent.mouseLeave(card);
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    fireEvent.click(screen.getByText("Export"));
    act(() => {
      vi.advanceTimersByTime(1100);
    });
    expect(card).not.toBeInTheDocument();
    expect(screen.getByText("Report exported")).toBeInTheDocument();
  });

  it("keeps the notice available to keyboard users and returns focus after Escape", () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <Notices />
      </ToastProvider>,
    );
    const trigger = screen.getByText("Update");
    trigger.focus();
    fireEvent.click(trigger);
    fireEvent.keyDown(window, { key: "F8" });
    const dismiss = screen.getByRole("button", { name: "Dismiss" });
    expect(dismiss).toHaveFocus();
    act(() => {
      vi.advanceTimersByTime(8000);
    });
    expect(dismiss).toHaveFocus();
    fireEvent.keyDown(dismiss, { key: "Escape" });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("queues extra errors until a slot opens and can show all notices", () => {
    render(
      <ToastProvider>
        <Notices />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText("Batch"));
    expect(screen.getAllByRole("alert")).toHaveLength(3);
    fireEvent.click(
      within(screen.getAllByRole("alert")[0]).getByRole("button", {
        name: "Dismiss",
      }),
    );
    expect(screen.getByText("Failed import 4")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "1 more notification" }),
    );
    expect(screen.getAllByRole("alert")).toHaveLength(4);
    expect(screen.getByText("Failed import 5")).toBeInTheDocument();
  });

  it("keeps a failed undo available for retry", async () => {
    const user = userEvent.setup();
    const undo = vi
      .fn()
      .mockRejectedValueOnce(new Error("Network unavailable"))
      .mockResolvedValueOnce(undefined);
    render(
      <ToastProvider>
        <Notices undo={undo} />
      </ToastProvider>,
    );
    await user.click(screen.getByText("Update"));
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Network unavailable",
    );
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(undo).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

function NestedDialog() {
  const [parent, setParent] = useState(false);
  const [child, setChild] = useState(false);
  return (
    <>
      <button onClick={() => setParent(true)}>Open history</button>
      <Dialog open={parent} title="History" onClose={() => setParent(false)}>
        <button onClick={() => setChild(true)}>Restore a version</button>
        <ConfirmDialog
          open={child}
          title="Restore this version?"
          onConfirm={() => {}}
          onClose={() => setChild(false)}
        />
      </Dialog>
    </>
  );
}

describe("Dialog dismissal", () => {
  it.each(["dialog", "sheet"] as const)(
    "lets a %s editor with a footer cancel deliberately and restores focus",
    async (variant) => {
      function Editor() {
        const [open, setOpen] = useState(false);
        return (
          <>
            <button onClick={() => setOpen(true)}>Add member</button>
            <Dialog
              open={open}
              title="Add a member"
              onClose={() => setOpen(false)}
              variant={variant}
              closeOnBackdrop={false}
              footer={<button onClick={() => setOpen(false)}>Cancel</button>}
            >
              <input aria-label="Email" />
            </Dialog>
          </>
        );
      }
      const user = userEvent.setup();
      render(<Editor />);
      const trigger = screen.getByRole("button", { name: "Add member" });
      trigger.focus();
      await user.keyboard("{Enter}");
      const panel = screen.getByRole("dialog");
      expect(screen.getByRole("textbox")).toHaveFocus();
      await user.click(panel.previousElementSibling!);
      expect(panel).toBeVisible();
      await user.keyboard("{Escape}");
      expect(panel).not.toBeInTheDocument();
      expect(trigger).toHaveFocus();
      await user.click(trigger);
      await user.click(screen.getByRole("button", { name: "Close" }));
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(trigger).toHaveFocus();
    },
  );

  it("respects a busy lock even for a sheet without a footer", async () => {
    const user = userEvent.setup();
    const close = vi.fn();
    const props = { open: true, title: "Saving", onClose: close };
    const { rerender } = render(
      <Dialog {...props} variant="sheet" dismissable={false} />,
    );
    expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
    await user.click(screen.getByRole("dialog").previousElementSibling!);
    await user.keyboard("{Escape}");
    expect(close).not.toHaveBeenCalled();
    rerender(<Dialog {...props} variant="sheet" dismissable />);
    await user.keyboard("{Escape}");
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("only dismisses the top layer and preserves the underlying scroll lock", async () => {
    const user = userEvent.setup();
    render(<NestedDialog />);
    const trigger = screen.getByText("Open history");
    await user.click(trigger);
    const restore = screen.getByText("Restore a version");
    await user.click(restore);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(restore).toHaveFocus();
    expect(document.body.style.overflow).toBe("hidden");
    await user.keyboard("{Escape}");
    expect(trigger).toHaveFocus();
    expect(document.body.style.overflow).toBe("");
  });

  it("requires an explicit acknowledgement for one-time secrets", async () => {
    const close = vi.fn();
    const user = userEvent.setup();
    render(
      <Dialog
        open
        title="Copy this key"
        onClose={close}
        dismissable={false}
        footer={<button onClick={close}>Copied</button>}
      >
        Visible once
      </Dialog>,
    );
    expect(screen.queryByRole("button", { name: "Close" })).toBeNull();
    await user.click(screen.getByRole("dialog").previousElementSibling!);
    await user.keyboard("{Escape}");
    expect(close).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Copied" }));
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("prevents duplicate confirmation and accidental dismissal while work is pending", async () => {
    const user = userEvent.setup();
    const close = vi.fn();
    let resolve!: () => void;
    const pending = new Promise<void>((done) => {
      resolve = done;
    });
    const confirm = vi.fn(() => pending);
    render(
      <ConfirmDialog
        open
        title="Delete the draft?"
        tone="danger"
        onConfirm={confirm}
        onClose={close}
        confirmLabel="Delete"
      />,
    );
    const button = screen.getByRole("button", { name: "Delete" });
    await user.click(button);
    expect(button).toBeDisabled();
    await user.click(button);
    await user.keyboard("{Escape}");
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(close).not.toHaveBeenCalled();
    await act(async () => {
      resolve();
      await pending;
    });
    expect(button).toBeEnabled();
  });
});
