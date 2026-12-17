# Spoken editing in the disposable desktop

The local editor experiment uses a screenshot, a command and the most recent insertion. It can select or replace a visible span, change two targets, operate on a line, undo recent dictation, split a paragraph, apply headings or insert a table. It understands some English and Danish variations. Expect refusals, incorrect selections and partial edits. Keep the experiment in the disposable window and use sample data.

[Measured results and limitations](WORKFLOW_RESULTS.md) · [Laptop exercises](LAPTOP.md)

## Replay the original spoken examples

With the policy and speech models built, generate [the local exchange recordings](WORKFLOW_DATA.md#replay-a-complete-exchange) and run `python3 workflow_demo.py` from the lab shell. The command renders four fixed examples in disposable editors. It prints a path to one offline HTML file containing their command audio, recognized words and captured frames. The corrections start with a simulated paste. A verified edit requires the expected saved document. Choose **Result** to jump to the last frame, **Play** to step through the inputs, or click the image to zoom. No browser extension or web server is needed.

This demonstration uses one synthetic voice per language. Its four examples illustrate behavior. Use the [measured results](WORKFLOW_RESULTS.md) for broader accuracy and failure counts.

## Try it

Run from `bench/computer-use` inside `nix-shell shell.nix` on Linux. Use the [collection and training instructions](WORKFLOW_DATA.md) to create the weights, support bank and language model files under `/data/eckermann/computer-use`. The small policies use ONNX Runtime on CPU. Only the optional speech recognizer and older vision models can need a GPU.

```sh
python3 workflow_try.py --model small-compact --sample --text 'Change Oslo to Berlin'
python3 workflow_try.py --model small-role --lang da --sample --text 'Markér Paris'
python3 workflow_try.py --model small-role --document 'Meeting notes' \
  --dictate ' My extra paragraph.' --text 'Undo what I just dictated'
```

Try a longer command in Writer. The title must be on its own line. The final paragraph must fit on one visible line and have a single internal sentence boundary.

```sh
python3 workflow_try.py --model small-role --editor writer \
  --document $'Trip report\nOur team left from Bristol at noon.\nField notes\nWe first visited Madrid. Others stayed in Lisbon.' \
  --text 'Split the final paragraph between the sentences. Make the line above it a heading and put a table below it with three rows and four columns.' --trace
```

The runner prints the proposed plan, outcome, duration and saved document. The optional local replay contains the command, screen images and actions. Omit `--trace` to skip saving the replay. Use `--wav recording.wav` in place of `--text` after building the [speech helper](README.md#speak-a-command).

For a live session, run `python3 session.py --model small-role --sample --lang en` in a graphical session. Use `--editor writer` for the short title and two-word sample. Tap F2 to start, then hold F2 while speaking an edit. Release to submit. Escape cancels. See [the window guide](README.md#try-the-focused-lab-window) for dictation buffering and cancellation. The worker starts reading the screen as you speak and reuses a reading only for an identical frame. It drops the local controller after a minute of inactivity.

The live workflow remembers one post-paste screen for up to 60 seconds. A new command using this context requires a visible change from the paste, a matching screen and a stationary pointer. A single narrow blinking caret is tolerated. If this check fails, the session pauses and clears the reference. Screen comparison cannot establish the contents of the application's undo stack. The scripted trials start with their own fresh editor and insertion and do not test continuity across live turns.

A request with three cells and four columns does not establish a row count. The planner can ask for both dimensions. Answer once within 30 seconds, for example “three rows and four columns”. The same screen and pointer must still be present. A blinking caret can change a narrow strip of pixels. A different command cannot act as the answer. Use `--answer` for text or `--answer-wav` for a recorded answer. The runner decodes the answer only after a question about table dimensions. A low-scoring answer clears the question. Repeat the entire request then, or when asked to clarify something else. Any change already made before a pause can remain in the document.

To replay a spoken exchange with your own local recordings, use a command file and a separate answer. The initial command might ask to split the last paragraph, make the preceding line a heading and insert a table with three cells and four columns. The answer can specify three rows and four columns.

```sh
python3 workflow_try.py --editor writer --wav command.wav --answer-wav answer.wav \
  --document $'Trip report\nOur team left from Bristol at noon.\nField notes\nWe first visited Madrid. Others stayed in Lisbon.' --trace
```

## What runs

- The model predicts a sequence of keyboard chords, text spans, pointer selections or a no-input response. It can copy from speech, recent dictation or words read on screen. The compact model uses one CPU pass. The contextual model adds pretrained word representations of the spoken request.
- Before any input, the controller checks the whole proposed sequence. It restricts destructive keys, demands a visible anchor and literal replacement text, and checks both numbers against their units. A command of two words or fewer needs more context to target a one- or two-letter word. Some programs require visible menus or a specific document arrangement. Unsupported sequences pause.
- The single-command runner now defaults to `small-role`. This adds a check on the original words of a replacement before the verifier masks them. Build it with [the copy check instructions](WORKFLOW_DATA.md#check-which-words-the-speaker-wants-inserted). Use `--model small-context` for the preceding policy.
- The optional language check compares the proposed action sequence with examples of similar requests. The default minimum similarity is 0.86. The closest request embedding by cosine similarity must support the proposed action. The undo check also requires agreement from at least five of the eight nearest examples when built with `--repairs`. For controlled comparisons use `--support 0` to disable this check. All physical input checks remain active.
- During execution the controller checks for a stale screen or pointer, verifies selection highlights and rereads replacements. It checks the paragraph split before continuing a multi-section edit. It looks for the dimension fields before typing in a table dialog, then measures grid lines. The model never reads the document file or the application's accessibility tree.
- The grader runs separately after the action loop. It checks full text and selection in Mousepad and Geany or saved ODT paragraphs, headings and grid dimensions in Writer. The controller cannot see those answers. A visible change can still be the wrong change.

## Evaluate

```sh
export W=/data/eckermann/computer-use/workflows
python3 workflow_trials.py --model small-role --suite development --support 0.86 > "$W/dev.jsonl"
python3 workflow_trials.py --summary "$W/dev.jsonl" --by app
LAB_WORKFLOW=1 LAB_WINDOW=1 LAB_DESKTOP=1 xvfb-run -a python3 -m unittest -v
```

Training and tests are independent of normal dictation. The optional workflow integration test uses `small-compact` by default. Override with `LAB_WORKFLOW_MODEL`. For sharded evaluation, use `--shards N --shard I` with indices from zero through N minus one and give the summary all shards. It rejects missing and duplicated trial IDs. Trial logs include proposed input and can contain text even without `--debug`. Keep them private.

The development, legacy, challenge, mismatch, sections and dialogues suites exercise generated requests, difficult wording, unsuitable editors and longer workflows. The boundaries suite tests repeated targets, punctuation and phrases. The overlap suite tests corrections and other commands that share words with a recent dictation. The frozen suite checks the digest of separate hand-authored documents and requests. The [transfer suite](WORKFLOW_DATA.md#fresh-transfer-set) adds 80 new commands that can be run with fresh speech recognition. Voice-text supplies the intended command, voice uses eSpeak NG and piper uses a neural voice. Each speech suite has a development variant ending in `-dev`. See [speech checks](WORKFLOW_DATA.md#recorded-speech-checks) for the distinction between recorded dictation and generated commands.

## Measure on a laptop without sending input

To reduce resident memory on the inference machine, build an indexed vocabulary and a read-only quantized embedding table on Linux. Run this step after fetching the pinned multilingual weights. The inference loader uses the mapped files when available. Model fitting still uses the original files.

```sh
bash learn.sh workflow_light.py
LAB_MAPPED=1 python3 -m unittest test_workflows.Training.test_disk_backed_language_model
python3 workflow_bench.py --make small-role --support 0.86
```

The converter moves the initial word lookup outside the graph. It retains the original quantized bytes. The tokenizer loads the possible pieces for each normalized request and runs the same unigram decoder on them. A reserved token or excessively long command is rejected. The converted files live in `models/multilingual/mapped` under the project data root.

The last command prints a private folder under `/data/eckermann/computer-use/portable`. It includes local weights, three fixed synthetic screenshots, word boxes and a checksum manifest. It contains no microphone audio, real desktop captures or training cache. Omit `--support` when making the bundle to benchmark a policy without the verifier. Only use trusted local bundles. Checksums detect corruption and do not authenticate the producer.

For a separate machine such as the target MacBook, use the same source revision and copy only the desired timing folder. From this directory use Python 3.11 or newer with NumPy, Pillow, ONNX Runtime and tokenizers. The read-only benchmark requires neither a display nor input permissions. It never loads the Linux guest when reading a bundle.

```sh
python3 workflow_bench.py --bundle /path/to/timing-folder --repeat 30
```

The default reuses the saved word boxes. Add `--ocr` to read the screenshots on every pass using tesserocr with `TESSDATA_PREFIX` pointing to the trained English and Danish data. Run each configuration in a fresh process. The output gives process peak memory, load time and median and 95th percentile durations after a warm-up. It checks decision stability across repetitions. Timings cover reading, planning, static checks and optional language verification. They exclude speech recognition, display capture, dynamic input checks and application response. The nine prompts exercise a range of lengths and do not establish accuracy.

## Interpreting pauses and timing

For audio commands, workflow sessions and the WAV runner ask for repetition if any scored token falls below 0.5. Rebuild the speech helper to provide these scores. An older helper with missing scores will keep pausing. The optional second transcription with `--cross-check` can still share errors with the first. Use `--speech-floor 0` only to measure the effect of removing this check.

The scripted runners give a newly opened Writer window one second to finish its initial toolbar repaint. A preceding clipboard paste in a plain editor gets 200 ms to appear. Trial timing starts after that setup and ends before grading. The focused window does not inject either delay into an active session.

To continue a long trial use `--resume "$W/results.jsonl"` instead of redirecting stdout. Reuse the same revision and local model files. The runner locks a shard, verifies that its existing trial IDs and settings form a matching prefix and appends the remaining cases. It does not repair truncated data, detect changes to the weights or re-run failed cases. Use separate files for each configuration. The corrections suite includes similar requests with and without a recent insertion.

## Try your own words on a laptop

Make a local bundle on Linux with the extra visual exercises. This step uses fixed examples and checks the final saved document or selection in each isolated application. The printed folder includes the runner and a copy of the [laptop guide](LAPTOP.md). Copy that folder to the test machine. Use the timing dependencies above and Tkinter.

```sh
python3 workflow_bench.py --make small-role --support 0.86 --practice
python3 workflow_practice.py --bundle /path/to/folder --lang da
```

For an optional recording benchmark, create the bundle inside the voices shell after fetching the Piper voices.

```sh
nix-shell voices.nix --run 'python3 workflow_bench.py --make small-role --support 0.86 --practice --recordings'
```

This adds 24 synthetic WAVs to the local package. Use the [native speech helper instructions](LAPTOP.md#optional-recorded-speech-benchmark) on the receiving machine. Only the recorded benchmark needs the extra helper, speech weights and VAD. Neither the speech weights nor the Linux helper is included.

The window shows a before image and a goal without suggesting command wording. Use English or Danish. Type into the field or use your regular dictation tool. Return checks the command and Return again advances. If asked for the table dimensions, give the number of rows and columns. The static exercise allows one answer without a time limit and counts the two turns together. Escape closes the window. The practice tool never opens a microphone, reads your screen or dispatches input. The field only receives the final text from your dictation tool.

The local planner sees the saved word boxes, your request and the recent insertion when there is one. The goal and reference actions are withheld from it. The score counts exact action sequences after the static checks. Other valid ways to reach the goal can score as different. The twelve tasks all have an intended edit. They do not measure refusals on unrelated commands. Timing excludes dictation, reading pixels and interacting with the application.

By default, the window saves no answers. To study your phrasing locally, add `--save-phrases /path/to/new.jsonl`. This creates a private file with the exact submitted text including answers, task identifiers, outcomes and policy digest. Only include phrases you mean to keep. Skips are recorded as empty answers. No file is sent anywhere or added to training. Run `python3 workflow_practice.py --bundle /path/to/folder --review /path/to/new.jsonl` to rescore the same wording. Use the same version of the exercises for comparisons.
