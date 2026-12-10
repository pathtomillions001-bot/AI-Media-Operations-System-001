import type { Metadata, Viewport } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Neuro Documentary AI · System overview",
  description: "Foundation dashboard for a responsible AI documentary production system.",
  applicationName: "Neuro Documentary AI",
};

export const viewport: Viewport = {
  themeColor: "#101514",
  colorScheme: "dark",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
