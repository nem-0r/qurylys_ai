"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import type { ProjectArchiveFilter } from "@/lib/api/types";
import { useState } from "react";
import { ArrowRight, FolderKanban, Search } from "lucide-react";
import { useWorkspace } from "./providers";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { ProjectDialog, ProjectArchiveDialog, projectManagementCopy } from "./project-dialog";
import { Badge } from "./ui/badge";
export function ProjectsPage() {
  const { t, formatLocale, locale } = useI18n();
  const workspace = useWorkspace();
  const [archiveFilter, setArchiveFilter] = useState<ProjectArchiveFilter>("active");
  const query = useQuery({ queryKey: ["projects", archiveFilter], queryFn: () => api.listProjects(archiveFilter), enabled: archiveFilter !== "active" });
  const { projects, isPending, isError, refetch } = archiveFilter === "active" ? workspace : { projects: query.data ?? [], isPending: query.isPending, isError: query.isError, refetch: query.refetch };
  const copy = projectManagementCopy(locale);
  const [search, setSearch] = useState("");
  const filtered = projects.filter((p) =>
    p.name.toLowerCase().includes(search.toLowerCase()),
  );
  return (
    <>
      <PageHeading
        eyebrow={t.product}
        title={t.projects.title}
        description={t.projects.subtitle}
        action={<ProjectDialog />}
      />
      <div className="panel">
        <div className="panel-toolbar">
          <h2>
            {t.projects.title} <span className="count">{filtered.length.toLocaleString(formatLocale)}</span>
          </h2>
          <label>{copy.filter}<select id="project-archive-filter" name="project-archive-filter" value={archiveFilter} onChange={(event) => setArchiveFilter(event.target.value as ProjectArchiveFilter)}>
            <option value="active">{copy.active}</option><option value="archived">{copy.archived}</option><option value="all">{copy.all}</option>
          </select></label>
          <div className="search-input">
            <Search size={16} />
            <input
              id="project-search"
              name="project-search"
              aria-label={t.common.search}
              placeholder={t.common.search}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>
        {isPending ? (
          <Loading />
        ) : isError ? (
          <ErrorState retry={refetch} />
        ) : !filtered.length ? (
          <Empty title={search.trim() ? (locale === "kk" ? "Жобалар табылмады. Іздеу шартын өзгертіңіз." : "Проекты не найдены. Измените поисковый запрос.") : t.projects.empty} />
        ) : (
          <div className="table-scroll">
            <table className="projects-table" aria-label={t.projects.title}>
              <thead>
                <tr>
                  <th>{t.common.name}</th>
                  <th>{t.common.documents}</th>
                  <th>{t.projects.created}</th>
                  <th>
                    <span className="sr-only">{t.common.actions}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((project) => (
                  <tr key={project.id}>
                    <td>
                      <Link
                        className="project-name"
                        href={`/projects/${project.id}`}
                      >
                        <span className="file-icon">
                          <FolderKanban size={20} />
                        </span>
                        <span>
                          <strong>{project.name}</strong>{project.archived_at && <Badge>{copy.archived}</Badge>}
                          <small>{project.description}</small>
                        </span>
                      </Link>
                    </td>
                    <td data-label={t.common.documents}>
                      <Badge>
                        {project.document_count.toLocaleString(formatLocale)}
                      </Badge>
                    </td>
                    <td data-label={t.projects.created} className="tabular-nums muted">
                      {new Date(project.created_at).toLocaleDateString(
                        formatLocale,
                        { timeZone: "UTC" },
                      )}
                    </td>
                    <td className="project-actions">
                      <ProjectDialog project={project} /> <ProjectArchiveDialog project={project} />
                      <Link
                        className="table-link"
                        href={`/projects/${project.id}`}
                        aria-label={`${t.common.open}: ${project.name}`}
                      >
                        <ArrowRight size={18} />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
