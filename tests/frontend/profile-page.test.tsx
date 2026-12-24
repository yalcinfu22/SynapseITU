import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";

import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

import ProfilePage from "@/app/profile/page";

import {
  LanguageProvider,
  useLanguage,
} from "@/i18n/language-provider";

import { profileTexts } from "@/i18n/resources/profile";

import { profileTestTransport } from "./profile-test-transport";

const { getCurrentUserId, getCurrentUserRole } = vi.hoisted(() => ({
  getCurrentUserId: vi.fn<() => string | null>(),
  getCurrentUserRole: vi.fn<() => "student" | "owner" | "admin" | null>(),
}));

import {
  MAX_CV_BYTES,
  type CvDocument,
  type CvSummaryResult,
  type ProfileData,
  type ProfileOut,
} from "@/lib/profile";

const identityMatches = (id: string, generation: number, role: string) =>
  getCurrentUserId() === id && getCurrentUserRole() === role && generation === 1;
vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({
    user: getCurrentUserId() && getCurrentUserRole() ? {
      id: getCurrentUserId(), role: getCurrentUserRole(), verified: true,
      suspended: false, sessionGeneration: 1,
    } : null,
    ready: true, unavailable: false, request: profileTestTransport,
    isCurrentIdentity: identityMatches,
  }),
}));

const t = profileTexts.tr;

const VERSION = "a".repeat(64);

const USER_ID =
  "c8c72cde-8c49-4c44-89f4-62ad97537800";

const PROFILE_URL = "/profiles/me";
const CV_URL = `${PROFILE_URL}/cv`;

const INITIAL_CV: CvDocument = {
  id: "initial-document",
  size_bytes: 1024,
  consent_version: VERSION,
  consented_at: "2026-12-08T12:00:00Z",
  uploaded_at: "2026-12-08T12:00:00Z",
};

const PENDING: CvSummaryResult = {
  status: "pending",
  summary: null,
};

const READY: CvSummaryResult = {
  status: "ready",
  summary: {
    skills: ["Extracted Python skill"],
    interests: ["Extracted research interest"],
  },
};

function emptyProfile(): ProfileOut {
  return {
    education: [],
    skills: [],
    languages: [],
    projects: [],
    interests: [],
    preferences: {
      locations: [],
      opportunity_types: [],
    },
    completeness: {
      completed_sections: 0,
      total_sections: 5,
      percentage: 0,
      qualifies_for_reward: false,
    },
  };
}

function completeness(
  profile: ProfileData,
): ProfileOut["completeness"] {
  const completed = [
    profile.education.length > 0,
    profile.skills.length > 0,
    profile.projects.length > 0,
    profile.interests.length > 0,
    profile.preferences.locations.length > 0 ||
      profile.preferences.opportunity_types.length > 0,
  ].filter(Boolean).length;

  return {
    completed_sections: completed,
    total_sections: 5,
    percentage: completed * 20,
    qualifies_for_reward:
      completed >= 4 &&
      profile.education.length > 0 &&
      profile.skills.length > 0,
  };
}

function json(
  body: unknown,
  status = 200,
): Response {
  return new Response(
    JSON.stringify(body),
    {
      status,
      headers: {
        "Content-Type": "application/json",
      },
    },
  );
}

interface Failure {
  status: number;
  code: string;

  fields?: Array<{
    field: string;
    code: string;
    message: string;
  }>;
}

function failureResponse(
  failure: Failure,
): Response {
  return json(
    {
      error: {
        code: failure.code,
        message: "Synthetic private backend detail.",
        fields: failure.fields,
      },
    },
    failure.status,
  );
}

let fetchMock: ReturnType<typeof vi.fn>;

let serverProfile: ProfileOut;

let currentDocument: CvDocument | null;
let summaryResult: CvSummaryResult;

let profileFailure: Failure | null;
let patchFailure: Failure | null;
let consentFailure: Failure | null;
let uploadFailure: Failure | null;
// The known terms GET /suggestions answers with (the catalogue in the real app).
let suggestions: { value: string; label: string }[] = [];

const dialogPrototype = HTMLDialogElement.prototype;

const originalShowModal =
  Object.getOwnPropertyDescriptor(
    dialogPrototype,
    "showModal",
  );

const originalClose =
  Object.getOwnPropertyDescriptor(
    dialogPrototype,
    "close",
  );

beforeEach(() => {
  vi.mocked(
    getCurrentUserId,
  ).mockReturnValue(USER_ID);

  vi.mocked(
    getCurrentUserRole,
  ).mockReturnValue("student");

  serverProfile = emptyProfile();

  currentDocument = null;
  summaryResult = PENDING;

  profileFailure = null;
  patchFailure = null;
  consentFailure = null;
  uploadFailure = null;
  suggestions = [];

  fetchMock = vi.fn(
    async (
      input: RequestInfo | URL,
      init?: RequestInit,
    ) => {
      const url = new URL(String(input));

      const method = init?.method ?? "GET";

      if (url.pathname === "/suggestions" && method === "GET") {
        return json({
          items: suggestions.filter((item) =>
            item.value.toLowerCase().includes((url.searchParams.get("q") ?? "").toLowerCase()),
          ),
        });
      }

      if (
        url.pathname === PROFILE_URL &&
        method === "GET"
      ) {
        if (profileFailure) {
          return failureResponse(profileFailure);
        }

        return json(serverProfile);
      }

      if (
        url.pathname === PROFILE_URL &&
        method === "PATCH"
      ) {
        if (patchFailure) {
          return failureResponse(patchFailure);
        }

        const changes = JSON.parse(
          String(init?.body),
        ) as Partial<ProfileData>;

        serverProfile = {
          ...serverProfile,
          ...changes,
        };

        serverProfile.completeness =
          completeness(serverProfile);

        return json(serverProfile);
      }

      if (url.pathname === `${CV_URL}/consent`) {
        if (consentFailure) {
          return failureResponse(consentFailure);
        }

        return json({
          consent_version: VERSION,
          external_services: [
            "Synthetic external recipient",
          ],
        });
      }

      if (url.pathname === `${CV_URL}/summary`) {
        return currentDocument
          ? json(summaryResult)
          : failureResponse({
              status: 404,
              code: "cv_not_found",
            });
      }

      if (
        url.pathname === CV_URL &&
        method === "GET"
      ) {
        return currentDocument
          ? json(currentDocument)
          : failureResponse({
              status: 404,
              code: "cv_not_found",
            });
      }

      if (
        url.pathname === CV_URL &&
        method === "POST"
      ) {
        if (uploadFailure) {
          return failureResponse(uploadFailure);
        }

        currentDocument = {
          ...INITIAL_CV,
          id: "replacement-document",
        };

        summaryResult = PENDING;

        return json(currentDocument, 201);
      }

      if (
        url.pathname === CV_URL &&
        method === "DELETE"
      ) {
        currentDocument = null;

        return new Response(
          null,
          { status: 204 },
        );
      }

      throw new Error(
        `Unexpected request: ${method} ${url.pathname}`,
      );
    },
  );

  vi.stubGlobal("fetch", fetchMock);

  vi.stubEnv(
    "NEXT_PUBLIC_API_BASE_URL",
    "http://api.test",
  );

  Object.defineProperty(
    dialogPrototype,
    "showModal",
    {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.setAttribute("open", "");
      },
    },
  );

  Object.defineProperty(
    dialogPrototype,
    "close",
    {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.removeAttribute("open");
      },
    },
  );
});

afterEach(() => {
  cleanup();

  vi.unstubAllGlobals();
  vi.unstubAllEnvs();

  if (originalShowModal) {
    Object.defineProperty(
      dialogPrototype,
      "showModal",
      originalShowModal,
    );
  } else {
    Reflect.deleteProperty(
      dialogPrototype,
      "showModal",
    );
  }

  if (originalClose) {
    Object.defineProperty(
      dialogPrototype,
      "close",
      originalClose,
    );
  } else {
    Reflect.deleteProperty(
      dialogPrototype,
      "close",
    );
  }
});

function LanguageControl() {
  const { setLanguage } = useLanguage();

  return (
    <button
      onClick={() => setLanguage("en")}
    >
      English
    </button>
  );
}

function renderPage() {
  return render(
    <LanguageProvider>
      <LanguageControl />

      <ProfilePage />
    </LanguageProvider>,
  );
}

function requests(
  method: string,
  path: string,
) {
  return fetchMock.mock.calls.filter(
    ([input, init]) =>
      new URL(String(input)).pathname === path &&
      (init?.method ?? "GET") === method,
  );
}

function saveSection(title: string) {
  fireEvent.click(
    screen.getByRole("button", {
      name: `${t.save}: ${title}`,
    }),
  );
}

function selectPdf(
  file = new File(
    ["%PDF-1.7 synthetic document"],
    "synthetic.pdf",
    { type: "application/pdf" },
  ),
) {
  fireEvent.change(
    screen.getByLabelText(
      t.selectFile,
      { exact: false },
    ),
    {
      target: {
        files: [file],
      },
    },
  );
}

function submitCv(
  label: string,
) {
  const button = screen.getByRole(
    "button",
    { name: label },
  );

  const form = button.closest("form");

  if (!form) {
    throw new Error(
      "CV submit button is not inside a form.",
    );
  }

  fireEvent.submit(form);
}

describe("profile access", () => {
  it("does not request private data for anonymous visitors", () => {
    vi.mocked(
      getCurrentUserId,
    ).mockReturnValue(null);

    vi.mocked(
      getCurrentUserRole,
    ).mockReturnValue(null);

    renderPage();

    expect(
      screen.getByText(
        t.errors.loginRequired,
      ),
    ).toBeTruthy();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not request student profiles for owners", () => {
    vi.mocked(
      getCurrentUserRole,
    ).mockReturnValue("owner");

    renderPage();

    expect(
      screen.getByText(
        t.errors.forbidden,
      ),
    ).toBeTruthy();

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("clears private panels when the API rejects account access", async () => {
    profileFailure = {
      status: 403,
      code: "not_verified",
    };

    currentDocument = { ...INITIAL_CV };

    summaryResult = READY;

    renderPage();

    expect(
      await screen.findByText(
        t.errors.notVerified,
      ),
    ).toBeTruthy();

    expect(
      screen.queryByText(t.currentCv),
    ).toBeNull();

    expect(
      screen.queryByText("Extracted Python skill"),
    ).toBeNull();
  });
});

describe("structured profile editor", () => {
  it("saves only the edited section and uses server completeness", async () => {
    renderPage();

    const skills = await screen.findByRole("combobox", { name: `${t.skills} 1` });

    // One box per skill (no more one item per line).
    fireEvent.change(skills, { target: { value: "Python" } });
    fireEvent.click(screen.getByRole("button", { name: t.addSkill }));
    fireEvent.change(
      screen.getByRole("combobox", { name: `${t.skills} 2` }),
      { target: { value: "PostgreSQL" } },
    );

    saveSection(t.skills);

    await screen.findByText(t.saved);

    const patches = requests(
      "PATCH",
      PROFILE_URL,
    );

    expect(patches).toHaveLength(1);

    expect(
      JSON.parse(patches[0][1].body),
    ).toEqual({
      skills: ["Python", "PostgreSQL"],
    });

    expect(
      screen.getByRole("progressbar").getAttribute("value"),
    ).toBe("20");
  });

  it("preserves unsaved input in a different section", async () => {
    renderPage();

    const interests = await screen.findByRole("combobox", { name: `${t.interests} 1` });

    fireEvent.change(interests, {
      target: {
        value: "Unsaved machine learning interest",
      },
    });

    fireEvent.change(
      screen.getByRole("combobox", { name: `${t.skills} 1` }),
      {
        target: {
          value: "Python",
        },
      },
    );

    saveSection(t.skills);

    await screen.findByText(t.saved);

    expect(
      (
        screen.getByRole("combobox", { name: `${t.interests} 1` }) as HTMLInputElement
      ).value,
    ).toBe(
      "Unsaved machine learning interest",
    );

    expect(
      serverProfile.interests,
    ).toEqual([]);
  });

  it("retains invalid input and marks the affected field", async () => {
    patchFailure = {
      status: 422,
      code: "validation_failed",
      fields: [
        {
          field: "skills.0",
          code: "value_error",
          message: "Private validation detail.",
        },
      ],
    };

    renderPage();

    const skills = await screen.findByRole("combobox", { name: `${t.skills} 1` });

    fireEvent.change(skills, {
      target: {
        value: "Unaccepted skill",
      },
    });

    saveSection(t.skills);

    await screen.findByText(
      t.invalidSection,
    );

    expect(
      skills.getAttribute("aria-invalid"),
    ).toBe("true");

    expect(
      (skills as HTMLInputElement).value,
    ).toBe("Unaccepted skill");

    expect(
      screen.queryByText(
        "Private validation detail.",
      ),
    ).toBeNull();

    expect(
      screen.getByRole("progressbar").getAttribute("value"),
    ).toBe("0");
  });

  it("adds an education entry using the backend field vocabulary", async () => {
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", {
        name: t.addEducation,
      }),
    );

    fireEvent.change(
      screen.getByLabelText(
        t.institution,
        { exact: false },
      ),
      {
        target: { value: "ITU" },
      },
    );

    fireEvent.change(
      screen.getByLabelText(
        t.field,
        { exact: false },
      ),
      {
        target: {
          value: "Computer Engineering",
        },
      },
    );

    fireEvent.change(
      screen.getByLabelText(
        t.startDate,
        { exact: false },
      ),
      {
        target: {
          value: "2024-09-01",
        },
      },
    );

    saveSection(t.education);

    await screen.findByText(t.saved);

    expect(
      serverProfile.education,
    ).toEqual([
      {
        institution: "ITU",
        degree_level: "bachelor_student",
        field: "Computer Engineering",
        start_date: "2024-09-01",
        end_date: null,
        grade: null,
        grade_scale: null,
      },
    ]);
  });

  it("adds and saves a structured project", async () => {
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", {
        name: t.addProject,
      }),
    );

    fireEvent.change(
      screen.getByLabelText(
        t.projectTitle,
        { exact: false },
      ),
      {
        target: {
          value: "Synthetic project",
        },
      },
    );

    fireEvent.change(
      screen.getByLabelText(
        t.projectDescription,
      ),
      {
        target: {
          value: "A PostgreSQL application",
        },
      },
    );

    saveSection(t.projects);

    await screen.findByText(t.saved);

    expect(serverProfile.projects).toEqual([
      {
        title: "Synthetic project",
        description: "A PostgreSQL application",
      },
    ]);
  });

  it("adds a language with its level and saves the languages section", async () => {
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: t.addLanguage }),
    );

    const select = screen.getByLabelText(
      new RegExp(`^${t.language} \\*$`),
    ) as HTMLSelectElement;
    // The languages are named in the page language, next to their code.
    expect(
      within(select).getByRole("option", { name: "en — İngilizce" }),
    ).toBeTruthy();

    fireEvent.change(select, { target: { value: "en" } });
    fireEvent.change(screen.getByLabelText(t.languageLevel), {
      target: { value: "C1" },
    });

    saveSection(t.languages);

    await screen.findByText(t.saved);

    expect(serverProfile.languages).toEqual([
      { code: "en", level: "C1" },
    ]);
    // Languages are not one of the five completeness sections (FR-18).
    expect(serverProfile.completeness.completed_sections).toBe(0);
  });

  it("shows a saved language and removes it", async () => {
    serverProfile.languages = [{ code: "de", level: "A2" }];
    renderPage();

    const select = (await screen.findByLabelText(
      new RegExp(`^${t.language} \\*$`),
    )) as HTMLSelectElement;
    expect(select.value).toBe("de");
    expect((screen.getByLabelText(t.languageLevel) as HTMLSelectElement).value).toBe("A2");

    fireEvent.click(
      screen.getByRole("button", { name: `${t.remove}: ${t.languageEntry} 1` }),
    );
    saveSection(t.languages);

    await screen.findByText(t.saved);
    expect(serverProfile.languages).toEqual([]);
  });

  it("shows each saved item in its own box and skips empty boxes", async () => {
    serverProfile.skills = ["Python", "SQL"];
    renderPage();

    const first = (await screen.findByRole("combobox", {
      name: `${t.skills} 1`,
    })) as HTMLInputElement;
    expect(first.value).toBe("Python");
    expect(
      (screen.getByRole("combobox", { name: `${t.skills} 2` }) as HTMLInputElement).value,
    ).toBe("SQL");

    // Remove the first item, add an empty box: only the filled one is sent.
    fireEvent.click(
      screen.getByRole("button", { name: `${t.remove}: ${t.skills} 1` }),
    );
    fireEvent.click(screen.getByRole("button", { name: t.addSkill }));
    expect(screen.getAllByRole("combobox", { name: new RegExp(`^${t.skills} \\d$`) }))
      .toHaveLength(2);
    saveSection(t.skills);

    await screen.findByText(t.saved);
    expect(serverProfile.skills).toEqual(["SQL"]);
  });

  it("marks the box of the item the server rejects, counting only filled boxes", async () => {
    patchFailure = {
      status: 422,
      code: "validation_failed",
      fields: [{ field: "interests.1", code: "value_error", message: "Detail." }],
    };
    renderPage();

    fireEvent.change(
      await screen.findByRole("combobox", { name: `${t.interests} 1` }),
      { target: { value: "Robotics" } },
    );
    fireEvent.click(screen.getByRole("button", { name: t.addInterest }));
    fireEvent.click(screen.getByRole("button", { name: t.addInterest }));
    fireEvent.change(
      screen.getByRole("combobox", { name: `${t.interests} 3` }),
      { target: { value: "Rejected" } },
    );
    saveSection(t.interests);

    await screen.findByText(t.invalidSection);
    expect(
      screen.getByRole("combobox", { name: `${t.interests} 3` }).getAttribute("aria-invalid"),
    ).toBe("true");
    expect(
      screen.getByRole("combobox", { name: `${t.interests} 2` }).getAttribute("aria-invalid"),
    ).toBe("false");
  });

  it("suggests known skills in the language of the page and accepts other text", async () => {
    suggestions = [
      { value: "Machine learning", label: "Makine öğrenmesi" },
      { value: "Python", label: "Python" },
    ];
    renderPage();

    const box = await screen.findByRole("combobox", { name: `${t.skills} 1` });
    fireEvent.change(box, { target: { value: "mach" } });

    const list = document.getElementById(box.getAttribute("list")!)!;
    await waitFor(() =>
      expect([...list.querySelectorAll("option")].map((o) => [o.value, o.textContent])).toEqual([
        ["Machine learning", "Makine öğrenmesi"],
      ]),
    );
    const asked = new URL(String(requests("GET", "/suggestions").at(-1)![0]));
    expect(asked.searchParams.get("kind")).toBe("skill");
    expect(asked.searchParams.get("lang")).toBe("tr");

    fireEvent.change(box, { target: { value: "Machinima" } });
    saveSection(t.skills);
    await screen.findByText(t.saved);
    expect(serverProfile.skills).toEqual(["Machinima"]);
  });

  it("suggests nothing for locations and opportunity types", async () => {
    renderPage();

    const location = await screen.findByRole("textbox", { name: `${t.locations} 1` });

    expect(location.getAttribute("list")).toBeNull();
  });

  it("saves both fields of the preferences section", async () => {
    renderPage();

    fireEvent.change(
      await screen.findByRole("textbox", { name: `${t.locations} 1` }),
      { target: { value: "Istanbul" } },
    );
    fireEvent.click(screen.getByRole("button", { name: t.addLocation }));
    fireEvent.change(
      screen.getByRole("textbox", { name: `${t.locations} 2` }),
      { target: { value: "Ankara" } },
    );

    fireEvent.change(
      screen.getByRole("textbox", { name: `${t.opportunityTypes} 1` }),
      { target: { value: "Internship" } },
    );

    saveSection(t.preferences);

    await screen.findByText(t.saved);

    expect(
      serverProfile.preferences,
    ).toEqual({
      locations: ["Istanbul", "Ankara"],
      opportunity_types: ["Internship"],
      work_time: null,
    });
  });

  it("saves the preferred working time", async () => {
    renderPage();

    fireEvent.change(await screen.findByLabelText(t.workTime), {
      target: { value: "part_time" },
    });
    saveSection(t.preferences);
    await screen.findByText(t.saved);

    expect(serverProfile.preferences.work_time).toBe("part_time");
    expect((screen.getByLabelText(t.workTime) as HTMLSelectElement).value).toBe("part_time");
  });

  it("shows reward qualification without claiming credit issuance", async () => {
    serverProfile.completeness = {
      completed_sections: 4,
      total_sections: 5,
      percentage: 80,
      qualifies_for_reward: true,
    };

    renderPage();

    expect(
      await screen.findByText(
        t.rewardQualified,
      ),
    ).toBeTruthy();

    expect(
      screen.getByRole("progressbar").getAttribute("value"),
    ).toBe("80");
  });

  it("keeps CV management accessible when profile service is unavailable", async () => {
    profileFailure = {
      status: 503,
      code: "not_configured",
    };

    renderPage();

    expect(
      await screen.findByText(
        t.errors.unavailable,
      ),
    ).toBeTruthy();

    expect(
      await screen.findByText(t.noCv),
    ).toBeTruthy();

    expect(
      screen.getByText(
        "Synthetic external recipient",
      ),
    ).toBeTruthy();
  });
});

describe("private CV management", () => {
  it("requires explicit consent before upload", async () => {
    renderPage();

    await screen.findByText(t.noCv);

    expect(
      screen.getByText(
        "Synthetic external recipient",
      ),
    ).toBeTruthy();

    selectPdf();

    const uploadButton = screen.getByRole(
      "button",
      { name: t.upload },
    ) as HTMLButtonElement;

    expect(uploadButton.disabled).toBe(true);

    fireEvent.click(
      screen.getByRole("checkbox", {
        name: t.accepted,
      }),
    );

    expect(uploadButton.disabled).toBe(false);

    submitCv(t.upload);

    await screen.findByText(t.uploaded);
    await screen.findByText(t.currentCv);

    const posts = requests("POST", CV_URL);

    expect(posts).toHaveLength(1);

    const body = posts[0][1].body as FormData;

    expect(body.get("accepted")).toBe("true");

    expect(body.get("consent_version")).toBe(
      VERSION,
    );
  });

  it("resets consent when a different file is selected", async () => {
    renderPage();

    await screen.findByText(t.noCv);

    selectPdf();

    const consent = screen.getByRole(
      "checkbox",
      { name: t.accepted },
    ) as HTMLInputElement;

    fireEvent.click(consent);

    expect(consent.checked).toBe(true);

    selectPdf(
      new File(
        ["%PDF-1.7 second document"],
        "second.pdf",
        { type: "application/pdf" },
      ),
    );

    expect(consent.checked).toBe(false);

    expect(
      requests("POST", CV_URL),
    ).toHaveLength(0);
  });

  it("rejects a PDF above the upload limit before submitting", async () => {
    renderPage();

    await screen.findByText(t.noCv);

    const file = new File(
      ["synthetic"],
      "large.pdf",
      { type: "application/pdf" },
    );

    Object.defineProperty(
      file,
      "size",
      { value: MAX_CV_BYTES + 1 },
    );

    selectPdf(file);

    expect(
      screen.getAllByText(
        t.errors.tooLarge,
      ).length,
    ).toBeGreaterThan(0);

    expect(
      (
        screen.getByRole("button", {
          name: t.upload,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);

    expect(
      requests("POST", CV_URL),
    ).toHaveLength(0);
  });

  it("preserves the current CV when replacement fails", async () => {
    currentDocument = { ...INITIAL_CV };

    summaryResult = READY;

    uploadFailure = {
      status: 422,
      code: "invalid_pdf",
    };

    renderPage();

    await screen.findByText(t.currentCv);

    selectPdf();

    fireEvent.click(
      screen.getByRole("checkbox", {
        name: t.accepted,
      }),
    );

    submitCv(t.replace);

    await screen.findByText(
      t.errors.invalidPdf,
    );

    expect(
      screen.getByText(t.currentCv),
    ).toBeTruthy();

    expect(
      screen.getByText(
        "Extracted Python skill",
      ),
    ).toBeTruthy();

    expect(
      currentDocument?.id,
    ).toBe(INITIAL_CV.id);
  });

  it("requires renewed acceptance when consent becomes outdated", async () => {
    uploadFailure = {
      status: 422,
      code: "cv_consent_outdated",
    };

    renderPage();

    await screen.findByText(t.noCv);

    selectPdf();

    const consent = screen.getByRole(
      "checkbox",
      { name: t.accepted },
    ) as HTMLInputElement;

    fireEvent.click(consent);

    submitCv(t.upload);

    await screen.findByText(
      t.errors.consentOutdated,
    );

    expect(consent.checked).toBe(false);

    expect(
      requests("POST", CV_URL),
    ).toHaveLength(1);
  });

  it("requires deletion confirmation and supports cancellation", async () => {
    currentDocument = { ...INITIAL_CV };

    renderPage();

    fireEvent.click(
      await screen.findByRole("button", {
        name: t.delete,
      }),
    );

    let dialog = await screen.findByRole(
      "dialog",
      { name: t.deleteTitle },
    );

    expect(
      requests("DELETE", CV_URL),
    ).toHaveLength(0);

    fireEvent.click(
      within(dialog).getByRole("button", {
        name: "İptal",
      }),
    );

    await waitFor(() => {
      expect(
        screen.queryByRole("dialog"),
      ).toBeNull();
    });

    expect(
      requests("DELETE", CV_URL),
    ).toHaveLength(0);

    fireEvent.click(
      screen.getByRole("button", {
        name: t.delete,
      }),
    );

    dialog = await screen.findByRole(
      "dialog",
      { name: t.deleteTitle },
    );

    fireEvent.click(
      within(dialog).getByRole("button", {
        name: t.delete,
      }),
    );

    await screen.findByText(t.noCv);

    expect(
      requests("DELETE", CV_URL),
    ).toHaveLength(1);

    expect(
      screen.getByText(t.deleted),
    ).toBeTruthy();
  });

  it("allows CV deletion when consent disclosure is unavailable", async () => {
    currentDocument = { ...INITIAL_CV };

    consentFailure = {
      status: 503,
      code: "cv_consent_not_configured",
    };

    renderPage();

    const deletion = await screen.findByRole(
      "button",
      { name: t.delete },
    ) as HTMLButtonElement;

    expect(deletion.disabled).toBe(false);

    expect(
      screen.queryByRole("button", {
        name: t.replace,
      }),
    ).toBeNull();
  });
});

describe("summary presentation", () => {
  it("refreshes pending summaries without starting AI work", async () => {
    currentDocument = { ...INITIAL_CV };

    renderPage();

    expect(
      await screen.findByText(t.pending),
    ).toBeTruthy();

    summaryResult = READY;

    fireEvent.click(
      screen.getAllByRole("button", {
        name: t.refresh,
      })[0],
    );

    expect(
      await screen.findByText(t.ready),
    ).toBeTruthy();

    expect(
      screen.getByText(
        "Extracted Python skill",
      ),
    ).toBeTruthy();

    expect(
      requests("POST", CV_URL),
    ).toHaveLength(0);

    expect(
      requests("GET", `${CV_URL}/summary`),
    ).toHaveLength(2);
  });

  it.each(["unsupported", "exhausted"] as const)(
    "explains terminal summary state %s without pretending it is pending or ready",
    async (status) => {
      currentDocument = { ...INITIAL_CV };
      summaryResult = { status, summary: null };

      renderPage();

      expect(await screen.findByText(t.summaryUnavailable)).toBeTruthy();
      expect(screen.getByText(
        status === "unsupported" ? t.unsupportedSummaryHint : t.exhaustedSummaryHint,
      )).toBeTruthy();
      expect(screen.queryByText(t.pending)).toBeNull();
      expect(screen.queryByText(t.ready)).toBeNull();
      expect(requests("POST", CV_URL)).toHaveLength(0);
    },
  );

  it("renders a legitimately empty ready summary", async () => {
    currentDocument = { ...INITIAL_CV };

    summaryResult = {
      status: "ready",
      summary: {
        skills: [],
        interests: [],
      },
    };

    renderPage();

    expect(
      await screen.findByText(t.ready),
    ).toBeTruthy();

    expect(
      screen.getByText(t.emptySkills),
    ).toBeTruthy();

    expect(
      screen.getByText(t.emptyInterests),
    ).toBeTruthy();
  });

  it("shows the AI-generated paragraph and the inferred interests under a label", async () => {
    currentDocument = { ...INITIAL_CV };

    summaryResult = {
      status: "ready",
      summary: {
        skills: ["Python"],
        interests: [],
        highlights: "Built a line follower robot with Python.",
        inferred_interests: ["Robotics"],
      },
    };

    renderPage();

    expect(await screen.findByText(t.aiGenerated)).toBeTruthy();
    expect(screen.getByText(t.aiGeneratedHint)).toBeTruthy();
    expect(screen.getByText("Built a line follower robot with Python.")).toBeTruthy();
    expect(screen.getByText(t.inferredInterests)).toBeTruthy();
    expect(screen.getByText("Robotics")).toBeTruthy();
  });

  it.each([
    ["no new fields", {}],
    ["empty new fields", { highlights: null, inferred_interests: [] }],
  ])("shows no AI-generated part for a summary with %s", async (_, extra) => {
    currentDocument = { ...INITIAL_CV };

    summaryResult = {
      status: "ready",
      summary: { skills: ["Python"], interests: [], ...extra },
    };

    renderPage();

    expect(await screen.findByText(t.ready)).toBeTruthy();
    expect(screen.queryByText(t.aiGenerated)).toBeNull();
    expect(screen.queryByText(t.highlights)).toBeNull();
    expect(screen.queryByText(t.inferredInterests)).toBeNull();
  });

  it("tells the student in both languages that the summary is used for matching", () => {
    expect(profileTexts.en.consentIntro).toContain(
      "The CV summary is used to match you with opportunities.",
    );
    expect(profileTexts.tr.consentIntro).toContain(
      "CV özeti, sizi fırsatlarla eşleştirmek için kullanılır.",
    );
  });

  it("does not display a summary under obsolete consent", async () => {
    currentDocument = {
      ...INITIAL_CV,
      consent_version: "b".repeat(64),
    };

    summaryResult = READY;

    renderPage();

    expect(
      (await screen.findAllByText(
        t.oldConsent,
      )).length,
    ).toBeGreaterThan(0);

    expect(
      screen.queryByText(
        "Extracted Python skill",
      ),
    ).toBeNull();
  });
});

describe("profile localization", () => {
  it("changes language without fetching again or losing unsaved input", async () => {
    renderPage();

    const skills = await screen.findByRole("combobox", { name: `${t.skills} 1` });

    await screen.findByText(t.noCv);

    fireEvent.change(skills, {
      target: {
        value: "Unsaved Python",
      },
    });

    const before = fetchMock.mock.calls.length;

    fireEvent.click(
      screen.getByRole("button", {
        name: "English",
      }),
    );

    expect(
      screen.getByRole("heading", {
        name: profileTexts.en.title,
      }),
    ).toBeTruthy();

    expect(
      (
        screen.getByRole("combobox", { name: `${profileTexts.en.skills} 1` }) as HTMLInputElement
      ).value,
    ).toBe("Unsaved Python");

    expect(
      fetchMock.mock.calls.length,
    ).toBe(before);

    expect(
      document.documentElement.lang,
    ).toBe("en");
  });
});

describe("profile privacy hardening", () => {
  it("prevents profile mutations after an observed account change", async () => {
    renderPage();

    const skills = await screen.findByRole("combobox", {
      name: `${t.skills} 1`,
    });

    fireEvent.change(skills, {
      target: { value: "Unsaved private skill" },
    });

    vi.mocked(getCurrentUserId).mockReturnValue(
      "different-student",
    );

    saveSection(t.skills);

    expect(
      await screen.findByText(t.errors.accountChanged),
    ).toBeTruthy();

    expect(requests("PATCH", PROFILE_URL)).toHaveLength(0);

    expect(
      screen.queryByDisplayValue("Unsaved private skill"),
    ).toBeNull();
  });

  it("prevents a CV upload after an observed account change", async () => {
    renderPage();

    await screen.findByText(t.noCv);

    selectPdf();

    fireEvent.click(
      screen.getByRole("checkbox", {
        name: t.accepted,
      }),
    );

    vi.mocked(getCurrentUserId).mockReturnValue(
      "different-student",
    );

    submitCv(t.upload);

    expect(
      await screen.findByText(t.errors.accountChanged),
    ).toBeTruthy();

    expect(requests("POST", CV_URL)).toHaveLength(0);
  });

  it("removes private content when the window regains focus after logout", async () => {
    currentDocument = { ...INITIAL_CV };
    summaryResult = READY;

    renderPage();

    await screen.findByText("Extracted Python skill");

    vi.mocked(getCurrentUserId).mockReturnValue(null);
    vi.mocked(getCurrentUserRole).mockReturnValue(null);

    fireEvent(window, new Event("focus"));

    expect(
      await screen.findByText(t.errors.accountChanged),
    ).toBeTruthy();

    expect(
      screen.queryByText("Extracted Python skill"),
    ).toBeNull();
  });

  it("blocks renewed upload attempts until stale consent is refreshed", async () => {
    uploadFailure = {
      status: 422,
      code: "cv_consent_outdated",
    };

    renderPage();

    await screen.findByText(t.noCv);

    selectPdf();

    fireEvent.click(
      screen.getByRole("checkbox", {
        name: t.accepted,
      }),
    );

    submitCv(t.upload);

    await screen.findByText(t.errors.consentOutdated);

    const checkbox = screen.getByRole("checkbox", {
      name: t.accepted,
    }) as HTMLInputElement;

    expect(checkbox.checked).toBe(false);

    expect(
      checkbox.matches(":disabled"),
    ).toBe(true);

    submitCv(t.upload);

    expect(requests("POST", CV_URL)).toHaveLength(1);

    uploadFailure = null;

    fireEvent.click(
      screen.getByRole("button", {
        name: t.refresh,
      }),
    );

    await screen.findByText(t.noCv);

    selectPdf();

    fireEvent.click(
      screen.getByRole("checkbox", {
        name: t.accepted,
      }),
    );

    submitCv(t.upload);

    await screen.findByText(t.uploaded);

    expect(requests("POST", CV_URL)).toHaveLength(2);
  });

  it("does not fetch or show a summary without a compatible consent disclosure", async () => {
    currentDocument = { ...INITIAL_CV };
    summaryResult = READY;

    consentFailure = {
      status: 503,
      code: "cv_consent_not_configured",
    };

    renderPage();

    await screen.findByText(t.noSummary);

    expect(
      screen.queryByText("Extracted Python skill"),
    ).toBeNull();

    expect(
      requests("GET", `${CV_URL}/summary`),
    ).toHaveLength(0);

    expect(
      screen.getByRole("button", {
        name: t.delete,
      }),
    ).toBeTruthy();
  });
});
