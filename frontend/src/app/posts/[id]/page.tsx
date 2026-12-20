// A question or discussion with its replies (WBS-9.1, UI-07). A link to any post opens its
// thread (`/posts/{thread}#post-{post}`, as the knowledge search of WBS-10.1 links).
// The view reads the route parameter, which is known only at request time: it renders
// inside this Suspense boundary.
import { Suspense } from "react";
import { PerUser } from "@/components/per-user";
import { ThreadPage } from "./view";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <PerUser>
        <ThreadPage />
      </PerUser>
    </Suspense>
  );
}
