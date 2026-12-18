"use client";

// /verify?token=... : the link of the verification e-mail (WBS-1.2; US-04, FR-02).
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { VerifyView } from "./verify-view";

function FromLink() {
  return <VerifyView token={useSearchParams().get("token")} />;
}

export default function VerifyPage() {
  // Next.js needs a Suspense boundary around useSearchParams.
  return (
    <Suspense>
      <FromLink />
    </Suspense>
  );
}
