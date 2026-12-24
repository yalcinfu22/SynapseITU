"use client";

import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";

import { useProfileApi } from "./use-profile-api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { FormField } from "@/components/ui/form-field";
import { StatusBadge } from "@/components/ui/status-badge";

import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui/states";

import { useLanguage } from "@/i18n/language-provider";
import { formatDateTime } from "@/lib/format-date";

import {
  profileErrorKey,
  profileTexts,
  type ErrorKey,
} from "@/i18n/resources/profile";

import {
  MAX_CV_BYTES,
  type CvConsentDisclosure,
  type CvDocument,
  type CvSummaryResult,
} from "@/lib/profile";

interface CvSnapshot {
  document: CvDocument | null;
  consent: CvConsentDisclosure | null;
  summary: CvSummaryResult | null;

  documentError: ErrorKey | null;
  consentError: ErrorKey | null;
  summaryError: ErrorKey | null;
}

type Mutation = "upload" | "delete";

type Notice = "uploaded" | "deleted";

interface CvPanelProps {
  onAccessError: (error: unknown) => boolean;
}

export function CvPanel({
  onAccessError,
}: CvPanelProps) {
  const { language } = useLanguage();
  const t = profileTexts[language];

  const { deleteCv, getCv, getCvConsent, getCvSummary, uploadCv } = useProfileApi();
  const locale = language === "tr" ? "tr-TR" : "en-GB";

  const [snapshot, setSnapshot] =
    useState<CvSnapshot | null>(null);

  const [revision, setRevision] = useState(0);

  const [file, setFile] = useState<File | null>(null);
  const [accepted, setAccepted] = useState(false);
  const [consentStale, setConsentStale] = useState(false);

  const [mutation, setMutation] =
    useState<Mutation | null>(null);

  const [error, setError] =
    useState<ErrorKey | null>(null);

  const [notice, setNotice] =
    useState<Notice | null>(null);

  const [confirmDelete, setConfirmDelete] =
    useState(false);

  const active = useRef<AbortController | null>(null);

  const busy = mutation !== null;

  useEffect(() => {
    return () => {
      active.current?.abort();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      const [documentResult, consentResult] =
        await Promise.allSettled([
          getCv(controller.signal),
          getCvConsent(controller.signal),
        ]);

      if (controller.signal.aborted) return;

      for (const result of [
        documentResult,
        consentResult,
      ]) {
        if (
          result.status === "rejected" &&
          onAccessError(result.reason)
        ) {
          return;
        }
      }

      const next: CvSnapshot = {
        document:
          documentResult.status === "fulfilled"
            ? documentResult.value
            : null,

        consent:
          consentResult.status === "fulfilled"
            ? consentResult.value
            : null,

        summary: null,

        documentError:
          documentResult.status === "rejected"
            ? profileErrorKey(documentResult.reason)
            : null,

        consentError:
          consentResult.status === "rejected"
            ? profileErrorKey(consentResult.reason)
            : null,

        summaryError: null,
      };

      if (
        next.document !== null &&
        next.consent !== null &&
        next.document.consent_version ===
          next.consent.consent_version
      ) {
        try {
          next.summary = await getCvSummary(
            controller.signal,
          );
        } catch (failure) {
          if (controller.signal.aborted) return;

          if (onAccessError(failure)) return;

          next.summaryError = profileErrorKey(failure);
        }
      }

      if (
        !controller.signal.aborted &&
        !onAccessError(undefined)
      ) {
        setSnapshot(next);
      }
    }

    void load();

    return () => controller.abort();
  }, [revision, onAccessError, getCv, getCvConsent, getCvSummary]);

  function refresh() {
    setSnapshot(null);
    setConsentStale(false);
    setFile(null);
    setAccepted(false);
    setError(null);
    setConfirmDelete(false);

    setRevision((previous) => previous + 1);
  }

  function selectFile(
    selected: File | null,
  ) {
    setFile(null);
    setAccepted(false);
    setError(null);
    setNotice(null);

    if (selected === null) return;

    if (selected.size === 0) {
      setError("emptyFile");
      return;
    }

    if (selected.size > MAX_CV_BYTES) {
      setError("tooLarge");
      return;
    }

    setFile(selected);
  }

  async function submitUpload(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    if (onAccessError(undefined)) return;

    if (
      active.current ||
      consentStale ||
      snapshot?.consent == null ||
      snapshot.documentError !== null ||
      file === null ||
      !accepted
    ) {
      return;
    }

    const controller = new AbortController();

    active.current = controller;

    setMutation("upload");
    setNotice(null);
    setError(null);

    try {
      await uploadCv(
        file,
        snapshot.consent.consent_version,
        accepted,
        controller.signal,
      );

      if (
        !controller.signal.aborted &&
        !onAccessError(undefined)
      ) {
        setNotice("uploaded");

        refresh();
      }
    } catch (failure) {
      if (
        !controller.signal.aborted &&
        !onAccessError(failure)
      ) {
        const key = profileErrorKey(failure);

        setError(key);

        if (key === "consentOutdated") {
          setConsentStale(true);
        }

        if (
          key === "consentOutdated" ||
          key === "consentRequired"
        ) {
          setAccepted(false);
        }
      }
    } finally {
      active.current = null;

      if (!controller.signal.aborted) {
        setMutation(null);
      }
    }
  }

  async function confirmRemoval() {
    if (onAccessError(undefined)) return;

    if (
      active.current ||
      snapshot?.document == null
    ) {
      return;
    }

    setConfirmDelete(false);

    const controller = new AbortController();

    active.current = controller;

    setMutation("delete");
    setError(null);
    setNotice(null);

    try {
      await deleteCv(controller.signal);

      if (
        !controller.signal.aborted &&
        !onAccessError(undefined)
      ) {
        setNotice("deleted");

        refresh();
      }
    } catch (failure) {
      if (
        !controller.signal.aborted &&
        !onAccessError(failure)
      ) {
        setError(profileErrorKey(failure));
      }
    } finally {
      active.current = null;

      if (!controller.signal.aborted) {
        setMutation(null);
      }
    }
  }

  const document = snapshot?.document ?? null;
  const consent = snapshot?.consent ?? null;
  const summary = snapshot?.summary ?? null;

  const obsoleteConsent =
    document !== null &&
    consent !== null &&
    document.consent_version !== consent.consent_version;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card as="section">
        <h2 className="text-lg font-semibold">
          {t.cv}
        </h2>

        <p className="mt-1 text-sm text-[var(--muted)]">
          {t.cvIntro}
        </p>

        {notice && (
          <p
            role="status"
            className="mt-4 rounded-lg bg-[var(--success-background)] p-3 text-[var(--success-foreground)]"
          >
            {t[notice]}
          </p>
        )}

        <div className="mt-4">
          {snapshot === null ? (
            <LoadingState message={t.cvLoading} />
          ) : (
            <div className="flex flex-col gap-4">
              {snapshot.documentError ? (
                <ErrorState
                  message={
                    t.errors[snapshot.documentError]
                  }
                />
              ) : document === null ? (
                <EmptyState message={t.noCv} />
              ) : (
                <div className="rounded-lg border border-[var(--border)] p-3">
                  <h3 className="font-semibold">
                    {t.currentCv}
                  </h3>

                  <dl className="mt-3 grid gap-2 text-sm">
                    <div>
                      <dt className="font-medium">
                        {t.uploadedAt}
                      </dt>

                      <dd>
                        <time dateTime={document.uploaded_at}>
                          {formatDateTime(document.uploaded_at, language)}
                        </time>
                      </dd>
                    </div>

                    <div>
                      <dt className="font-medium">
                        {t.fileSize}
                      </dt>

                      <dd>
                        {new Intl.NumberFormat(
                          locale,
                        ).format(document.size_bytes)}{" "}
                        B
                      </dd>
                    </div>
                  </dl>

                  <Button
                    variant="danger"
                    className="mt-4"
                    disabled={busy}
                    busy={mutation === "delete"}
                    onClick={() => setConfirmDelete(true)}
                  >
                    {mutation === "delete"
                      ? t.deleting
                      : t.delete}
                  </Button>
                </div>
              )}

              {obsoleteConsent && (
                <p
                  role="status"
                  className="rounded-lg bg-[var(--warning-background)] p-3 text-sm text-[var(--warning-foreground)]"
                >
                  {t.oldConsent}
                </p>
              )}

              <div className="border-t border-[var(--border)] pt-4">
                <h3 className="font-semibold">
                  {t.consent}
                </h3>

                {snapshot.consentError ? (
                  <div className="mt-3">
                    <ErrorState
                      message={
                        t.errors[snapshot.consentError]
                      }
                    />
                  </div>
                ) : consent !== null ? (
                  <form
                    onSubmit={submitUpload}
                    className="mt-3 flex flex-col gap-4"
                  >
                    <fieldset
                      disabled={
                        busy ||
                        consentStale ||
                        snapshot.documentError !== null
                      }
                      className="flex min-w-0 flex-col gap-4"
                    >
                      <legend className="sr-only">
                        {t.consent}
                      </legend>

                      <p className="text-sm leading-relaxed">
                        {t.consentIntro}
                      </p>

                      {consent.external_services.length > 0 ? (
                        <div className="rounded-lg border border-[var(--border)] p-3">
                          <p className="text-sm font-semibold">
                            {t.externalServices}
                          </p>

                          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                            {consent.external_services.map(
                              (service, index) => (
                                <li key={index}>
                                  {service}
                                </li>
                              ),
                            )}
                          </ul>
                        </div>
                      ) : (
                        <p className="rounded-lg border border-[var(--border)] p-3 text-sm">
                          {t.localOnly}
                        </p>
                      )}

                      <details className="text-sm text-[var(--muted)]">
                        <summary className="cursor-pointer">
                          {t.consentVersion}
                        </summary>

                        <code className="mt-2 block break-all">
                          {consent.consent_version}
                        </code>
                      </details>

                      <FormField
                        id="profile-cv-file"
                        label={t.selectFile}
                        type="file"
                        accept=".pdf,application/pdf"
                        hint={t.fileHint}
                        required
                        onChange={(event) =>
                          selectFile(
                            event.target.files?.[0] ?? null,
                          )
                        }
                        error={
                          error === "tooLarge" ||
                          error === "emptyFile"
                            ? t.errors[error]
                            : undefined
                        }
                      />

                      <label className="flex min-h-11 cursor-pointer items-start gap-3 rounded-lg border border-[var(--border)] p-3 text-sm">
                        <input
                          type="checkbox"
                          checked={accepted}
                          onChange={(event) =>
                            setAccepted(event.target.checked)
                          }
                          className="mt-1 size-5 shrink-0 accent-[var(--primary)]"
                        />

                        <span>{t.accepted}</span>
                      </label>

                      {document !== null && (
                        <p className="text-sm text-[var(--muted)]">
                          {t.replacementHint}
                        </p>
                      )}

                      <Button
                        type="submit"
                        busy={mutation === "upload"}
                        disabled={
                          busy ||
                          consentStale ||
                          file === null ||
                          !accepted
                        }
                        className="self-start"
                      >
                        {mutation === "upload"
                          ? t.uploading
                          : document !== null
                            ? t.replace
                            : t.upload}
                      </Button>
                    </fieldset>
                  </form>
                ) : null}
              </div>

              {error && (
                <ErrorState
                  message={t.errors[error]}
                />
              )}

              <Button
                variant="secondary"
                disabled={busy}
                className="self-start"
                onClick={() => {
                  setNotice(null);
                  refresh();
                }}
              >
                {t.refresh}
              </Button>
            </div>
          )}
        </div>
      </Card>

      {snapshot !== null &&
        snapshot.documentError === null &&
        document !== null && (
          <Card as="section">
            <h2 className="text-lg font-semibold">
              {t.summary}
            </h2>

            <div className="mt-3">
              {snapshot.summaryError ? (
                <ErrorState
                  message={
                    t.errors[snapshot.summaryError]
                  }
                />
              ) : obsoleteConsent ? (
                <p className="text-sm text-[var(--muted)]">
                  {t.oldConsent}
                </p>
              ) : consent === null || summary === null ? (
                <EmptyState message={t.noSummary} />
              ) : summary.status === "pending" ? (
                <div className="flex flex-col items-start gap-3">
                  <StatusBadge tone="warning">
                    {t.pending}
                  </StatusBadge>

                  <p className="text-sm text-[var(--muted)]">
                    {t.pendingHint}
                  </p>

                  <Button
                    variant="secondary"
                    disabled={busy}
                    onClick={() => {
                      setNotice(null);
                      refresh();
                    }}
                  >
                    {t.refresh}
                  </Button>
                </div>
              ) : summary.status === "unsupported" || summary.status === "exhausted" ? (
                <div role="status" className="flex flex-col items-start gap-3">
                  <StatusBadge tone="warning">
                    {t.summaryUnavailable}
                  </StatusBadge>

                  <p className="text-sm text-[var(--muted)]">
                    {summary.status === "unsupported" ? t.unsupportedSummaryHint : t.exhaustedSummaryHint}
                  </p>
                </div>
              ) : (
                <div className="flex flex-col items-start gap-4">
                  <StatusBadge tone="success">
                    {t.ready}
                  </StatusBadge>

                  <div className="w-full">
                    <h3 className="font-semibold">
                      {t.skills}
                    </h3>

                    {summary.summary.skills.length > 0 ? (
                      <ul className="mt-2 flex flex-wrap gap-2">
                        {summary.summary.skills.map(
                          (skill, index) => (
                            <li key={index}>
                              <StatusBadge>
                                {skill}
                              </StatusBadge>
                            </li>
                          ),
                        )}
                      </ul>
                    ) : (
                      <p className="mt-1 text-sm text-[var(--muted)]">
                        {t.emptySkills}
                      </p>
                    )}
                  </div>

                  <div className="w-full">
                    <h3 className="font-semibold">
                      {t.interests}
                    </h3>

                    {summary.summary.interests.length > 0 ? (
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                        {summary.summary.interests.map(
                          (interest, index) => (
                            <li key={index}>
                              {interest}
                            </li>
                          ),
                        )}
                      </ul>
                    ) : (
                      <p className="mt-1 text-sm text-[var(--muted)]">
                        {t.emptyInterests}
                      </p>
                    )}
                  </div>

                  {(summary.summary.highlights ||
                    (summary.summary.inferred_interests?.length ?? 0) > 0) && (
                    <div className="w-full border-t border-[var(--border)] pt-4">
                      <StatusBadge>
                        {t.aiGenerated}
                      </StatusBadge>

                      <p className="mt-2 text-sm text-[var(--muted)]">
                        {t.aiGeneratedHint}
                      </p>

                      {summary.summary.highlights ? (
                        <>
                          <h3 className="mt-3 font-semibold">
                            {t.highlights}
                          </h3>

                          <p className="mt-1 text-sm">
                            {summary.summary.highlights}
                          </p>
                        </>
                      ) : null}

                      {summary.summary.inferred_interests?.length ? (
                        <>
                          <h3 className="mt-3 font-semibold">
                            {t.inferredInterests}
                          </h3>

                          <ul className="mt-2 flex flex-wrap gap-2">
                            {summary.summary.inferred_interests.map(
                              (interest) => (
                                <li key={interest}>
                                  <StatusBadge>
                                    {interest}
                                  </StatusBadge>
                                </li>
                              ),
                            )}
                          </ul>
                        </>
                      ) : null}
                    </div>
                  )}
                </div>
              )}
            </div>
          </Card>
        )}

      <ConfirmDialog
        open={confirmDelete}
        title={t.deleteTitle}
        message={t.deleteMessage}
        confirmLabel={t.delete}
        danger
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() => void confirmRemoval()}
      />
    </div>
  );
}
