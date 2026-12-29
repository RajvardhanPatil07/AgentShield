import { createRoot } from "react-dom/client";
import ThemeSwitch from "./components/pinui/ThemeSwitch";
import FileBox, { resources } from "./components/pinui/FileBox";

const root = document.documentElement;
const themeButton = createRoot(document.getElementById("theme-control")!);
const workspace = document.getElementById("workspace")!;
const files = createRoot(document.getElementById("files")!);
const links = [
  "/#downloads",
  "/#library",
  "/#investigate",
  "/#benchmarks",
  "/privacy",
];

function renderFiles() {
  if (workspace.hidden) {
    files.render(null);
    return;
  }
  files.render(
    <>
      <FileBox
        theme={root.dataset.theme === "light" ? "light" : "dark"}
        onPull={({ position }) => location.assign(links[position - 1])}
      />
      <nav aria-label="Resource links">
        {resources.map((label, i) => (
          <a key={label} href={links[i]}>
            {label}
          </a>
        ))}
      </nav>
    </>,
  );
}
const preference = matchMedia("(prefers-color-scheme: light)");
const picker = document.querySelector<HTMLSelectElement>("#appearance")!;
function apply(choice: string) {
  picker.value = choice;
  const light =
    choice === "light" || (choice === "system" && preference.matches);
  root.dataset.theme = light ? "light" : "dark";
  themeButton.render(
    <ThemeSwitch
      theme={light ? "light" : "dark"}
      onChange={() => save(light ? "dark" : "light")}
    />,
  );
  renderFiles();
}
function save(choice: string) {
  apply(choice);
  try {
    localStorage.setItem("portal-theme", choice);
  } catch {}
}
let choice = "dark";
try {
  choice = localStorage.getItem("portal-theme") || choice;
} catch {}
apply(choice);
picker.onchange = () => save(picker.value);
preference.onchange = () => {
  if (picker.value === "system") apply("system");
};
new MutationObserver(renderFiles).observe(workspace, {
  attributes: true,
  attributeFilter: ["hidden"],
});
