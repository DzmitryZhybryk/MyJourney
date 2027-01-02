import { useMutation, useQueryClient, type QueryKey, type UseMutationOptions } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError, errorCodeToken } from "../../api/errors";
import type { ConfigEditorProps } from "./ConfigPage";
import type { ConfigVersion } from "./VersionFacts";

/** The answer to saving a version that is no longer the latest. */
const CONFIG_VERSION_CONFLICT_CODE = "config_version_conflict";

interface SavedConfig<TSnapshot> extends ConfigVersion {
  snapshot: TSnapshot;
}

interface ConfigUpdate<TSnapshot> {
  body: { editedVersion: number; snapshot: TSnapshot };
}

interface ConfigDraftOptions<TSnapshot, TData, TError> extends ConfigEditorProps<SavedConfig<TSnapshot>> {
  mutation: UseMutationOptions<TData, TError, ConfigUpdate<TSnapshot>>;
  /** Queries a new version makes stale, the config's own first of all. */
  staleKeys: readonly QueryKey[];
  /** Code of the server's answer about one value: the page shows it at that value, not at Save. */
  fieldErrorCode?: string;
}

interface ConfigDraft<TSnapshot> {
  draft: TSnapshot;
  changeDraft: (change: (current: TSnapshot) => TSnapshot) => void;
  discard: () => void;
  save: () => Promise<void>;
  isSaving: boolean;
  /** Why the last save failed, as an error token. */
  errorToken: string | null;
  /** Set when the last save failed with `fieldErrorCode`; cleared by the next change. */
  fieldErrorToken: string | null;
}

/**
 * The config edited as one draft and saved as one new version. Someone else's save in between makes
 * the server answer 409: the newer version is loaded and the draft is dropped, with a message saying so.
 */
export function useConfigDraft<TSnapshot, TData, TError>({
  config,
  onNotice,
  mutation,
  staleKeys,
  fieldErrorCode,
}: ConfigDraftOptions<TSnapshot, TData, TError>): ConfigDraft<TSnapshot> {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(config.snapshot);
  const [errorToken, setErrorToken] = useState<string | null>(null);
  const [fieldErrorToken, setFieldErrorToken] = useState<string | null>(null);
  const update = useMutation(mutation);

  const changeDraft = (change: (current: TSnapshot) => TSnapshot) => {
    setFieldErrorToken(null);
    setDraft(change);
  };

  const discard = () => {
    setErrorToken(null);
    changeDraft(() => config.snapshot);
  };

  const loadNewVersion = () =>
    Promise.all(staleKeys.map((queryKey) => queryClient.invalidateQueries({ queryKey })));

  const save = async () => {
    setErrorToken(null);
    setFieldErrorToken(null);
    onNotice(null);
    try {
      await update.mutateAsync({ body: { editedVersion: config.version, snapshot: draft } });
      await loadNewVersion();
    } catch (error) {
      const code = error instanceof ApiError ? error.code : "network";
      if (code === CONFIG_VERSION_CONFLICT_CODE) {
        onNotice(errorCodeToken(code));
        await loadNewVersion();
        return;
      }

      if (code === fieldErrorCode) {
        setFieldErrorToken(errorCodeToken(code));
        return;
      }

      setErrorToken(errorCodeToken(code));
    }
  };

  return {
    draft,
    changeDraft,
    discard,
    save,
    isSaving: update.isPending,
    errorToken,
    fieldErrorToken,
  };
}
