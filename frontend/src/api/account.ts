import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  addToList,
  createList,
  deleteAccount,
  deleteList,
  devSignIn,
  fetchAuthProviders,
  fetchList,
  fetchLists,
  fetchMe,
  fetchMemberships,
  removeFromList,
  renameList,
  signOut,
  updateDisplayName,
} from "./client";

/** Query keys for everything that belongs to the signed-in user. */
export const accountKeys = {
  me: ["me"] as const,
  providers: ["auth-providers"] as const,
  lists: ["lists"] as const,
  list: (listId: string) => ["list", listId] as const,
  memberships: (restaurantId: string) => ["memberships", restaurantId] as const,
};

/** The signed-in user: `data` is null when nobody is signed in (or the API cannot tell). */
export function useMe() {
  return useQuery({ queryKey: accountKeys.me, queryFn: ({ signal }) => fetchMe(signal), staleTime: 60_000 });
}

export function useAuthProviders() {
  return useQuery({
    queryKey: accountKeys.providers,
    queryFn: ({ signal }) => fetchAuthProviders(signal),
    staleTime: Infinity,
  });
}

export function useSignedIn(): boolean {
  return Boolean(useMe().data);
}

export function useLists() {
  const signedIn = useSignedIn();
  return useQuery({
    queryKey: accountKeys.lists,
    queryFn: ({ signal }) => fetchLists(signal),
    enabled: signedIn,
    staleTime: 30_000,
  });
}

export function useList(listId: string | null) {
  const signedIn = useSignedIn();
  return useQuery({
    queryKey: accountKeys.list(listId ?? ""),
    queryFn: ({ signal }) => fetchList(listId as string, signal),
    enabled: signedIn && listId !== null,
  });
}

export function useMemberships(restaurantId: string) {
  const signedIn = useSignedIn();
  return useQuery({
    queryKey: accountKeys.memberships(restaurantId),
    queryFn: ({ signal }) => fetchMemberships(restaurantId, signal),
    enabled: signedIn,
    staleTime: 30_000,
  });
}

/** Sign-in/out and account changes: drop every cached user-specific answer. */
function useResetAccount() {
  const queryClient = useQueryClient();
  return () => {
    queryClient.removeQueries({ queryKey: accountKeys.lists });
    queryClient.removeQueries({ queryKey: ["list"] });
    queryClient.removeQueries({ queryKey: ["memberships"] });
  };
}

export function useDevSignIn() {
  const queryClient = useQueryClient();
  const reset = useResetAccount();
  return useMutation({
    mutationFn: devSignIn,
    onSuccess: (me) => {
      reset();
      queryClient.setQueryData(accountKeys.me, me);
    },
  });
}

export function useSignOut() {
  const queryClient = useQueryClient();
  const reset = useResetAccount();
  return useMutation({
    mutationFn: signOut,
    onSettled: () => {
      reset();
      queryClient.setQueryData(accountKeys.me, null);
    },
  });
}

export function useUpdateDisplayName() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: updateDisplayName,
    onSuccess: (me) => queryClient.setQueryData(accountKeys.me, me),
  });
}

export function useDeleteAccount() {
  const queryClient = useQueryClient();
  const reset = useResetAccount();
  return useMutation({
    mutationFn: deleteAccount,
    onSuccess: () => {
      reset();
      queryClient.setQueryData(accountKeys.me, null);
    },
  });
}

/** After any change to a list's contents: refresh counts, that list and the restaurant's buttons. */
function useInvalidateList() {
  const queryClient = useQueryClient();
  return (listId: string, restaurantId?: string) => {
    void queryClient.invalidateQueries({ queryKey: accountKeys.lists });
    void queryClient.invalidateQueries({ queryKey: accountKeys.list(listId) });
    if (restaurantId) void queryClient.invalidateQueries({ queryKey: accountKeys.memberships(restaurantId) });
  };
}

export function useToggleSaved() {
  const invalidate = useInvalidateList();
  return useMutation({
    mutationFn: ({ listId, restaurantId, saved }: { listId: string; restaurantId: string; saved: boolean }) =>
      saved ? addToList(listId, restaurantId) : removeFromList(listId, restaurantId),
    onSettled: (_result, _error, { listId, restaurantId }) => invalidate(listId, restaurantId),
  });
}

export function useCreateList() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: createList,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: accountKeys.lists }),
  });
}

export function useRenameList() {
  const invalidate = useInvalidateList();
  return useMutation({
    mutationFn: ({ listId, name }: { listId: string; name: string }) => renameList(listId, name),
    onSuccess: (list) => invalidate(list.list_id),
  });
}

export function useDeleteList() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: deleteList,
    onSuccess: (_result, listId) => {
      queryClient.removeQueries({ queryKey: accountKeys.list(listId) });
      void queryClient.invalidateQueries({ queryKey: accountKeys.lists });
      void queryClient.invalidateQueries({ queryKey: ["memberships"] });
    },
  });
}
