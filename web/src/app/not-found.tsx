import Link from "next/link";
import { Empty, PageHeading } from "@/components/feedback";
import { Button } from "@/components/ui/button";
import { ru } from "@/lib/i18n";
export default function NotFound() {
  return (
    <>
      <PageHeading
        title={ru.common.notFound}
        description={ru.common.notFoundHint}
      />
      <Empty title="404">
        <Button asChild variant="outline">
          <Link href="/projects">{ru.common.back}</Link>
        </Button>
      </Empty>
    </>
  );
}
