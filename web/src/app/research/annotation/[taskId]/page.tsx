import { AnnotationTaskPage } from "@/components/annotation-task";
export default async function Page({ params }: { params: Promise<{ taskId: string }> }) {
  const { taskId } = await params;
  return <AnnotationTaskPage taskId={taskId} />;
}
