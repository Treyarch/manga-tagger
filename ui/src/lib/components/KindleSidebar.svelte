<script lang="ts">
  import { BookMarked, Library, RefreshCw } from "lucide-svelte";
  import { type KindleClient, fileSize } from "../kindle.svelte";
  import Button from "./Button.svelte";
  import Select from "./Select.svelte";
  let { client }: { client: KindleClient } = $props();
  const status = $derived(client.state);
</script>

<div class="relative z-10 p-2 text-sm">
  {#if status.devices.length > 1}
    <Select
      label="Choose Kindle"
      value={status.device}
      disabled={status.busy || client.pending}
      onValue={(v) => client.connect(v)}
      options={[
        { value: "", label: "Choose Kindle" },
        ...status.devices.map((d) => ({
          value: d.id,
          label: (d.profile || "Kindle") + " · " + d.id.slice(-4),
        })),
      ]}
    />
  {/if}
  <div class="mb-3 flex items-center justify-between border-b border-app-border pb-2">
    <div>
      <p class="capitalize">
        {status.device ? status.profile || "Unknown profile" : "Disconnected"}
      </p>
      <p class="text-xs text-app-muted" role="status">
        {#if client.refreshing}
          Refreshing…
        {:else if status.device}
          {fileSize(status.free)} available
        {/if}
      </p>
    </div>
    <Button
      label="Refresh Kindle"
      icon
      disabled={status.busy || client.pending}
      onclick={() => client.connect(status.device)}
    >
      <RefreshCw size={16} class={client.refreshing ? "motion-safe:animate-spin" : ""} />
    </Button>
  </div>
  {#if status.error}<p class="mb-2 break-words text-xs text-app-muted">{status.error}</p>{/if}
  {#each [["all", "All books"], ["managed", "Manga Tagger"], ["other", "Other books"]] as [key, label]}
    <button
      class="flex h-9 w-full items-center gap-2 rounded px-2 hover:bg-app-quiet-hover {client.filter ===
      key
        ? 'bg-app-selection'
        : ''}"
      onclick={() => (client.filter = key)}
    >
      {#if key === "managed"}<BookMarked size={16} />{:else}<Library size={16} />{/if}
      <span class="min-w-0 flex-1 truncate text-left">{label}</span>
      <span class="text-xs text-app-muted">
        {status.books.filter((b) => key === "all" || (key === "managed") === b.managed).length}
      </span>
    </button>
  {/each}
</div>
