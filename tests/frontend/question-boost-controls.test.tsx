import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QuestionBoostControls } from "@/components/question-boost-controls";
import { DEFAULT_LANGUAGE, LanguageProvider } from "@/i18n/language-provider";
import { boostTexts } from "@/i18n/resources/question-boosts";
import { commonTexts } from "@/i18n/resources/common";

const t = boostTexts[DEFAULT_LANGUAGE];
const common = commonTexts[DEFAULT_LANGUAGE];
const state = vi.hoisted(() => ({ request: vi.fn(), isCurrentIdentity: vi.fn(() => true) }));
vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({ request: state.request, isCurrentIdentity: state.isCurrentIdentity }),
}));

const identity = { id: "student", role: "student" as const, verified: true, suspended: false, sessionGeneration: 1 };
const status = { question_id: "q1", closed: false, held_credits: 0, balance: 20, minimum_boost: 5 };
function show(onClosed = vi.fn()) {
  return render(<LanguageProvider><QuestionBoostControls questionId="q1" identity={identity} onClosed={onClosed} /></LanguageProvider>);
}
function confirm() {
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: common.confirm }));
}

beforeEach(() => {
  state.request.mockReset();
  state.isCurrentIdentity.mockReturnValue(true);
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
});
afterEach(cleanup);

describe("question boost controls", () => {
  it("requires confirmation and keeps the same request key after an uncertain response", async () => {
    state.request.mockResolvedValueOnce(status)
      .mockRejectedValueOnce(new Error("Connection lost"))
      .mockResolvedValueOnce({ ...status, held_credits: 5, balance: 15 });
    show();
    const input = await screen.findByRole("spinbutton", { name: t.amount });
    fireEvent.change(input, { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: t.boost }));
    expect(state.request).toHaveBeenCalledTimes(1);
    confirm();
    expect((await screen.findByRole("alert")).textContent).toBe(t.failed);
    const body = state.request.mock.calls[1][1].body;
    expect(body.amount).toBe(5);
    fireEvent.click(screen.getByRole("button", { name: t.retry }));
    await screen.findByText(t.success);
    expect(state.request.mock.calls[2][1].body).toEqual(body);
  });

  it("closes only after explicit confirmation", async () => {
    state.request.mockResolvedValueOnce(status).mockResolvedValueOnce({ ...status, closed: true });
    const closed = vi.fn();
    show(closed);
    fireEvent.click(await screen.findByRole("button", { name: t.close }));
    expect(state.request).toHaveBeenCalledTimes(1);
    confirm();
    await waitFor(() => expect(closed).toHaveBeenCalledOnce());
    expect(state.request).toHaveBeenLastCalledWith("/credits/questions/q1/close", { method: "POST" });
  });
});
