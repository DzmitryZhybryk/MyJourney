/** Admin sections in menu order; a new section is one entry here plus its route in `App.tsx`. */
export const ADMIN_SECTIONS = [
  { key: "mediaConfig", path: "media-config" },
  { key: "authConfig", path: "auth-config" },
  { key: "usersConfig", path: "users-config" },
  { key: "accounts", path: "accounts" },
] as const;
