import { Suspense } from "react";
import Assistant from "@/components/Assistant";

export default function Page() {
  return (
    <Suspense>
      <Assistant />
    </Suspense>
  );
}
