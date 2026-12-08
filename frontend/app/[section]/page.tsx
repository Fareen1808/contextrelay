import { notFound } from "next/navigation";
import { Workspace } from "@/components/workspace";

const sections = ["workspace", "import", "generate", "inspector", "benchmarks", "settings"] as const;
type Section = typeof sections[number];

export function generateStaticParams() {
  return sections.map((section) => ({ section }));
}

export default async function SectionPage({ params, searchParams }: {
  params: Promise<{ section: string }>;
  searchParams: Promise<{ conversation?: string | string[]; package?: string | string[] }>;
}) {
  const { section } = await params;
  if (!sections.includes(section as Section)) notFound();
  const selection = await searchParams;
  const conversation = typeof selection.conversation === "string" ? selection.conversation : undefined;
  const packageId = typeof selection.package === "string" ? selection.package : undefined;
  return <Workspace section={section as Section} conversation={conversation} packageId={packageId}/>;
}
