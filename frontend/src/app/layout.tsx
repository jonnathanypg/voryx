import type { Metadata } from "next";
import "./globals.css";
import { I18nProvider } from "@/i18n/I18nContext";

export const metadata: Metadata = {
  title: "Voryx — Global B2B Lead Intelligence",
  description: "Open-Data First B2B Lead Aggregator & MCP Engine for Aikrofy",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" className="dark">
      <body className="min-h-screen antialiased">
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
