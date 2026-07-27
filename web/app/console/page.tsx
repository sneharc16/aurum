import { IssuerConsole } from "@/components/issuer-console";
import { fetchConsoleView } from "@/lib/api-client";

export default async function ConsolePage() {
  const live = await fetchConsoleView();
  return <IssuerConsole live={live} />;
}
