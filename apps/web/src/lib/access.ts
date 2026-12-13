// What the signed-in user may open and change. The server checks every request;
// this only shapes the menu and hides buttons the user could not use anyway.
import { useQuery } from "@tanstack/react-query";
import { Level, ModuleKey, User, api, session } from "./api";

const RANK: Record<Level, number> = { none: 0, view: 1, edit: 2, manage: 3 };

/** The current user, refreshed from the server so role changes show without signing in again. */
export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const me = await api<User>("/api/me");
      session.setUser(me);
      return me;
    },
    initialData: session.user() ?? undefined,
    initialDataUpdatedAt: 0, // always confirm with the server once
    staleTime: 60_000,
    refetchOnWindowFocus: true,
  });
}

export function allows(user: User | null | undefined, module: ModuleKey, minimum: Level = "view"): boolean {
  if (!user?.access) return false;
  return RANK[user.access[module] ?? "none"] >= RANK[minimum];
}

export function useCan(module: ModuleKey, minimum: Level = "view"): boolean {
  return allows(useMe().data, module, minimum);
}
