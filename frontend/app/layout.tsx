import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ContextRelay | Switch your AI, not your context",
  description: "Turn AI conversations into task-aware, source-grounded context packages.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" suppressHydrationWarning><body>{children}</body></html>;
}
