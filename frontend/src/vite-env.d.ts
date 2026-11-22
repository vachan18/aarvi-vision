/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API origin. Empty (default): same origin, which is how Flask serves the app. */
  readonly VITE_API_BASE?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
