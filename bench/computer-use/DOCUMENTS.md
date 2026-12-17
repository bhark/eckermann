# Editing visible words

This experiment asks whether a small local controller can find the right occurrence of a word, edit it and check the result using screen pixels. It runs only in the [disposable desktop](README.md). The window still defaults to the general controller. A document adapter replaces that controller for the whole session. It does not choose automatically between the two.

## Try it

Follow the [training instructions](LEARNING.md) through the intent adapter, then run the collection and export commands below. Build the [speech example](README.md#speak-a-command) before using the focused window.

```sh
python3 session.py --model policy-pages-10000-1 --lang da
```

Tap F2 and dictate “Vi tager toget fra Paris til Berlin”. Hold F2, say “Ret Berlin til Madrid” and release. Try “Markér Paris” next. Check the editor after each request. Text dictated after a selection can replace it. Escape cancels the session. A pause can leave part of a request applied. Restart the window for a clean document.

The lab captures 1920 × 1080 frames. Tesseract reads Danish and English from a high-contrast region. The model receives a small overview and up to 20 lines of recognized text. The reader can start during a speech preview. A prepared reading is reused only for an identical image. The OCR worker and controller unload after a minute of inactivity.

The controller can ask a question or plan up to eight actions. It identifies a word and optionally its occurrence. The executor maps this to a physical double click. It can paste a single alphanumeric word copied from the request after a selection. It rejects malformed plans, missing or uncertain targets, unspecified duplicates and edits whose earlier replacements could change later word references. It checks the screen and pointer before each input, looks for a local highlight and reads back the insertion near the original word. A failed read gets one closer look. When a tall cursor touches the word, the retry crop ends at that stroke. Input is never repeated to verify it. Each later target is located again on the changed screen.

The window also checks multi-sentence requests. It compares the full plan with independent plans for each sentence before dispatch. It pauses on disagreement or more than four sentences. Abbreviations, speech punctuation and references between sentences can cause false pauses.

These checks cannot establish whether the model understood every part of a request. OCR can miss an occurrence. A highlight can be misleading. A correct edit can be followed by a pause. The specialist does not support paragraph restructuring, formatting or creating tables. The controller never receives the file, reference answers or clipboard contents. Guest setup, demonstration collection and independent grading can inspect them.

## Reproduce the training

Use the lab shell on Linux. Keep training and inference artifacts under the project data directory. Reduce collection workers on smaller machines. The collector resumes completed pages and keeps only trials where both the copied selection and the resulting document match. Layout, zoom, names, wording and numbers vary. The training desktop shortens the click grouping interval during collection. Test desktops use the normal setting.

```sh
export D=/data/eckermann/computer-use
python3 fetch.py tiny omni
python3 collect_pages.py --pages 240 --workers 14
bash learn.sh train.py --pages --count 2000 --batch 4
bash learn.sh convert.py policy-pages-2000-1
python3 collect_pages.py --pages 860 --workers 18
PYTORCH_ALLOC_CONF=expandable_segments:True bash learn.sh train.py --extend-pages --count 10000 --batch 6
bash learn.sh convert.py policy-pages-10000-1
```

Check the cumulative accepted count after collection. If fewer than 10,000 pass, increase the page count. Both stages also include clarification examples and pairs composed from independently verified edits. The combined sequences are scored separately at evaluation. The extension skips the first 2,000 individual examples and uses a lower learning rate. The number of pages, phrasing and layout diversity all change, so this comparison cannot isolate the effect of dataset size.

## Compare controllers

```sh
python3 perception.py > "$D/fields.jsonl"
python3 perception.py --summary "$D/fields.jsonl"
python3 perception.py --profile
for app in pad geany
do
  for n in 2000 10000
  do
    python3 document_trials.py --model "policy-pages-$n-1" --app "$app" > "$D/paired-$app$n.jsonl"
  done
done
python3 document_trials.py --summary "$D"/paired-*.jsonl
for n in 2000 10000
do
  python3 document_trials.py --resident --model "policy-pages-$n-1" --start 4 --count 4 > "$D/layouts-$n.jsonl"
done
python3 document_trials.py --summary "$D"/layouts-*.jsonl
for app in pad geany
do
  python3 document_trials.py --resident --check-parts --model policy-pages-10000-1 --app "$app" > "$D/finalword-$app.jsonl"
done
python3 document_trials.py --resident --check-parts --model policy-pages-10000-1 --start 4 --count 4 > "$D/finalword-new.jsonl"
python3 document_trials.py --summary "$D/finalword-pad.jsonl" "$D/finalword-geany.jsonl"
python3 document_trials.py --summary "$D/finalword-new.jsonl"
CUDA_VISIBLE_DEVICES="" python3 document_trials.py --resident --device cpu --check-parts --count 1 --model policy-pages-10000-1 > "$D/final-word-cpu.jsonl"
python3 document_trials.py --summary "$D/final-word-cpu.jsonl"
LAB_PAGES=1 LAB_MODEL=1 LAB_WINDOW=1 LAB_DESKTOP=1 xvfb-run -a python3 -m unittest -v
```

Each page has six requests in English and Danish. Scoring requires exact final text and selection plus a completion signal. An absent target requires an unchanged document, a pause or question and no input. The report lists trial count, passes, exact final states, wrong text, false completions, total milliseconds and time to first physical input. Times are median and 90th percentile, excluding desktop and server startup. Wrong text includes partial edits. A stopped trial can reach the right state. A false completion can leave the original document unchanged. Keep reports for different page sets separate.

Use `--view high` or `--view crop` to change the model image. Document trials always use OCR for targeting. The separate perception benchmark isolates the effect of reading without OCR. Use `--inspect` to allow a single request for a closer look. The optional zoom takes normalized full-screen coordinates and sends no desktop input. Use `--check-parts` for sentence agreement and `--resident` for the window's in-process reader. Without it, each reading starts a separate OCR process. Use `--device cpu` for CPU inference.

The general desktop comparison uses a different adapter. In stages mode a 2B model proposes one to four goals from the initial screen. The 0.8B controller works on one goal at a time. It must attempt input before advancing past an intermediate goal. The global time and step limits cover the whole request. Each action still requires a current frame. The planner can omit or invent goals, and completion depends on the controller's assessment.

```sh
for mode in solo stages
do
  python3 lab.py --model policy-intent-1 --mode "$mode" --video --width 960 --frames 1 --split held --trace
done
```

Pass the two printed run directories to `python3 report.py`. Traces include screenshots and request text.

## Check Danish recognition

The speech example supports a second decode of the same recording with a short prompt. In the window, `--cross-check` pauses for repetition if the two transcripts differ after case and punctuation normalization. The prompt may include capitalized words from a preview of the same command. Matching transcripts can still be wrong. The option stays off by default.

```sh
curl -fLsS https://huggingface.co/datasets/google/fleurs/resolve/main/data/da_dk/test.tsv -o "$D/da-test.tsv"
python3 speech_check.py
python3 speech_check.py --script
python3 speech_check.py --commands "$D/recordings"
```

The first check uses the [Danish test audio archive](https://huggingface.co/datasets/google/fleurs/resolve/main/data/da_dk/audio/test.tar.gz) at `/data/eckermann/live-dictation/fleurs-da-test.tar.gz` and verifies the reference file digest. The script prints filenames and Danish commands for a separate recording set. Supply 16 kHz mono WAV files. The offline command comparison uses the preceding dictation as context. It reports word errors and disagreements and never drives the desktop. To measure downstream effects, use the same recordings with `lab.py --split contrast --lang da --wav-dir "$D/recordings"` and the general controller.
