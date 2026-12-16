
import {
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import {
  afterEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import { Card } from "@/components/ui/card";
import { StatusBadge } from "@/components/ui/status-badge";
import {
  LoadingState,
  EmptyState,
  ErrorState,
} from "@/components/ui/states";

afterEach(cleanup);

describe("shared button", () => {
  it("handles clicks and defaults to a non-submit button", () => {
    const onClick = vi.fn();

    render(
      <Button onClick={onClick}>
        Save
      </Button>,
    );

    const button = screen.getByRole("button", {
      name: "Save",
    });

    expect(button.getAttribute("type")).toBe("button");

    fireEvent.click(button);

    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("does not execute a disabled button action", () => {
    const onClick = vi.fn();

    render(
      <Button disabled onClick={onClick}>
        Save
      </Button>,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Save" }),
    );

    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("shared form field", () => {
  it("associates the label and hint with the input", () => {
    render(
      <FormField
        id="institution"
        label="Institution"
        hint="Enter your institution."
      />,
    );

    const input = screen.getByLabelText("Institution");

    expect(input.getAttribute("id")).toBe("institution");

    expect(
      input.getAttribute("aria-describedby"),
    ).toBe("institution-hint");

    expect(
      screen.getByText("Enter your institution."),
    ).toBeTruthy();
  });

  it("associates validation errors with the input", () => {
    render(
      <FormField
        id="email"
        label="Email"
        error="Enter a valid email."
      />,
    );

    const input = screen.getByLabelText("Email");

    expect(
      input.getAttribute("aria-invalid"),
    ).toBe("true");

    expect(
      input.getAttribute("aria-describedby"),
    ).toBe("email-error");

    expect(
      screen.getByText("Enter a valid email."),
    ).toBeTruthy();
  });
});

describe("shared card and status badge", () => {
  it("preserves list item semantics", () => {
    render(
      <ul>
        <Card as="li">Research assistant</Card>
      </ul>,
    );

    expect(
      screen.getByRole("listitem").textContent,
    ).toContain("Research assistant");
  });

  it("communicates status using visible text", () => {
    render(
      <StatusBadge tone="success">
        Eligible
      </StatusBadge>,
    );

    expect(screen.getByText("Eligible")).toBeTruthy();
  });
});

describe("shared page states", () => {
  it("announces loading status", () => {
    render(
      <LoadingState message="Loading opportunities" />,
    );

    expect(
      screen.getByRole("status").textContent,
    ).toContain("Loading opportunities");
  });

  it("displays an empty state with an optional action", () => {
    render(
      <EmptyState message="No opportunities">
        <Button>Change filters</Button>
      </EmptyState>,
    );

    expect(
      screen.getByText("No opportunities"),
    ).toBeTruthy();

    expect(
      screen.getByRole("button", {
        name: "Change filters",
      }),
    ).toBeTruthy();
  });

  it("announces errors and supports a retry action", () => {
    const retry = vi.fn();

    render(
      <ErrorState message="Something went wrong">
        <Button onClick={retry}>
          Retry
        </Button>
      </ErrorState>,
    );

    expect(
      screen.getByRole("alert").textContent,
    ).toContain("Something went wrong");

    fireEvent.click(
      screen.getByRole("button", { name: "Retry" }),
    );

    expect(retry).toHaveBeenCalledTimes(1);
  });
});


describe("shared button busy state", () => {
  it("prevents another action while busy", () => {
    const onClick = vi.fn();

    render(
      <Button busy onClick={onClick}>
        Saving
      </Button>,
    );

    const button = screen.getByRole("button", {
      name: "Saving",
    }) as HTMLButtonElement;

    expect(button.disabled).toBe(true);
    expect(button.getAttribute("aria-busy")).toBe("true");

    fireEvent.click(button);

    expect(onClick).not.toHaveBeenCalled();
  });
});
