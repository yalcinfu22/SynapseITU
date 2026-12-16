
import {
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { LanguageProvider } from "@/i18n/language-provider";

const prototype = HTMLDialogElement.prototype;

const originalShowModal =
  Object.getOwnPropertyDescriptor(
    prototype,
    "showModal",
  );

const originalClose =
  Object.getOwnPropertyDescriptor(
    prototype,
    "close",
  );

// Simulate the native dialog visibility API in the DOM test
// environment. Real modal behavior is checked in a browser.
beforeEach(() => {
  Object.defineProperty(prototype, "showModal", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.setAttribute("open", "");
    },
  });

  Object.defineProperty(prototype, "close", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.removeAttribute("open");
    },
  });
});

afterEach(() => {
  cleanup();

  if (originalShowModal) {
    Object.defineProperty(
      prototype,
      "showModal",
      originalShowModal,
    );
  } else {
    Reflect.deleteProperty(prototype, "showModal");
  }

  if (originalClose) {
    Object.defineProperty(
      prototype,
      "close",
      originalClose,
    );
  } else {
    Reflect.deleteProperty(prototype, "close");
  }
});

describe("shared confirmation dialog", () => {
  it("shows an accessible dialog and dispatches explicit actions", () => {
    const onConfirm = vi.fn();
    const onCancel = vi.fn();

    render(
      <LanguageProvider>
        <ConfirmDialog
          open
          title="Delete CV"
          message="Delete the stored document?"
          confirmLabel="Delete"
          danger
          onConfirm={onConfirm}
          onCancel={onCancel}
        />
      </LanguageProvider>,
    );

    expect(
      screen.getByRole("dialog", {
        name: "Delete CV",
      }),
    ).toBeTruthy();

    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByRole("button", { name: "İptal" }),
    );

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.click(
      screen.getByRole("button", { name: "Delete" }),
    );

    expect(onConfirm).toHaveBeenCalledTimes(1);
  });

  it("closes when the caller changes the open state", () => {
    const props = {
      title: "Confirm",
      message: "Continue?",
      onConfirm: vi.fn(),
      onCancel: vi.fn(),
    };

    const view = render(
      <LanguageProvider>
        <ConfirmDialog open {...props} />
      </LanguageProvider>,
    );

    expect(
      screen.getByRole("dialog").hasAttribute("open"),
    ).toBe(true);

    view.rerender(
      <LanguageProvider>
        <ConfirmDialog open={false} {...props} />
      </LanguageProvider>,
    );

    expect(
      screen.queryByRole("dialog"),
    ).toBeNull();
  });
});
