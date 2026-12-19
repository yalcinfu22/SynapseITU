// A published opportunity (WBS-5.1, UI-05).
// The view reads the route parameter, which is known only at request time: Next.js prerenders
// the page around it and renders the view inside this Suspense boundary.
import { Suspense } from "react";
import { OpportunityPage } from "./view";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <OpportunityPage />
    </Suspense>
  );
}
