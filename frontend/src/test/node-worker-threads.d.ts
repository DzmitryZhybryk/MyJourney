// The app program has no Node types; tests need only Node's Web Locks implementation, which is the DOM API.
declare module "node:worker_threads" {
  export const locks: LockManager;
}
