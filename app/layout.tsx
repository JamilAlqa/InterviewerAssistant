import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Interviewer Assistant",
  description: "AI-led voice screening interviews for tech roles",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
