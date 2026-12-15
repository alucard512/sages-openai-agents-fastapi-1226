import { html, render } from "htm/preact";
import { useEffect } from "preact/hooks";
import { ChatList, ChatPane, Header, SidePanel } from "./components.js";
import { init } from "./store.js";

function App() {
  useEffect(() => {
    init();
  }, []);
  return html`
    <div class="h-full flex flex-col">
      <${Header} title="Asystent sklepu" />
      <div class="flex-1 flex min-h-0">
        <${ChatList} />
        <${ChatPane} />
        <${SidePanel} />
      </div>
    </div>`;
}

render(html`<${App} />`, document.getElementById("app"));
