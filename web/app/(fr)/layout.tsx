import type { Metadata } from "next";
import { metadata as shared } from "../../lib/metadata.ts";
import "../globals.css";

export const metadata: Metadata = shared("fr");

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body>{children}</body>
    </html>
  );
}
