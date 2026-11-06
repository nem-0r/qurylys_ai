"use client";
import { useI18n } from "./i18n-provider";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { ApiProblem } from "./api-problem";
import { api } from "@/lib/api/client";
import type { Project, ProjectCreate, ProjectPatch } from "@/lib/api/types";

import { useWorkspace } from "./providers";
import { Dialog, DialogContent, DialogTrigger } from "./ui/dialog";
import { Button } from "./ui/button";
export const projectManagementCopy = (locale: string) => locale === "kk" ? {
  edit: "Өңдеу", save: "Сақтау", settings: "Жоба параметрлері", hosted: "Hosted модельдерге рұқсат беру",
  hostedHelp: "Тек осы жоба үшін сыртқы модельдерге рұқсат. Әдепкіде өшірулі.",
  archive: "Мұрағаттау", restore: "Қалпына келтіру", archived: "Мұрағатта", active: "Белсенді", all: "Барлығы",
  filter: "Жобалар күйі", archiveTitle: "Жобаны мұрағаттау?", restoreTitle: "Жобаны қалпына келтіру?",
  archiveHelp: "Жоба белсенді тізімнен жасырылады. Құжаттар мен тарих сақталады және қолжетімді болады.",
  restoreHelp: "Жоба белсенді тізімге қайтарылады.",
} : {
  edit: "Изменить", save: "Сохранить", settings: "Настройки проекта", hosted: "Разрешить hosted-модели",
  hostedHelp: "Разрешение на внешние модели только для этого проекта. По умолчанию выключено.",
  archive: "Архивировать", restore: "Восстановить", archived: "В архиве", active: "Активные", all: "Все",
  filter: "Состояние проектов", archiveTitle: "Архивировать проект?", restoreTitle: "Восстановить проект?",
  archiveHelp: "Проект будет скрыт из активного списка. Документы и история сохранятся и останутся доступны.",
  restoreHelp: "Проект вернётся в активный список.",
};

function rememberProject(client: QueryClient, project: Project) {
  client.setQueryData(["project", project.id], project);
  for (const [key, items] of client.getQueriesData<Project[]>({ queryKey: ["projects"] })) {
    const mode = key[1] ?? "active";
    const visible = mode === "all" || (mode === "archived") === !!project.archived_at;
    const others = (items ?? []).filter((item) => item.id !== project.id);
    client.setQueryData(key, visible ? [project, ...others].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id)) : others);
  }
}

export function ProjectDialog({ project }: { project?: Project }) {
  const { t, locale } = useI18n();
  const copy = projectManagementCopy(locale);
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
    mutationFn: (input: ProjectPatch) => project ? api.updateProject(project.id, input) : api.createProject(input as ProjectCreate),
    retry: false,
    onSuccess: async (receipt) => {
      if (project) {
        await client.cancelQueries({ queryKey: ["projects"] });
        rememberProject(client, receipt);
        try { await client.invalidateQueries({ queryKey: ["projects"] }); } catch { /* receipt stays valid */ }
        rememberProject(client, receipt);
        if (mounted.current) setOpen(false);
        return;
      }
      const created = receipt;
      // A confirmed POST stays successful even when refreshing the list fails.
      // Cancel a pre-creation read before inserting the authoritative receipt.
      await client.cancelQueries({ queryKey: ["projects"] });
      const remember = () => client.setQueryData<Project[]>(["projects"], (items = []) =>
        [created, ...items.filter((item) => item.id !== created.id)]);
      client.setQueryData(["project", created.id], created);
      remember();
      try {
        await client.invalidateQueries({ queryKey: ["projects"] });
      } catch {
        // The created project is usable from its receipt; do not invite another POST.
      }
      client.setQueryData<Project[]>(["projects"], (items = []) =>
        items.some((item) => item.id === created.id) ? items : [created, ...items]);
      if (mounted.current) {
        setProjectId(created.id);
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
        <Button variant={project ? "outline" : "default"}>
          {!project && <Plus size={17} />}
          {project ? copy.edit : t.projects.new}
        </Button>
      </DialogTrigger>
      <DialogContent
        title={project ? copy.settings : t.projects.createTitle}
        description={project ? project.name : t.projects.createHelp}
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
            const input: ProjectCreate = {
              name: String(data.get("name")).trim(),
              description: String(data.get("description")).trim() || (project ? null : ""),
              allow_hosted_llm: data.get("allow_hosted_llm") === "on",
            };
            const patch = project ? Object.fromEntries(Object.entries(input).filter(([key, value]) => project[key as keyof ProjectCreate] !== value)) : input;
            if (project && Object.keys(patch).length === 0) { sending.current = false; setOpen(false); return; }
            mutation.mutate(patch);
          }}
        >
          <label>
            {t.common.name}
            <input
              name="name"
              defaultValue={project?.name}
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
              defaultValue={project?.description ?? ""}
              disabled={mutation.isPending}
              maxLength={2000}
              placeholder={t.projects.descriptionPlaceholder}
            />
          </label>
          <label><input type="checkbox" name="allow_hosted_llm" defaultChecked={project?.allow_hosted_llm ?? false} disabled={mutation.isPending} /> {copy.hosted}
            <span className="small muted">{copy.hostedHelp}</span>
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
              {mutation.isPending ? t.common.loading : project ? copy.save : t.common.create}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}


export function ProjectArchiveDialog({ project }: { project: Project }) {
  const { locale, t } = useI18n();
  const copy = projectManagementCopy(locale);
  const archived = !!project.archived_at;
  const [open, setOpen] = useState(false);
  const sending = useRef(false);
  const client = useQueryClient();
  const { projectId, setProjectId } = useWorkspace();
  const selection = useRef(projectId);
  const mounted = useRef(false);
  useEffect(() => { selection.current = projectId; }, [projectId]);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const mutation = useMutation({
    mutationFn: () => api.archiveProject(project.id, !archived), retry: false,
    onSuccess: async (receipt) => {
      await client.cancelQueries({ queryKey: ["projects"] });
      rememberProject(client, receipt);
      if (mounted.current && receipt.archived_at && selection.current === receipt.id) {
        setProjectId(client.getQueryData<Project[]>(["projects"])?.[0]?.id ?? "");
      }
      try { await client.invalidateQueries({ queryKey: ["projects"] }); } catch { /* receipt stays valid */ }
      rememberProject(client, receipt);
      if (mounted.current) setOpen(false);
    },
    onSettled: () => { sending.current = false; },
  });
  return <Dialog open={open} onOpenChange={(next) => {
    if (sending.current) return;
    if (next) mutation.reset();
    setOpen(next);
  }}>
    <DialogTrigger asChild><Button variant="outline">{archived ? copy.restore : copy.archive}</Button></DialogTrigger>
    <DialogContent title={archived ? copy.restoreTitle : copy.archiveTitle} description={archived ? copy.restoreHelp : copy.archiveHelp} dismissible={!mutation.isPending}>
      <p>{project.name}</p><ApiProblem error={mutation.error} />
      <div className="dialog-actions"><Button variant="outline" disabled={mutation.isPending} onClick={() => { if (!sending.current) setOpen(false); }}>{t.common.cancel}</Button>
      <Button disabled={mutation.isPending} onClick={() => { if (sending.current) return; sending.current = true; mutation.mutate(); }}>{mutation.isPending ? t.common.loading : archived ? copy.restore : copy.archive}</Button></div>
    </DialogContent>
  </Dialog>;
}
