import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/figtree";
import { BrowserFileSaver } from "./adapters/browserFileSaver";
import { chooseConnector, insideTauri } from "./adapters/chooseConnector";
import { HttpApiClient } from "./adapters/httpApiClient";
import { MockApiClient } from "./adapters/mock/mockApiClient";
import { TauriFileSaver } from "./adapters/tauriFileSaver";
import { Boot } from "./app/Boot";
import { intlTag } from "./i18n/locale";
import { Studio } from "./features/studio/Studio";
import "./design/tokens.css";

document.documentElement.lang = intlTag();

const location = new URL(window.location.href);
const demo = location.searchParams.has("demo");
const connector = demo
  ? { connect: async () => ({ baseUrl: "mock:", token: "demo" }), onExit: () => () => {} }
  : chooseConnector(window, location, {
      VITE_ENGINE_URL: import.meta.env.VITE_ENGINE_URL,
      VITE_ENGINE_TOKEN: import.meta.env.VITE_ENGINE_TOKEN,
    });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Boot
      connector={connector}
      createServices={(connection) => ({
        api: demo ? new MockApiClient() : new HttpApiClient(connection),
        files: insideTauri(window) ? new TauriFileSaver() : new BrowserFileSaver(),
      })}
    >
      {({ diagnostics }) => <Studio initialDiagnostics={diagnostics} />}
    </Boot>
  </StrictMode>,
);
