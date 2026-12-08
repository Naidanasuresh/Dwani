import React from "react";
import ReactDOM from "react-dom/client";
import "./styles/tokens.css";
import App from "./App";
import RecordingHud from "./components/RecordingHud";

const isHudWindow =
  typeof window !== "undefined" &&
  new URLSearchParams(window.location.search).get("hud") === "1";

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    {isHudWindow ? <RecordingHud /> : <App />}
  </React.StrictMode>,
);
