"use client";
import { createContext, useContext, useState, useSyncExternalStore } from "react";
import { getProjectSelection, setProjectSelection, subscribeProjectSelection, serverProjectSelection } from "@/lib/project-store";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
} from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import type { Project } from "@/lib/api/types";
import { I18nProvider } from "./i18n-provider";
interface Workspace {
  projectId: string;
  setProjectId: (id: string) => void;
  projects: Project[];
  isPending: boolean;
  isError: boolean;
  refetch: () => unknown;
}
const WorkspaceContext = createContext<Workspace | undefined>(undefined);
function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const selected = useSyncExternalStore(subscribeProjectSelection, getProjectSelection, serverProjectSelection);
  const query = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const projects = query.data ?? [];
  const projectId = selected === null ? "" : projects.some((p) => p.id === selected)
    ? selected
    : (projects[0]?.id ?? "");
  return (
    <WorkspaceContext
      value={{
        projectId,
        setProjectId: setProjectSelection,
        projects,
        isPending: query.isPending || selected === null,
        isError: query.isError,
        refetch: query.refetch,
      }}
    >
      {children}
    </WorkspaceContext>
  );
}
export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { staleTime: 30_000, retry: 1 } },
      }),
  );
  return (
    <I18nProvider><QueryClientProvider client={client}>
      <WorkspaceProvider>{children}</WorkspaceProvider>
    </QueryClientProvider></I18nProvider>
  );
}
export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("Workspace provider missing");
  return context;
}
