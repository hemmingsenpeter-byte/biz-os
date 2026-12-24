import { Suspense } from "react";
import { MagicScreen } from "@/components/magic-screen";
import { Loading } from "@/components/ui";
export default function Magic() {
  return (
    <Suspense fallback={<Loading />}>
      <MagicScreen />
    </Suspense>
  );
}
