import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Pagecraft — PDF Studio", template: "%s | Pagecraft" },
  description: "Bring images, documents, slides and notes together. Arrange every page, add new content, and export a beautiful PDF.",
  applicationName: "Pagecraft",
  keywords: ["PDF maker", "combine files into PDF", "reorder PDF pages", "DOCX to PDF", "PPTX to PDF", "image to PDF"],
  openGraph: { title: "Pagecraft — PDF Studio", description: "Make every page fall into place.", type: "website", siteName: "Pagecraft" },
  robots: { index: true, follow: true },
  icons: { icon: "/pagecraft-mark.svg" },
};

export const viewport: Viewport = { themeColor: "#f8f9fc", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
