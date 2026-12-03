import ReactDOM from "react-dom/client";
import { getCurrentWindow } from "@tauri-apps/api/window";
import App from "./App";
import { CaptureApp } from "./CaptureApp";
import "./styles/global.css";

function windowMode(): "capture" | "main" {
  const params = new URLSearchParams(window.location.search);
  if (params.get("window") === "capture") return "capture";
  try {
    if (getCurrentWindow().label === "capture") return "capture";
  } catch {
    // not in Tauri
  }
  return "main";
}

const mode = windowMode();

if (mode === "capture") {
  document.documentElement.classList.add("capture-mode");
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  mode === "capture" ? <CaptureApp /> : <App />,
);
