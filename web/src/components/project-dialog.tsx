"use client";
import { useI18n } from "./i18n-provider";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { ApiProblem } from "./api-problem";
import { api } from "@/lib/api/client";

import { useWorkspace } from "./providers";
import { Dialog, DialogContent, DialogTrigger } from "./ui/dialog";
import { Button } from "./ui/button";
export function ProjectDialog() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const { setProjectId } = useWorkspace();
  const mutation = useMutation({
    mutationFn: api.createProject,
    onSuccess: async (project) => {
      await client.invalidateQueries({ queryKey: ["projects"] });
      setProjectId(project.id);
      setOpen(false);
    },
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus size={17} />
          {t.projects.new}
        </Button>
      </DialogTrigger>
      <DialogContent
        title={t.projects.createTitle}
        description={t.projects.createHelp}
      >
        <form
          className="form-stack"
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            mutation.mutate({
              name: String(data.get("name")).trim(),
              description: String(data.get("description")).trim(),
              allow_hosted_llm: false,
            });
          }}
        >
          <label>
            {t.common.name}
            <input
              name="name"
              pattern={".*\\S.*"}
              title={t.common.required}
              required
              maxLength={120}
              placeholder={t.projects.namePlaceholder}
            />
          </label>
          <label>
            {t.common.description}
            <textarea
              name="description"
              maxLength={2000}
              placeholder={t.projects.descriptionPlaceholder}
            />
          </label>
          <ApiProblem error={mutation.error} />
          <div className="dialog-actions">
            <Button
              type="button"
              variant="outline"
              onClick={() => setOpen(false)}
            >
              {t.common.cancel}
            </Button>
            <Button disabled={mutation.isPending}>
              {mutation.isPending ? t.common.loading : t.common.create}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
