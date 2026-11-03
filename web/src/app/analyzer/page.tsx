import { Suspense } from "react";
import { AnalyzerPage } from "@/components/analyzer-page";
import { Loading } from "@/components/feedback";
export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <AnalyzerPage />
    </Suspense>
  );
}
