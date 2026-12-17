<script lang="ts">
  import { BookOpen, BookMarked, Trash2, Library } from "lucide-svelte";
  import { type KindleClient, type Book, fileSize } from "../kindle.svelte";
  import { selectionFromClick, type Selection } from "../library";
  import Button from "./Button.svelte";
  let {
    client,
    view,
    showLocal,
  }: { client: KindleClient; view: "list" | "grid"; showLocal: (path: string) => void } = $props();
  let selection = $state<Selection>({ paths: [], anchor: null });
  const books = $derived(
    client.state.books.filter(
      (b) => client.filter === "all" || (client.filter === "managed") === b.managed,
    ),
  );
  const selected = $derived(books.filter((b) => selection.paths.includes(b.id)));
  const current = $derived(selected[0]);
  function select(book: Book, event: MouseEvent) {
    selection = selectionFromClick(
      books.map((b) => b.id),
      selection,
      book.id,
      { toggle: event.ctrlKey || event.metaKey, shift: event.shiftKey },
    );
  }
</script>

{#snippet cover(book: Book, size: number)}
  {#if book.cover}
    <img
      alt=""
      class="h-full w-full object-contain"
      src={"/api/kindle/covers/" + book.cover}
      loading="lazy"
    />
  {:else}
    <BookOpen {size} class="text-app-muted" />
  {/if}
{/snippet}
<main class="min-w-0 flex-1 overflow-y-auto bg-app-view">
  {#if !client.connected}
    <p class="border-b border-app-border px-3 py-2 text-sm text-app-muted">
      Disconnected {books.length ? "· Last saved library" : ""}
    </p>
  {/if}
  {#if !books.length}
    <div
      class="grid h-full place-content-center justify-items-center gap-3 p-5 text-center text-sm text-app-muted"
    >
      <BookOpen size={36} />
      {client.connected
        ? "No books in this view."
        : client.state.devices.length > 1
          ? "Choose a Kindle in the sidebar."
          : "Connect your Kindle by USB to see its books."}
    </div>
  {:else}
    <ul
      class={view === "grid"
        ? "grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-3 p-3"
        : "py-1"}
    >
      {#each books as book (book.file)}
        <li>
          <button
            type="button"
            class="flex w-full gap-2 rounded-sm p-2 text-left hover:bg-app-quiet-hover {view ===
            'grid'
              ? 'flex-col'
              : 'items-center'} {selection.paths.includes(book.id) ? 'bg-app-selection' : ''}"
            title={book.file}
            aria-pressed={selection.paths.includes(book.id)}
            onclick={(e) => select(book, e)}
          >
            <span
              class="flex shrink-0 items-center justify-center bg-app-window {view === 'grid'
                ? 'aspect-[2/3] w-full'
                : 'h-10 w-7'}"
            >
              {@render cover(book, view === "grid" ? 34 : 16)}
            </span>
            <span class="min-w-0 flex-1 text-sm {view === 'grid' ? 'w-full' : ''}">
              <span class="block truncate">{book.title}</span>
              <span class="flex items-center gap-1 text-xs text-app-muted">
                {#if book.managed}<BookMarked size={12} /> Managed
                {:else}{book.file.split(".").pop()?.toUpperCase()}{/if}
                · {fileSize(book.size)}
              </span>
            </span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</main>
<aside class="w-96 shrink-0 overflow-auto border-l border-app-border bg-app-view p-4 text-sm">
  {#if current}
    <div class="mx-auto mb-4 flex h-64 items-center justify-center bg-app-window">
      {@render cover(current, 48)}
    </div>
    <h2 class="break-words text-base font-semibold">
      {selected.length > 1 ? selected.length + " books selected" : current.title}
    </h2>
    <dl class="my-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 break-words">
      {#if selected.length === 1}
        <dt class="text-app-muted">Series</dt>
        <dd>{current.series || "—"}</dd>
        <dt class="text-app-muted">Volume</dt>
        <dd>{current.number || "—"}</dd>
        <dt class="text-app-muted">Status</dt>
        <dd>
          {current.updated
            ? "Updated locally"
            : current.managed
              ? "Sent by Manga Tagger"
              : "Unmanaged"}
        </dd>
        <dt class="text-app-muted">File</dt>
        <dd class="break-all">{current.file}</dd>
      {/if}
      <dt class="text-app-muted">Size</dt>
      <dd>{fileSize(selected.reduce((n, b) => n + b.size, 0))}</dd>
    </dl>
    <div class="flex flex-col gap-2">
      {#if selected.length === 1 && current.local}
        <Button variant="secondary" onclick={() => showLocal(current.local)}>
          <Library size={16} class="mr-2" />Show in My library
        </Button>
      {/if}
      {#if selected.every((b) => b.managed)}
        <Button
          variant="secondary"
          disabled={!client.canSend}
          onclick={() => client.confirmRemove(selected)}
        >
          <Trash2 size={16} class="mr-2" />Remove from Kindle
        </Button>
      {/if}
    </div>
  {:else}
    <p class="text-app-muted">Select a book to see its details.</p>
  {/if}
</aside>
