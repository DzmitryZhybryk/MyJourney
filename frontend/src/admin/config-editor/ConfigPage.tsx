import { Loader, Text } from "@mantine/core";
import { useQuery, type QueryKey, type UseQueryOptions } from "@tanstack/react-query";
import { Fragment, useId, useState, type ReactNode } from "react";

import { resolveErrorToken } from "../../api/errors";
import type { ConfigVersion } from "./VersionFacts";
import "./config-editor.css";

export interface ConfigEditorProps<TConfig> {
  config: TConfig;
  /** Sets the message above the editor, as an error token; it outlives the editor's remount. */
  onNotice: (token: string | null) => void;
}

interface ConfigPageProps<TConfig extends ConfigVersion, TError, TQueryKey extends QueryKey> {
  title: string;
  /** Shown in place of the editor when the config did not load. */
  loadError: string;
  query: UseQueryOptions<TConfig, TError, TConfig, TQueryKey>;
  children: (editor: ConfigEditorProps<TConfig>) => ReactNode;
}

/** The card of one domain's config: loads it and gives its editor the version that is saved now. */
export function ConfigPage<TConfig extends ConfigVersion, TError, TQueryKey extends QueryKey>({
  title,
  loadError,
  query,
  children,
}: ConfigPageProps<TConfig, TError, TQueryKey>) {
  const titleId = useId();
  // No background refetch: a newer version would remount the editor and drop the draft silently.
  // Someone else's save surfaces as 409 on Save, which drops the draft with a message.
  const config = useQuery({ ...query, staleTime: Infinity });
  const [noticeToken, setNoticeToken] = useState<string | null>(null);

  return (
    <section className="config-card" aria-labelledby={titleId}>
      <h1 id={titleId} className="config-title">
        {title}
      </h1>
      {noticeToken !== null && (
        <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt="sm">
          {resolveErrorToken(noticeToken)}
        </Text>
      )}
      {config.isSuccess && (
        // A new version remounts the editor, so its draft starts from what is saved now.
        <Fragment key={config.data.version}>
          {children({ config: config.data, onNotice: setNoticeToken })}
        </Fragment>
      )}
      {config.isError && (
        <Text size="sm" fw={500} c="var(--text-error)" role="alert" mt="md">
          {loadError}
        </Text>
      )}
      {config.isPending && <Loader className="config-card__loader" />}
    </section>
  );
}
