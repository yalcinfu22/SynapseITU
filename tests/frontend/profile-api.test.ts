import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";

import {
  createProfileApi,
  fieldHasError,
  parseTerms,
} from "@/lib/profile";

import { profileTestTransport } from "./profile-test-transport";

const { deleteCv, getCv, getCvConsent, getCvSummary, getProfile, updateProfile, uploadCv } = createProfileApi(profileTestTransport);

const VERSION = "a".repeat(64);

const EMPTY_PROFILE = {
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

function errorResponse(
  status: number,
  code: string,
): Response {
  return json(
    {
      error: {
        code,
        message: "Synthetic private server detail.",
      },
    },
    status,
  );
}

let fetchMock: ReturnType<typeof vi.fn>;

beforeEach(() => {
  fetchMock = vi.fn();

  vi.stubGlobal("fetch", fetchMock);

  vi.stubEnv(
    "NEXT_PUBLIC_API_BASE_URL",
    "http://api.test",
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("private profile API", () => {
  it("loads the current profile without browser caching", async () => {
    fetchMock.mockResolvedValue(
      json(EMPTY_PROFILE),
    );

    expect(await getProfile()).toEqual(
      EMPTY_PROFILE,
    );

    const [url, init] = fetchMock.mock.calls[0];

    expect(url).toBe(
      "http://api.test/profiles/me",
    );

    expect(init.credentials).toBe("omit");
    expect(init.cache).toBe("no-store");
    expect(init.headers.get("Accept")).toBe(
      "application/json",
    );
  });

  it("patches only the supplied section", async () => {
    fetchMock.mockResolvedValue(
      json({
        ...EMPTY_PROFILE,
        skills: ["Python"],
      }),
    );

    await updateProfile({
      skills: ["Python"],
    });

    const [url, init] = fetchMock.mock.calls[0];

    expect(url).toBe(
      "http://api.test/profiles/me",
    );

    expect(init.method).toBe("PATCH");

    expect(JSON.parse(init.body)).toEqual({
      skills: ["Python"],
    });

    expect(
      init.headers.get("Content-Type"),
    ).toBe("application/json");
  });

  it("preserves explicit empty sections", async () => {
    fetchMock.mockResolvedValue(
      json(EMPTY_PROFILE),
    );

    await updateProfile({
      education: [],
    });

    const [, init] = fetchMock.mock.calls[0];

    expect(JSON.parse(init.body)).toEqual({
      education: [],
    });
  });

  it("retains structured validation field paths", async () => {
    fetchMock.mockResolvedValue(
      json(
        {
          error: {
            code: "validation_failed",
            message: "Private backend detail.",
            fields: [
              {
                field: "education.0.grade",
                code: "value_error",
                message: "Sensitive validation detail.",
              },
            ],
          },
        },
        422,
      ),
    );

    await expect(
      updateProfile({ education: [] }),
    ).rejects.toMatchObject({
      status: 422,
      code: "validation_failed",
      fieldErrors: [{ field: "education.0.grade", code: "invalid_field" }],
    });
  });

  it("distinguishes a missing CV from infrastructure failures", async () => {
    fetchMock.mockResolvedValueOnce(
      errorResponse(404, "cv_not_found"),
    );

    expect(await getCv()).toBeNull();

    fetchMock.mockResolvedValueOnce(
      errorResponse(503, "cv_unavailable"),
    );

    await expect(getCv()).rejects.toMatchObject({
      status: 503,
      code: "cv_unavailable",
    });
  });

  it("does not treat an unknown 404 as a missing CV", async () => {
    fetchMock.mockResolvedValue(
      errorResponse(404, "not_found"),
    );

    await expect(getCv()).rejects.toMatchObject({
      status: 404,
      code: "not_found",
    });
  });

  it("loads the authoritative consent disclosure", async () => {
    const disclosure = {
      consent_version: VERSION,
      external_services: ["Example recipient"],
    };

    fetchMock.mockResolvedValue(
      json(disclosure),
    );

    expect(await getCvConsent()).toEqual(
      disclosure,
    );

    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://api.test/profiles/me/cv/consent",
    );
  });

  it("uploads exactly the PDF and consent fields", async () => {
    fetchMock.mockResolvedValue(
      json({ id: "synthetic-document" }, 201),
    );

    const file = new File(
      ["%PDF-1.7"],
      "synthetic.pdf",
      {
        type: "application/pdf",
      },
    );

    await uploadCv(file, VERSION, true);

    const [url, init] = fetchMock.mock.calls[0];

    expect(url).toBe(
      "http://api.test/profiles/me/cv",
    );

    expect(init.method).toBe("POST");

    const body = init.body as FormData;

    expect(
      Array.from(body.keys()).sort(),
    ).toEqual([
      "accepted",
      "consent_version",
      "file",
    ]);

    expect(body.get("accepted")).toBe("true");

    expect(
      body.get("consent_version"),
    ).toBe(VERSION);

    expect(
      (body.get("file") as File).name,
    ).toBe("synthetic.pdf");

    expect(
      init.headers.has("Content-Type"),
    ).toBe(false);
  });

  it("handles deletion without attempting JSON parsing", async () => {
    fetchMock.mockResolvedValue(
      new Response(null, { status: 204 }),
    );

    await expect(deleteCv()).resolves.toBeUndefined();

    const [url, init] = fetchMock.mock.calls[0];

    expect(url).toBe(
      "http://api.test/profiles/me/cv",
    );

    expect(init.method).toBe("DELETE");
  });

  it("preserves ready empty summaries and missing summaries", async () => {
    const ready = {
      status: "ready",
      summary: {
        skills: [],
        interests: [],
      },
    };

    fetchMock.mockResolvedValueOnce(
      json(ready),
    );

    expect(await getCvSummary()).toEqual(ready);

    fetchMock.mockResolvedValueOnce(
      errorResponse(404, "cv_not_found"),
    );

    expect(await getCvSummary()).toBeNull();
  });

  it("passes cancellation signals through to fetch", async () => {
    const controller = new AbortController();

    fetchMock.mockResolvedValue(
      json(EMPTY_PROFILE),
    );

    await getProfile(controller.signal);

    expect(
      fetchMock.mock.calls[0][1].signal,
    ).toBe(controller.signal);
  });
});

describe("profile field helpers", () => {
  it("matches nested validation paths without unrelated prefixes", () => {
    const fields = [
      {
        field: "skills.0",
        code: "value_error",
      },
      {
        field: "education.1.grade",
        code: "value_error",
      },
    ];

    expect(
      fieldHasError(fields, "skills"),
    ).toBe(true);

    expect(
      fieldHasError(fields, "education.1.grade"),
    ).toBe(true);

    expect(
      fieldHasError(fields, "education.0"),
    ).toBe(false);

    expect(
      fieldHasError(fields, "skill"),
    ).toBe(false);
  });

  it("converts multiline fields into nonblank terms", () => {
    expect(
      parseTerms(
        " Python \n\nPostgreSQL\r\n Machine learning ",
      ),
    ).toEqual([
      "Python",
      "PostgreSQL",
      "Machine learning",
    ]);

    expect(parseTerms(" \n ")).toEqual([]);
  });
});
