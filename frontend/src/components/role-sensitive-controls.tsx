import type { ReactNode } from "react";

export function RoleSensitiveControls({
  role,
  children,
}: {
  role: "owner" | "editor" | "viewer";
  children: ReactNode;
}) {
  return role === "viewer" ? null : <>{children}</>;
}
