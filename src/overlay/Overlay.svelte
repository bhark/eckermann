<script lang="ts">
  import { emit, listen } from "@tauri-apps/api/event";
  import { onMount } from "svelte";
  import { flow } from "../flow";

  type Event =
    | { kind: "recording"; value: boolean }
    | { kind: "level"; value: number }
    | { kind: "preview"; value: string }
    | { kind: "pending"; value: number }
    | { kind: "notice"; value: string };

  const MAX_WIDTH = 520;
  const READING_WINDOW_MS = 400;
  // overlay.rs puts the window under the menu bar on macOS
  const top = navigator.userAgent.includes("Mac");

  let shown = $state(false);
  let recording = $state(false);
  let preview = $state("");
  let pending = $state(0);
  let notice = $state("");
  let textWidth = $state(0);
  let keepEnd = $state(false);
  let lastReading = 0;
  let lastWords = 0;
  let reveal: number | undefined;
  // 0 to 1; read every frame, so not reactive
  let voice = 0;
  let floorDb = Infinity;
  let canvas: HTMLCanvasElement;

  function showPreview(next: string) {
    if (next === preview) return;
    // Keep the end in place when the opening words move onto the page.
    keepEnd = !!next && preview.endsWith(next);
    preview = next;
  }

  function updatePreview(next: string) {
    window.clearTimeout(reveal);
    // A single guess can add an entire invented sentence. Give a sudden
    // expansion one more reading before opening the bubble all the way.
    // Let the first reading and slow updates through in full.
    const now = performance.now();
    const words = next ? next.split(" ") : [];
    const limit = Math.max(4, lastWords + 2);
    const burst = lastWords > 0 && now - lastReading < READING_WINDOW_MS && words.length > limit;
    lastReading = now;
    lastWords = words.length;
    if (burst) {
      showPreview(words.slice(0, limit).join(" ") + "…");
      // The speaker may pause, or the next reading may take longer.
      reveal = window.setTimeout(() => showPreview(next), READING_WINDOW_MS);
    } else {
      showPreview(next);
    }
  }

  listen<boolean>("shown", (e) => (shown = e.payload));
  listen<Event>("overlay", ({ payload: e }) => {
    if (e.kind === "recording") {
      recording = e.value;
      if (recording) notice = "";
      voice = 0;
      floorDb = Infinity;
    } else if (e.kind === "level") {
      const db = 20 * Math.log10(Math.max(e.value, 3e-5));
      // noise floor drops to any quieter moment and creeps up 3 dB/s, so mic gain does not matter
      floorDb = Math.min(db, floorDb + 0.1);
      voice = Math.min(1, Math.max(0, (db - floorDb - 6) / 20));
    } else if (e.kind === "preview") {
      updatePreview(e.value);
    } else if (e.kind === "pending") pending = e.value;
    else notice = e.value;
  });

  // line breaks would collapse to nothing in the one-line preview
  let [reason, heard] = $derived(notice.split("\n", 2));
  let text = $derived(reason || preview.replaceAll("\n\n", " ¶ ").replaceAll("\n", " ↵ "));

  const energy = () => (recording ? voice : pending > 0 ? 0.35 : 0);

  // Build the particle trails while the overlay is hidden, before the first key press.
  let frame: ReturnType<typeof flow>;
  onMount(() => {
    frame = flow(canvas);
    return () => window.clearTimeout(reveal);
  });
  let running = false;
  let leaving = false;

  $effect(() => {
    if (!shown) {
      leaving = true;
      // getAnimations also returns the leave transitions this change just started
      let interrupted = false;
      Promise.allSettled(canvas.getAnimations().map((a) => a.finished)).then(() => {
        if (interrupted) return;
        leaving = false;
        emit("overlay-left");
      });
      return () => { interrupted = true; };
    }
    leaving = false;
    if (running) return;
    running = true;
    let last = performance.now();
    const tick = (now: number) => {
      frame((now - last) / 1000, energy());
      last = now;
      // keep drawing through the leave transition, then rest
      if (shown || leaving) requestAnimationFrame(tick);
      else running = false;
    };
    requestAnimationFrame(tick);
  });
</script>

<div class="stage" class:shown class:top>
  <div
    class="glass pill"
    class:open={shown && !!text}
    class:keepEnd
    class:notice={!!notice}
    class:clipped={!notice && textWidth > MAX_WIDTH}
    style:width="{Math.min(textWidth, MAX_WIDTH)}px"
  >
    <span bind:clientWidth={textWidth}>
      {text}
      {#if heard}<small>“{heard}”</small>{/if}
    </span>
  </div>
  <canvas class="orb" bind:this={canvas}></canvas>
</div>

<style>
  .stage {
    height: 100%;
    box-sizing: border-box;
    padding-bottom: 48px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: flex-end;
    gap: 12px;
    font: 15px/1 system-ui, sans-serif;
    color: #f2e6d2;
    --travel: 170px;
    --lift: 8px;
  }
  .stage.top {
    flex-direction: column-reverse;
    padding: 16px 0 0;
    --travel: -170px;
    --lift: -8px;
  }
  .pill {
    height: 34px;
    border-radius: 17px;
    display: flex;
    align-items: center;
    opacity: 0;
    translate: 0 var(--lift);
    transition:
      width 280ms cubic-bezier(0.2, 0.9, 0.25, 1),
      opacity 160ms,
      translate 220ms cubic-bezier(0.16, 1, 0.3, 1),
      background-color 300ms;
  }
  .pill.open {
    opacity: 1;
    translate: 0 0;
  }
  .pill.keepEnd, .pill.clipped {
    justify-content: flex-end;
  }
  .pill.notice {
    height: auto;
    min-height: 34px;
    justify-content: center;
    text-align: center;
    background: rgb(122 54 30 / 0.86);
  }
  .pill.notice span {
    box-sizing: border-box;
    max-width: 520px;
    overflow: hidden;
    text-overflow: ellipsis;
    line-height: 21px;
    padding-block: 5px;
  }
  .pill small {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    font-size: 13px;
  }
  .pill.clipped {
    mask-image: linear-gradient(to right, transparent, #000 48px);
  }
  .pill span {
    flex: none;
    padding: 0 16px;
    white-space: nowrap;
  }
  .orb {
    width: 76px;
    height: 76px;
    flex-shrink: 0;
    /* Shrink, then sink back beyond the edge of the screen. */
    translate: 0 var(--travel);
    scale: 0.6;
    opacity: 0;
    transition:
      scale 240ms cubic-bezier(0.5, 0, 0.75, 0),
      translate 380ms 160ms cubic-bezier(0.55, 0, 1, 0.45),
      opacity 180ms 360ms;
  }
  .shown .orb {
    /* Only the orb springs into place. The words stay at reading size. */
    translate: 0 0;
    scale: 1;
    opacity: 1;
    transition:
      translate 620ms cubic-bezier(0.16, 1, 0.3, 1),
      scale 560ms 420ms cubic-bezier(0.34, 1.56, 0.64, 1),
      opacity 160ms;
  }
  @media (prefers-reduced-motion: reduce) {
    .pill, .orb, .shown .orb {
      transition: none;
    }
  }
</style>
