import type { Metadata } from "next";
import { IBM_Plex_Mono, Inter, Newsreader } from "next/font/google";
import "./globals.css";

// next/font downloads these at build time and serves them from _next/static/media,
// so the static export needs no runtime request to Google Fonts (works under /mcp-index).
const sans = Inter({ subsets: ["latin"], variable: "--font-sans", display: "swap" });
const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono",
  display: "swap",
});
const serif = Newsreader({ subsets: ["latin"], variable: "--font-serif", display: "swap" });

export const metadata: Metadata = {
  title: "MCP Conformance Index",
  description:
    "A public, daily record of whether MCP servers are reachable, well described, and correctly priced in context.",
  openGraph: {
    title: "MCP Conformance Index",
    description:
      "Measured reachability, documentation coverage, and context tax across the public MCP registry.",
    type: "website",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} ${serif.variable}`}>
      <body>{children}</body>
    </html>
  );
}
