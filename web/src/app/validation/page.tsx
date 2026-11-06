import { ValidationPage } from "@/components/validation-page";
export default async function Page({ searchParams }: { searchParams: Promise<{ project?: string; finding?: string }> }) {
  const params = await searchParams;
  return <ValidationPage projectId={params.project} findingId={params.finding} />;
}
