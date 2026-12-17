# Spoken editing in the disposable desktop

The local editor experiment uses a screenshot, a command and the most recent insertion. It can select or replace a visible span, change two targets, operate on a line, undo recent dictation, split a paragraph, apply headings or insert a table. It understands some English and Danish variations. Expect refusals, incorrect selections and partial edits. Keep the experiment in the disposable window and use sample data.

## Try it

Run from `bench/computer-use` inside `nix-shell shell.nix` on Linux. Use the [collection and training instructions](WORKFLOW_DATA.md) to create the weights, support bank and language model files under `/data/eckermann/computer-use`. The small policies use ONNX Runtime on CPU. Only the optional speech recognizer and older vision models can need a GPU.

```sh
python3 workflow_try.py --model small-compact --sample --text 'Change Oslo to Berlin'
python3 workflow_try.py --model small-context --lang da --sample --text 'Markér Paris'
python3 workflow_try.py --model small-context --document 'Meeting notes' \
  --dictate ' My extra paragraph.' --text 'Undo what I just dictated'
```

Try a longer command in Writer. The title must be on its own line. The final paragraph must fit on one visible line and have a single internal sentence boundary.

```sh
python3 workflow_try.py --model small-context --editor writer \
  --document $'Trip report\nOur team left from Bristol at noon.\nField notes\nWe first visited Madrid. Others stayed in Lisbon.' \
  --text 'Split the final paragraph between the sentences. Make the line above it a heading and put a table below it with three rows and four columns.' --trace
```

The runner prints the proposed plan, outcome, duration and saved document. The optional local replay contains the command, screen images and actions. Omit `--trace` to skip saving the replay. Use `--wav recording.wav` in place of `--text` after building the [speech helper](README.md#speak-a-command).

For a live session, run `python3 session.py --model small-context --sample --lang en` in a graphical session. Use `--editor writer` for the short title and two-word sample. Tap F2 to start, then hold F2 while speaking an edit. Release to submit. Escape cancels. See [the window guide](README.md#try-the-focused-lab-window) for dictation buffering and cancellation. The worker starts reading the screen as you speak and reuses a reading only for an identical frame. It drops the local controller after a minute of inactivity.

A request with three cells and four columns does not establish a row count. The planner can ask for both dimensions. Answer once within 30 seconds, for example “three rows and four columns”. The same screen and pointer must still be present. The text runner accepts this short answer with `--answer`. For other questions, repeat the complete edit. Any change already made before a pause can remain in the document.

## What runs

- The model predicts a sequence of keyboard chords, text spans, pointer selections or a no-input response. It can copy from speech, recent dictation or words read on screen. The compact model uses one CPU pass. The contextual model adds pretrained word representations of the spoken request.
- Before any input, the controller checks the whole proposed sequence. It restricts destructive keys, demands a visible anchor and literal replacement text, and checks both numbers against their units. Some programs require visible menus or a specific document arrangement. Unsupported sequences pause.
- The optional language check compares the proposed action sequence with examples of similar requests. The default minimum similarity is 0.97. Cosine similarity measures the distance between example and request embeddings. For controlled comparisons use `--support 0` to disable this check. All physical input checks remain active.
- During execution the controller checks for a stale screen or pointer, verifies selection highlights and rereads replacements. It checks the paragraph split before continuing a multi-section edit. It looks for the dimension fields before typing in a table dialog, then measures grid lines. The model never reads the document file or the application's accessibility tree.
- The grader runs separately after the action loop. It checks full text and selection in Mousepad and Geany or saved ODT paragraphs, headings and grid dimensions in Writer. The controller cannot see those answers. A visible change can still be the wrong change.

## Evaluate

```sh
export W=/data/eckermann/computer-use/workflows
python3 workflow_trials.py --model small-context --suite development --support 0.97 > "$W/dev.jsonl"
python3 workflow_trials.py --summary "$W/dev.jsonl" --by app
LAB_WORKFLOW=1 LAB_WINDOW=1 LAB_DESKTOP=1 xvfb-run -a python3 -m unittest -v
```

Training and tests are independent of normal dictation. The optional workflow integration test uses `small-compact` by default. Override with `LAB_WORKFLOW_MODEL`. For sharded evaluation, use `--shards N --shard I` with indices from zero through N minus one and give the summary all shards. It rejects missing and duplicated trial IDs. Trial logs include proposed input and can contain text even without `--debug`. Keep them private.

The development, legacy, challenge, mismatch, sections and dialogues suites exercise generated requests, difficult wording, unsuitable editors and longer workflows. The frozen suite checks the digest of separate hand-authored documents and requests. Voice-text supplies the intended command, voice uses eSpeak NG and piper uses a neural voice. Each speech suite has a development variant ending in `-dev`. See [speech checks](WORKFLOW_DATA.md#recorded-speech-checks) for the distinction between recorded dictation and generated commands.
