import type { Metadata } from "next";
import "./globals.css";

const base = process.env.BASE_PATH ?? "";

export const metadata: Metadata = { title: "404 : page introuvable / page not found" };

export default function NotFound() {
  return (
    <html lang="fr">
      <body>
        <main>
          <h1>Page introuvable</h1>
          <p>
            <a href={`${base}/`}>Revenir à l’accueil</a>
          </p>
          <div lang="en">
            <h2>Page not found</h2>
            <p>
              <a href={`${base}/en/`}>Back to the home page</a>
            </p>
          </div>
        </main>
      </body>
    </html>
  );
}
