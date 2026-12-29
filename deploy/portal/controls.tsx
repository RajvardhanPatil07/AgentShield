import { createRoot } from "react-dom/client";
import ThemeSwitch from "./components/pinui/ThemeSwitch";
import FileBox, {resources} from "./components/pinui/FileBox";

const root = document.documentElement;
const themeButton = createRoot(document.getElementById("theme-control")!);
const workspace = document.getElementById("workspace")!;
const files = createRoot(document.getElementById("files")!);
const links = ["/#downloads", "/#library", "/#investigate", "/#benchmarks", "/privacy"];

function renderFiles(){
  if(workspace.hidden){
    files.render(null);
    return;
  }
  files.render(<>
    <FileBox theme={root.dataset.theme === "light" ? "light" : "dark"}
      onPull={({position})=>location.assign(links[position-1])}/>
    <nav aria-label="Resource links">
      {resources.map((label,i)=><a key={label} href={links[i]}>{label}</a>)}
    </nav>
  </>);
}
function apply(theme:"light"|"dark"){
  root.dataset.theme=theme;
  themeButton.render(<ThemeSwitch theme={theme} onChange={()=>{
    const next=theme==="dark"?"light":"dark";
    apply(next);
    try {localStorage.setItem("portal-theme",next)} catch {}
  }}/>);
  renderFiles();
}
let light=false;
try {light=localStorage.getItem("portal-theme")==="light"} catch {}
apply(light?"light":"dark");
new MutationObserver(renderFiles).observe(workspace,{attributes:true,attributeFilter:["hidden"]});
