import { Suspense } from "react";
import { ReviewSessionsPage } from "@/components/review-session";
import { Loading } from "@/components/feedback";
export default function Page() {
  return <Suspense fallback={<Loading />}><ReviewSessionsPage /></Suspense>;
}
