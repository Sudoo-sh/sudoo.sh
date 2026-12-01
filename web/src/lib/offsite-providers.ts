// Off-site storage providers on the Settings page: each provider has its own group of settings, and only the chosen
// provider's group is shown (the others keep their values, so switching back needs no typing again).

export const PROVIDERS = ["s3", "sftp", "webdav", "gdrive"] as const;
export type Provider = (typeof PROVIDERS)[number];

/** The settings group of each provider (Settings › Backups). */
export const PROVIDER_GROUPS: Record<string, Provider> = {
  offsiteS3: "s3",
  offsiteSftp: "sftp",
  offsiteWebdav: "webdav",
  offsiteGdrive: "gdrive",
};

/** Whether a settings group shows while `provider` is chosen: every group that is not a provider's, and the chosen
 *  provider's own. */
export const shownForProvider = (groupId: string, provider: string) =>
  !(groupId in PROVIDER_GROUPS) || PROVIDER_GROUPS[groupId] === provider;
