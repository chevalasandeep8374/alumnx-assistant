import type { Metadata, Viewport } from "next";
import { Rubik } from "next/font/google";
import type { ReactNode } from "react";
import "./globals.css";

const rubik = Rubik({ subsets: ["latin", "latin-ext"], display: "swap" });

export const metadata: Metadata = {
  title: "Alumnx Assistant",
  description: "Ask Alumnx AI Labs about its programs, fees, dates and careers in AI.",
};

// "resizes-content" keeps the text field above the keyboard of a phone.
export const viewport: Viewport = { themeColor: "#0b1b2b", interactiveWidget: "resizes-content" };

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className={rubik.className}>{children}</body>
    </html>
  );
}
