"use client";

import { useFormStatus } from "react-dom";

export default function SubmitButton({ children, pending }: { children: React.ReactNode; pending: string }) {
  const { pending: isPending } = useFormStatus();
  return (
    <button type="submit" disabled={isPending}>
      {isPending ? pending : children}
    </button>
  );
}
