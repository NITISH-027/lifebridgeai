import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LIFEBridge AI — Crisis Response",
  description: "Hybrid Neuro-Symbolic Crisis Response & Offline-First Survival PWA",
  manifest: "/manifest.json",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:px-4 focus:py-2 focus:text-sm focus:font-bold lb-pill-primary"
        >
          Skip to main content
        </a>
        {children}
      </body>
    </html>
  );
}
