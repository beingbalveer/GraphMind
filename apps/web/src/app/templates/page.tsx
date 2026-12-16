"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { CareerTemplatesView } from "@/components/templates/CareerTemplatesView";

function TemplatesPageContent() {
  const searchParams = useSearchParams();
  const initialTemplateId = searchParams.get("template") ?? undefined;
  return <CareerTemplatesView initialTemplateId={initialTemplateId} />;
}

export default function TemplatesPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-background text-foreground">
          <p role="status" className="text-sm text-foreground-muted">
            Loading career templates…
          </p>
        </div>
      }
    >
      <TemplatesPageContent />
    </Suspense>
  );
}
