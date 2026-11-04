"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { useState } from "react";
import { ArrowRight, FolderKanban, Search } from "lucide-react";
import { useWorkspace } from "./providers";
import { Empty, ErrorState, Loading, PageHeading } from "./feedback";
import { ProjectDialog } from "./project-dialog";
import { Badge } from "./ui/badge";
export function ProjectsPage() {
  const { t, formatLocale } = useI18n();
  const { projects, isPending, isError, refetch } = useWorkspace();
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
            {t.projects.title} <span className="count">{projects.length.toLocaleString(formatLocale)}</span>
          </h2>
          <div className="search-input">
            <Search size={16} />
            <input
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
          <Empty title={t.projects.empty} />
        ) : (
          <div className="table-scroll">
            <table>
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
                          <strong>{project.name}</strong>
                          <small>{project.description}</small>
                        </span>
                      </Link>
                    </td>
                    <td>
                      <Badge>
                        {project.document_count.toLocaleString(formatLocale)}
                      </Badge>
                    </td>
                    <td className="tabular-nums muted">
                      {new Date(project.created_at).toLocaleDateString(
                        formatLocale,
                        { timeZone: "UTC" },
                      )}
                    </td>
                    <td>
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
