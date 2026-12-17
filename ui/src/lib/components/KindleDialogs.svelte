<script lang="ts">
  import { BookOpen, Upload } from "lucide-svelte";
  import { type KindleClient, decision, fileSize, retryable } from "../kindle.svelte";
  import Button from "./Button.svelte";
  import Checkbox from "./Checkbox.svelte";
  import Dialog from "./Dialog.svelte";
  import Select from "./Select.svelte";
  let { client, save }: { client: KindleClient; save: () => void } = $props();
  const status = $derived(client.state);
  const plan = $derived(client.plan);
  const dismiss = () => {
    client.modal = "";
  };
</script>

{#if client.modal === "draft"}
  <Dialog
    title="Send unsaved changes?"
    onDismiss={dismiss}
    leadingLabel="Send saved version"
    onLeading={() => client.preview(client.paths)}
    confirmLabel="Save and send"
    onConfirm={save}
  >
    <p class="text-sm">
      Save your changes before sending, or use the last saved version and keep editing your draft.
    </p>
  </Dialog>
{:else if client.modal === "send" && plan}
  <Dialog
    title="Send to Kindle"
    size="lg"
    onDismiss={dismiss}
    onConfirm={() => client.send()}
    confirmDisabled={!client.eligible || !client.canSend || plan.device !== status.device}
    confirmLabel={"Send " + client.eligible + (client.eligible === 1 ? " volume" : " volumes")}
  >
    {#snippet icon()}<Upload size={18} />{/snippet}
    <p class="mb-3 text-sm text-app-muted">
      Kindle · {plan.profile} · {plan.device.slice(-4)} · {fileSize(status.free)} available
    </p>
    <ul class="max-h-64 overflow-auto border-y border-app-border divide-y divide-app-border">
      {#each plan.entries as item}
        <li class="flex items-center justify-between gap-3 py-2 text-sm">
          <div class="min-w-0">
            <p class="truncate" title={item.path}>{item.title}</p>
            <p class="truncate text-xs text-app-muted" title={item.target}>{item.target}</p>
          </div>
          <span class="shrink-0 text-xs text-app-muted">
            {(client.direction === "auto" ? item.direction : client.direction).toUpperCase()}
          </span>
          <span class="shrink-0 text-xs">{decision(item, client.replace)}</span>
        </li>
      {/each}
    </ul>
    {#if plan.entries.some((e) => e.previous && !e.skip)}
      <div class="mt-3">
        <Checkbox
          bind:checked={client.replace}
          label={plan.entries.every((e) => !e.previous || e.previous.updated)
            ? "Update on Kindle"
            : "Replace on Kindle"}
        />
      </div>
      <p class="mt-1 text-xs text-app-muted">Leave unchecked to send only missing volumes.</p>
    {/if}
    <details class="mt-3 text-sm">
      <summary class="cursor-pointer">Advanced settings</summary>
      <div class="mt-2 flex items-center gap-3">
        <span class="shrink-0">Reading direction</span>
        <Select
          label="Reading direction"
          value={client.direction}
          onValue={(v) => (client.direction = v)}
          options={[
            { value: "auto", label: "From ComicInfo" },
            { value: "rtl", label: "Right to left" },
            { value: "ltr", label: "Left to right" },
          ]}
        />
      </div>
    </details>
  </Dialog>
{:else if client.modal === "queue"}
  <Dialog
    title="Kindle transfers"
    size="lg"
    onDismiss={dismiss}
    confirmLabel={status.busy
      ? "Cancel transfers"
      : status.queue.some((i) => retryable(i.state))
        ? "Retry remaining"
        : undefined}
    confirmDisabled={client.pending || (!status.busy && status.device !== status.queueDevice)}
    onConfirm={() => client.control(status.busy ? "cancel" : "retry")}
  >
    <ul class="divide-y divide-app-border">
      {#each status.queue as item}
        <li class="flex items-center justify-between gap-2 py-2 text-sm">
          <div class="min-w-0">
            <p class="truncate">{item.title}</p>
            <p class="text-xs text-app-muted">
              {item.state}
              {item.detail || (item.progress ? item.progress + "%" : "")}
            </p>
          </div>
          {#if retryable(item.state)}
            <Button
              disabled={status.busy || status.device !== status.queueDevice}
              onclick={() => client.control("retry", item.path)}
            >
              Retry
            </Button>
          {:else if ["Queued", "Converting"].includes(item.state)}
            <Button onclick={() => client.control("cancel", item.path)}>Cancel</Button>
          {/if}
        </li>
      {/each}
    </ul>
  </Dialog>
{:else if client.modal === "remove"}
  <Dialog
    title="Remove from Kindle?"
    onDismiss={dismiss}
    confirmLabel="Remove"
    confirmVariant="danger"
    confirmDisabled={!client.canSend || client.target !== status.device}
    onConfirm={() => client.remove()}
  >
    {#snippet icon()}<BookOpen size={18} />{/snippet}
    <p class="text-sm">The original files in My library will stay intact.</p>
    <ul class="mt-3 text-sm">
      {#each client.removal as book}<li>{book.title}</li>{/each}
    </ul>
  </Dialog>
{:else if client.modal === "close" || client.modal === "eject"}
  <Dialog
    title="Transfers in progress"
    onDismiss={dismiss}
    confirmLabel="Wait for completion"
    onConfirm={() => client.wait(false)}
    leadingLabel="Cancel transfers and continue"
    onLeading={() => client.wait(true)}
  >
    <p class="text-sm">
      Finish the current write safely before {client.modal === "close"
        ? "closing Manga Tagger"
        : "ejecting the Kindle"}.
    </p>
  </Dialog>
{/if}
