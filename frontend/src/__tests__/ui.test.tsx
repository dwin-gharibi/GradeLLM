import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useState } from "react";

afterEach(cleanup);

import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { ToastProvider, useToast } from "@/components/ui/toast";
import { Menu } from "@/components/ui/menu";

function Harness({
  children,
}: {
  children: (open: boolean, set: (v: boolean) => void) => React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        Open
      </button>
      {children(open, setOpen)}
    </>
  );
}

describe("Dialog", () => {
  it("moves focus in on open and returns it to the trigger on close", async () => {
    const user = userEvent.setup();
    render(
      <Harness>
        {(open, setOpen) => (
          <Dialog open={open} onClose={() => setOpen(false)} title="Re-judge">
            <button type="button">Inside</button>
          </Dialog>
        )}
      </Harness>,
    );

    const trigger = screen.getByRole("button", { name: "Open" });
    await user.click(trigger);
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: "Inside" }),
      ),
    );

    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(trigger));
  });

  it("keeps Tab inside the dialog", async () => {
    const user = userEvent.setup();
    render(
      <Harness>
        {(open, setOpen) => (
          <Dialog open={open} onClose={() => setOpen(false)} title="Trapped">
            <button type="button">First</button>
            <button type="button">Second</button>
          </Dialog>
        )}
      </Harness>,
    );
    await user.click(screen.getByRole("button", { name: "Open" }));
    await waitFor(() => expect(screen.getByRole("dialog")).toBeTruthy());

    const inside = ["First", "Second", "Close"];
    for (let step = 0; step < inside.length + 2; step += 1) await user.tab();
    expect(screen.getByRole("dialog").contains(document.activeElement)).toBe(
      true,
    );
  });

  it("locks the page behind it and unlocks on close", async () => {
    const user = userEvent.setup();
    render(
      <Harness>
        {(open, setOpen) => (
          <Dialog open={open} onClose={() => setOpen(false)} title="Locked" />
        )}
      </Harness>,
    );
    expect(document.body.style.overflow).toBe("");
    await user.click(screen.getByRole("button", { name: "Open" }));
    await waitFor(() => expect(document.body.style.overflow).toBe("hidden"));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(document.body.style.overflow).toBe(""));
  });

  it("labels itself with its own title", async () => {
    const user = userEvent.setup();
    render(
      <Harness>
        {(open, setOpen) => (
          <Dialog
            open={open}
            onClose={() => setOpen(false)}
            title="Release grade"
            description="This releases it."
          />
        )}
      </Harness>,
    );
    await user.click(screen.getByRole("button", { name: "Open" }));
    expect(screen.getByRole("dialog", { name: "Release grade" })).toBeTruthy();
  });
});

describe("ConfirmDialog", () => {
  it("will not confirm until the word is typed", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(
      <ConfirmDialog
        open
        onClose={() => {}}
        onConfirm={onConfirm}
        title="Requeue 40 runs"
        consequence="This spends about $1.80 and replaces 40 grades."
        confirmLabel="Requeue"
        requireTyping="requeue"
      />,
    );

    const confirm = screen.getByRole("button", { name: "Requeue" });
    expect(confirm).toBeDisabled();
    await user.click(confirm);
    expect(onConfirm).not.toHaveBeenCalled();

    await user.type(screen.getByRole("textbox"), "requeue");
    expect(confirm).not.toBeDisabled();
    await user.click(confirm);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("shows what will actually happen rather than 'are you sure'", () => {
    render(
      <ConfirmDialog
        open
        onClose={() => {}}
        onConfirm={() => {}}
        title="Re-judge"
        consequence="Three judges, about $0.04, roughly 40 seconds."
      />,
    );
    expect(screen.getByText(/about \$0\.04/)).toBeTruthy();
  });
});

describe("toasts", () => {
  function Trigger() {
    const toast = useToast();
    return (
      <>
        <button
          type="button"
          onClick={() =>
            toast.error(
              "Could not re-judge",
              new Error("no judge named 'gpt-9' is configured"),
            )
          }
        >
          Fail
        </button>
        <button
          type="button"
          onClick={() =>
            toast.success("Grade released", {
              undo: {
                label: "Undo",
                run: () => {
                  undone.push(1);
                },
              },
            })
          }
        >
          Succeed
        </button>
      </>
    );
  }
  const undone: number[] = [];

  it("surfaces the server's own message rather than a generic one", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Fail" }));
    expect(screen.getByRole("alert").textContent).toContain(
      "no judge named 'gpt-9' is configured",
    );
  });

  it("offers the reversal where the action was taken", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Succeed" }));
    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(undone.length).toBeGreaterThan(0));
  });

  it("does not swallow a click meant for what is underneath it", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    await user.click(screen.getByRole("button", { name: "Succeed" }));

    const card = screen.getByRole("status");
    expect(card.className).toContain("pointer-events-none");
    expect(screen.getByRole("button", { name: "Undo" }).className).toContain(
      "pointer-events-auto",
    );
    expect(screen.getByRole("button", { name: "Dismiss" }).className).toContain(
      "pointer-events-auto",
    );
  });
});

describe("Menu", () => {
  it("opens, moves with the arrow keys and runs the chosen item", async () => {
    const user = userEvent.setup();
    const ran: string[] = [];
    render(
      <Menu
        items={[
          { id: "requeue", label: "Requeue", run: () => ran.push("requeue") },
          { id: "rejudge", label: "Re-judge", run: () => ran.push("rejudge") },
        ]}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Actions" }));
    await user.keyboard("{ArrowDown}{Enter}");
    expect(ran).toEqual(["rejudge"]);
  });

  it("says why an item is unavailable instead of just greying it", async () => {
    const user = userEvent.setup();
    render(
      <Menu
        items={[
          {
            id: "cancel",
            label: "Cancel",
            disabled: true,
            disabledReason: "This run already finished.",
            run: () => {},
          },
        ]}
      />,
    );
    await user.click(screen.getByRole("button", { name: "Actions" }));
    expect(screen.getByText("This run already finished.")).toBeTruthy();
  });
});
