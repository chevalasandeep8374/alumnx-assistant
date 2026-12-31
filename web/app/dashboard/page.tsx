import type { Metadata } from "next";
import { Suspense } from "react";
import Dashboard from "@/components/dashboard/Dashboard";
import "./dashboard.css";

export const metadata: Metadata = { title: "Dashboard | Alumnx Assistant", robots: { index: false } };

export default function Page() {
  return (
    <Suspense>
      <Dashboard />
    </Suspense>
  );
}
