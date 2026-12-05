import { defineCloudflareConfig } from "@opennextjs/cloudflare";
import kvIncrementalCache from "@opennextjs/cloudflare/overrides/incremental-cache/kv-incremental-cache";
import { withRegionalCache } from "@opennextjs/cloudflare/overrides/incremental-cache/regional-cache";
import memoryQueue from "@opennextjs/cloudflare/overrides/queue/memory-queue";

const regionalKvCache = withRegionalCache(kvIncrementalCache, {
  mode: "short-lived",
});

// Use a distinct name so `opennextjs-cloudflare deploy` skips build-time `kv bulk put`
// (CI token lacks KV write scope) while runtime still caches via RegionalCache + KV binding.
const runtimeRegionalKvCache = {
  name: "cf-runtime-regional-kv-cache",
  get: regionalKvCache.get.bind(regionalKvCache),
  set: regionalKvCache.set.bind(regionalKvCache),
  delete: regionalKvCache.delete.bind(regionalKvCache),
};

const config = defineCloudflareConfig({
  incrementalCache: runtimeRegionalKvCache,
  queue: memoryQueue,
  enableCacheInterception: true,
});

export default {
  ...config,
  buildCommand: "npm run build",
};
