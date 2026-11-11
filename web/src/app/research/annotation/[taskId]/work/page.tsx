import { Suspense } from "react";
import { AnnotationWorkspacePage } from "@/components/annotation-workspace";
import { Loading } from "@/components/feedback";
export default async function Page({ params }: { params: Promise<{ taskId: string }> }) {
  const { taskId } = await params;
  return (
    <Suspense fallback={<Loading />}>
      <AnnotationWorkspacePage taskId={taskId} />
    </Suspense>
  );
}
