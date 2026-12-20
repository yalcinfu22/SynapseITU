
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
      className="dialog-panel"
    >
      <h2 id={titleId} className="dialog-head">
        {title}
      </h2>

      <p id={messageId} className="dialog-body text-[var(--muted)]">
        {message}
      </p>

      <div className="dialog-actions">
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
