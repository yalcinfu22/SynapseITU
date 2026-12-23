// Questions & Discussions boards (WBS-9.1, UI-07). `?opportunity=<id>` or `?institution=<id>`
// selects that board; without either, the general board. The view reads the query in the
// browser, so it renders inside a Suspense boundary (as /verify does).
import { Suspense } from "react";
import { PerUser } from "@/components/per-user";
import { BoardPage } from "./view";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <PerUser>
        <BoardPage />
      </PerUser>
    </Suspense>
  );
}
