import { createContext, useContext, type ReactNode } from "react";
import type { ApiClient } from "../ports/apiClient";
import type { FileSaver } from "../ports/fileSaver";

export interface Services {
  api: ApiClient;
  files: FileSaver;
}

const ServicesContext = createContext<Services | null>(null);

export function ServicesProvider({ services, children }: { services: Services; children: ReactNode }) {
  return <ServicesContext value={services}>{children}</ServicesContext>;
}

export function useServices(): Services {
  const services = useContext(ServicesContext);
  if (!services) throw new Error("useServices needs a ServicesProvider");
  return services;
}
