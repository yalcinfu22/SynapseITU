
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
} from "vitest";
import {
  LanguageProvider,
  useLanguage,
} from "@/i18n/language-provider";

afterEach(() => {
  cleanup();
  document.documentElement.lang = "";
});

function LanguageConsumer() {
  const { language, setLanguage } = useLanguage();

  return (
    <>
      <p>{language === "tr" ? "Türkçe" : "English"}</p>

      <button onClick={() => setLanguage("en")}>
        EN
      </button>

      <button onClick={() => setLanguage("tr")}>
        TR
      </button>
    </>
  );
}

describe("shared language provider", () => {
  it("defaults to Turkish", () => {
    render(
      <LanguageProvider>
        <LanguageConsumer />
      </LanguageProvider>,
    );

    expect(screen.getByText("Türkçe")).toBeTruthy();
    expect(document.documentElement.lang).toBe("tr");
  });

  it("switches language at runtime", () => {
    render(
      <LanguageProvider>
        <LanguageConsumer />
      </LanguageProvider>,
    );

    fireEvent.click(screen.getByRole("button", { name: "EN" }));

    expect(screen.getByText("English")).toBeTruthy();
    expect(document.documentElement.lang).toBe("en");

    fireEvent.click(screen.getByRole("button", { name: "TR" }));

    expect(screen.getByText("Türkçe")).toBeTruthy();
    expect(document.documentElement.lang).toBe("tr");
  });

  it("shares language between multiple consumers", () => {
    render(
      <LanguageProvider>
        <LanguageConsumer />
        <LanguageConsumer />
      </LanguageProvider>,
    );

    fireEvent.click(
      screen.getAllByRole("button", { name: "EN" })[0],
    );

    expect(screen.getAllByText("English")).toHaveLength(2);
  });
});
