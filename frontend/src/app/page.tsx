import { redirect } from "next/navigation";
import { LandingPage } from "@/components/LandingPage";
import { getLanguage } from "@/lib/language";
import { getSession, readyDestination } from "@/lib/session";

export default async function Home() {
  const session = await getSession();
  if (session) redirect((await readyDestination(session)) ?? "/lawyer/dashboard");

  const language = await getLanguage();
  return <LandingPage language={language} />;
}
