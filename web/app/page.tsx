import { MemberExperience } from "@/components/member-experience";
import { DEMO_MEMBER_ID, fetchMemberView } from "@/lib/api-client";

export default async function Home() {
  const live = await fetchMemberView(DEMO_MEMBER_ID);
  return <MemberExperience live={live} />;
}
