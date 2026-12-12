
"use client";

import { useEffect, useId, useRef } from "react";
import { useLanguage } from "@/i18n/language-provider";
import { commonTexts } from "@/i18n/resources/common";
import { Button } from "./button";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel,
  danger = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  const { language } = useLanguage();
  const t = commonTexts[language];

  const dialogRef = useRef<HTMLDialogElement>(null);

  const titleId = useId();
  const messageId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;

    if (!dialog) return;

    if (open && !dialog.open) {
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-describedby={messageId}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
      className="m-auto max-h-[90dvh] w-11/12 max-w-md overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--surface)] p-6 text-[var(--foreground)] shadow-xl backdrop:bg-black/50"
    >
      <h2
        id={titleId}
        className="text-xl font-semibold"
      >
        {title}
      </h2>

      <p
        id={messageId}
        className="mt-3 leading-relaxed text-[var(--muted)]"
      >
        {message}
      </p>

      <div className="mt-6 flex flex-wrap justify-end gap-3">
        <Button
          variant="secondary"
          onClick={onCancel}
        >
          {t.cancel}
        </Button>

        <Button
          variant={danger ? "danger" : "primary"}
          onClick={onConfirm}
        >
          {confirmLabel ?? t.confirm}
        </Button>
      </div>
    </dialog>
  );
}
