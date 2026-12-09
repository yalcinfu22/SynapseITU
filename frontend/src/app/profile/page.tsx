"use client";

import {
  useCallback,
  useEffect,
  useState,
} from "react";

import { Button } from "@/components/ui/button";

import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/states";

import { useLanguage } from "@/i18n/language-provider";

import {
  profileErrorKey,
  profileTexts,
  type ErrorKey,
} from "@/i18n/resources/profile";

import {
  getCurrentUserId,
  getCurrentUserRole,
} from "@/lib/current-user";

import {
  getProfile,
  isAccessError,
  type ProfileOut,
} from "@/lib/profile";

import { ProfileEditor } from "./profile-editor";
import { CvPanel } from "./cv-panel";

type AccessHandler = (
  error: unknown,
) => boolean;

function ProfilePanel({
  onAccessError,
}: {
  onAccessError: AccessHandler;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const [profile, setProfile] =
    useState<ProfileOut | null>(null);

  const [error, setError] =
    useState<ErrorKey | null>(null);

  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    void getProfile(controller.signal)
      .then((result) => {
        if (
          !controller.signal.aborted &&
          !onAccessError(undefined)
        ) {
          setProfile(result);
        }
      })
      .catch((failure: unknown) => {
        if (
          !controller.signal.aborted &&
          !onAccessError(failure)
        ) {
          setError(profileErrorKey(failure));
        }
      });

    return () => controller.abort();
  }, [revision, onAccessError]);

  if (error !== null) {
    return (
      <ErrorState message={t.errors[error]}>
        <Button
          variant="secondary"
          className="self-start"
          onClick={() => {
            setError(null);
            setRevision((previous) => previous + 1);
          }}
        >
          {t.retry}
        </Button>
      </ErrorState>
    );
  }

  if (profile === null) {
    return (
      <LoadingState message={t.loading} />
    );
  }

  return (
    <ProfileEditor
      initial={profile}
      onAccessError={onAccessError}
    />
  );
}

function ProfileWorkspace({
  userId,
}: {
  userId: string;
}) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const [accessError, setAccessError] =
    useState<ErrorKey | null>(null);

  const handleAccessError = useCallback(
    (error: unknown): boolean => {
      // Reject responses that arrive after an observed
      // account identity change.
      if (
        getCurrentUserId() !== userId ||
        getCurrentUserRole() !== "student"
      ) {
        setAccessError("accountChanged");
        return true;
      }

      if (isAccessError(error)) {
        setAccessError(profileErrorKey(error));
        return true;
      }

      return false;
    },
    [userId],
  );

  useEffect(() => {
    function checkSession() {
      handleAccessError(undefined);
    }

    window.addEventListener("focus", checkSession);
    window.addEventListener("pageshow", checkSession);
    document.addEventListener("visibilitychange", checkSession);

    return () => {
      window.removeEventListener("focus", checkSession);
      window.removeEventListener("pageshow", checkSession);
      document.removeEventListener("visibilitychange", checkSession);
    };
  }, [handleAccessError]);

  if (accessError !== null) {
    return (
      <EmptyState
        message={t.errors[accessError]}
      />
    );
  }

  return (
    <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <ProfilePanel
        onAccessError={handleAccessError}
      />

      <CvPanel
        onAccessError={handleAccessError}
      />
    </div>
  );
}

export default function ProfilePage() {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const userId = getCurrentUserId();
  const role = getCurrentUserRole();

  return (
    <main
      id="main-content"
      tabIndex={-1}
      className="mx-auto w-full min-w-0 max-w-6xl px-4 py-8 sm:px-6"
    >
      <header className="mb-6">
        <h1 className="text-2xl font-semibold sm:text-3xl">
          {t.title}
        </h1>

        <p className="mt-2 text-[var(--muted)]">
          {t.intro}
        </p>
      </header>

      {userId === null ? (
        <EmptyState
          message={t.errors.loginRequired}
        />
      ) : role !== "student" ? (
        <EmptyState
          message={t.errors.forbidden}
        />
      ) : (
        <ProfileWorkspace
          key={userId}
          userId={userId}
        />
      )}
    </main>
  );
}
