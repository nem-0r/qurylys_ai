"use client";
import { useI18n } from "./i18n-provider";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { ApiProblem } from "./api-problem";
import { api } from "@/lib/api/client";
import type { Project, ProjectCreate } from "@/lib/api/types";

import { useWorkspace } from "./providers";
import { Dialog, DialogContent, DialogTrigger } from "./ui/dialog";
import { Button } from "./ui/button";
export function ProjectDialog() {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const sending = useRef(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const client = useQueryClient();
  const { setProjectId } = useWorkspace();
  const mutation = useMutation({
    mutationFn: (input: ProjectCreate) => api.createProject(input),
    retry: false,
    onSuccess: async (project) => {
      // A confirmed POST stays successful even when refreshing the list fails.
      // Cancel a pre-creation read before inserting the authoritative receipt.
      await client.cancelQueries({ queryKey: ["projects"] });
      const remember = () => client.setQueryData<Project[]>(["projects"], (items = []) =>
        [project, ...items.filter((item) => item.id !== project.id)]);
      client.setQueryData(["project", project.id], project);
      remember();
      try {
        await client.invalidateQueries({ queryKey: ["projects"] });
      } catch {
        // The created project is usable from its receipt; do not invite another POST.
      }
      client.setQueryData<Project[]>(["projects"], (items = []) =>
        items.some((item) => item.id === project.id) ? items : [project, ...items]);
      if (mounted.current) {
        setProjectId(project.id);
        setOpen(false);
      }
    },
    onSettled: () => { sending.current = false; },
  });
  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (sending.current) return;
      if (next) mutation.reset();
      setOpen(next);
    }}>
      <DialogTrigger asChild>
        <Button>
          <Plus size={17} />
          {t.projects.new}
        </Button>
      </DialogTrigger>
      <DialogContent
        title={t.projects.createTitle}
        description={t.projects.createHelp}
        dismissible={!mutation.isPending}
      >
        <form
          className="form-stack"
          aria-busy={mutation.isPending}
          onSubmit={(e) => {
            e.preventDefault();
            if (sending.current || !e.currentTarget.reportValidity()) return;
            const data = new FormData(e.currentTarget);
            sending.current = true;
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
              disabled={mutation.isPending}
              maxLength={120}
              placeholder={t.projects.namePlaceholder}
            />
          </label>
          <label>
            {t.common.description}
            <textarea
              name="description"
              disabled={mutation.isPending}
              maxLength={2000}
              placeholder={t.projects.descriptionPlaceholder}
            />
          </label>
          <ApiProblem error={mutation.error} />
          <div className="dialog-actions">
            <Button
              type="button"
              variant="outline"
              disabled={mutation.isPending}
              onClick={() => { if (!sending.current) setOpen(false); }}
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
