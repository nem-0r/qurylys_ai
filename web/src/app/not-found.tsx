"use client";
import { useI18n } from "@/components/i18n-provider";
import Link from "next/link";
import { Empty, PageHeading } from "@/components/feedback";
import { Button } from "@/components/ui/button";
export default function NotFound() {
  const { t } = useI18n();
  return (
    <>
      <PageHeading
        title={t.common.notFound}
        description={t.common.notFoundHint}
      />
      <Empty title="404">
        <Button asChild variant="outline">
          <Link href="/projects">{t.common.back}</Link>
        </Button>
      </Empty>
    </>
  );
}
