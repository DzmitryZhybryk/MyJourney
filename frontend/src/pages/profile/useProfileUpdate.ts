import { useMutation, useQueryClient, type UseMutationResult } from "@tanstack/react-query";

import {
  getCurrentUserQueryKey,
  updateCurrentUserMutation,
  type GetCurrentUserResponse,
  type Options,
  type UpdateCurrentUserData,
  type UpdateCurrentUserError,
  type UpdateCurrentUserResponse,
} from "../../api/sdk";
import { isSessionInvalid } from "../../user/sessionInvalid";

export type ProfileUpdate = UseMutationResult<
  UpdateCurrentUserResponse,
  UpdateCurrentUserError,
  Options<UpdateCurrentUserData>
>;

/**
 * PATCH of the profile. Its response carries every field of `/me`, so it replaces the cached `/me`
 * and the greeting and header follow without a second request. The two are separate schemas, and the
 * cache key carries no type: the explicit type argument turns a field only `/me` has into a compile
 * error here instead of a field missing from the cache. A gone account refetches `/me`: the
 * current-user provider then sees the same code and logs out.
 */
export function useProfileUpdate(): ProfileUpdate {
  const queryClient = useQueryClient();

  return useMutation({
    ...updateCurrentUserMutation(),
    // Name and consent save through separate instances of this hook. A shared scope runs their
    // PATCHes one after another, so responses arrive in server order and the last one written to
    // the cache is the newest profile; in parallel an older response could land last.
    scope: { id: "profile-update" },
    onSuccess: (profile) => {
      queryClient.setQueryData<GetCurrentUserResponse>(getCurrentUserQueryKey(), profile);
    },
    onError: (error) => {
      if (isSessionInvalid(error)) {
        void queryClient.invalidateQueries({ queryKey: getCurrentUserQueryKey() });
      }
    },
  });
}
