import { useEffect, useState } from "react";
import Customer from "./pages/Customer";
import Rm from "./pages/Rm";
import { UiProvider } from "./ui";

const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);

export default function App() {
  const [path, set] = useState(read);
  useEffect(() => {
    const f = () => set(read());
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  const rm = path[0] === "rm";
  return (
    <UiProvider>
      {rm ? <Rm caseId={path[1] === "case" ? path[2] : undefined} /> : <Customer key={path[1] ?? ""} caseId={path[1]} />}
    </UiProvider>
  );
}

export function Header({ rm, children }: { rm?: boolean; children?: React.ReactNode }) {
  return (
    <header className="top">
      <a className="brand" href={rm ? "#/rm" : "#/customer"}><span className="mark" />華南銀行<em>企業貸款助理</em></a>
      <span className="tag">示範資料</span>
      <span className="grow" />
      <span className="ai">AI 協助產生・行員覆核</span>
      <nav className="seg"><a href="#/customer" className={rm ? "" : "on"}>企業主</a><a href="#/rm" className={rm ? "on" : ""}>行員</a></nav>
      {children}
    </header>
  );
}
