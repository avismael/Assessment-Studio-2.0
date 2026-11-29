import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { App } from "./App";
import { PwaStatus } from "./f7/PwaStatus";
import { registerServiceWorker } from "./f7/register";
import { initialTheme } from "./theme";
import "./styles.css";

const theme = initialTheme();
document.documentElement.dataset.theme = theme;

// The service worker is a production-only concern: the dev server serves
// modules instead of the versioned `/assets/*` bundle the shell cache lists.
if (import.meta.env.PROD) void registerServiceWorker();

createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App initialTheme={theme} />
    <PwaStatus />
  </BrowserRouter>,
);
