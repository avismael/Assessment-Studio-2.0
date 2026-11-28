import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { App } from "./App";
import { initialTheme } from "./theme";
import "./styles.css";

const theme = initialTheme();
document.documentElement.dataset.theme = theme;

createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App initialTheme={theme} />
  </BrowserRouter>,
);
