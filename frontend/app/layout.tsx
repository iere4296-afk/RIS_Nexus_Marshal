import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RIS Nexus — Remote Interpretation Services ERP",
  description:
    "AI-powered operations ERP for remote interpretation services: booking intake, scheduling, devices, quality, results and quarterly finance.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>{children}</body>
    </html>
  );
}
