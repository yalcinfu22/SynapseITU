import { AdminUniversityImport } from "@/components/admin-university-import";

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<{ run?: string | string[] }>;
}) {
  const { run } = await searchParams;
  const initialRunId = typeof run === "string" &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(run)
    ? run : undefined;
  return <AdminUniversityImport key={initialRunId} initialRunId={initialRunId} />;
}
