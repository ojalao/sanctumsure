import type { Metadata } from "next";
import "./globals.css";

const PRODUCT = process.env.NEXT_PUBLIC_PRODUCT_NAME ?? "SanctumSure";

export const metadata: Metadata = {
  title: PRODUCT,
  description: "Simplifying Church Charity Registration, Governance and Annual Compliance.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-GB">
      <body className="min-h-screen antialiased">
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-white focus:p-2">Skip to main content</a>
        {children}
      </body>
    </html>
  );
}
