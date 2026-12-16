import type { Metadata } from "next";
import "@xyflow/react/dist/style.css";
import "katex/dist/katex.min.css";
import "highlight.js/styles/github-dark-dimmed.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "GraphMind — AI-Native Knowledge Workspace",
  description: "Graph-first workspace where conversations branch into structured knowledge maps.",
  manifest: "/manifest.webmanifest",
  appleWebApp: {
    capable: true,
    title: "GraphMind",
    statusBarStyle: "default",
  },
  icons: {
    icon: [
      { url: "/icon.svg", type: "image/svg+xml" },
      { url: "/favicon.ico", sizes: "any" },
    ],
    shortcut: "/icon.svg",
    apple: "/icon.svg",
  },
};

import { Geist_Mono } from "next/font/google";
import localFont from "next/font/local";
import { AuthProvider } from "@/context/AuthContext";
import { PreferencesProvider } from "@/context/PreferencesContext";
import { AuthIntentResumer } from "@/components/auth/AuthIntentResumer";
import { ServiceWorkerRegistrar } from "@/components/pwa/ServiceWorkerRegistrar";

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

const libreBaskerville = localFont({
  src: "./fonts/libre-baskerville-regular.ttf",
  variable: "--font-libre-baskerville",
  weight: "400",
  display: "swap",
});

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${geistMono.variable} ${libreBaskerville.variable}`}
    >
      <body className="antialiased font-sans">
        <AuthProvider>
          <PreferencesProvider>
            <AuthIntentResumer />
            <ServiceWorkerRegistrar />
            {children}
          </PreferencesProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
