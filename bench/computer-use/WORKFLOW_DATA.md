# Data for spoken editing experiments

The lab combines distinct kinds of evidence. A human demonstrating a desktop task gives an example of a possible next action. A checked application run tells us whether an edit actually worked. A recording of someone reading a sentence tests dictation. None of the imported data pairs human-spoken editing commands with verified desktop outcomes.

All paths below are relative to `bench/computer-use`. Use the Linux environment in [the lab guide](README.md) and the Python training environment in [the training guide](LEARNING.md). All source data, derived examples, recordings, scores and model artifacts stay under `/data/eckermann/computer-use`. Use a private, fresh data directory for a new experiment. Collection reuses existing records, including previously generated voices. Do not mix data from different revisions in the same directory.

## Provenance

| Source | Use | Attribution and terms at the pinned revision |
| --- | --- | --- |
| [ServiceNow VideoCUA](https://huggingface.co/datasets/ServiceNow/VideoCUA/tree/6ecc530df848f916bf0d195c66823ef8363abb93) | Pre-action frames in Writer, Gedit and ONLYOFFICE Document Editor | The [dataset card](https://huggingface.co/datasets/ServiceNow/VideoCUA/blob/6ecc530df848f916bf0d195c66823ef8363abb93/README.md) declares MIT. Its separate license link was missing at this revision. |
| [xlangai AgentNet](https://huggingface.co/datasets/xlangai/AgentNet/tree/d76ee50a63fad81cfdbe576416757d7c2091ed50) | Annotated screenshots from Ubuntu and the combined Windows/Mac archive, plus unrelated training requests for rejection tests | [MIT, The OpenCUA Authors](https://huggingface.co/datasets/xlangai/AgentNet/blob/d76ee50a63fad81cfdbe576416757d7c2091ed50/LICENSE.txt) |
| [Danish Foundation Models, Danish Dynaword](https://huggingface.co/datasets/danish-foundation-models/danish-dynaword/blob/01d4b48cec5dca1fb2bf9238b95284604b340b59/README.md) | 6,000 passages each from municipal committee records, Danish speeches and TV2 Nord news | The dataset lists these three components as CC0. Other components have different terms. |
| [Google FLEURS](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd) | English and Danish training transcripts for long insertions, test read speech for evaluation | [CC BY 4.0](https://huggingface.co/datasets/google/fleurs/blob/70bb2e84b976b7e960aa89f1c648e09c59f894dd/README.md), FLEURS by Conneau and colleagues. The lab selects, filters, transcribes and embeds excerpts in generated documents. |
| [Piper voices](https://huggingface.co/rhasspy/piper-voices/tree/614fc090ceb399b07c52e6c9e4c8cc6523a44b9f) | Optional synthetic follow-up speech | See the individual model cards downloaded with the medium Danish talesyntese and US English lessac voices. |

Review the original terms before redistributing any derived material. Public screens, logs and transcripts may contain identifying information. Pattern filters reduce exposure but do not anonymize the data. Keep the local material private. No imported program or recorded gesture is executed. Corpus commands enter training as data. The live desktop collector dispatches its own bounded demonstrations in disposable guests.

## Import

```sh
umask 077
export D=/data/eckermann/computer-use
export W=$D/workflows
python3 workflow_sources.py
nix-shell sources.nix --run 'python3 workflow_text.py'
nix-shell sources.nix --run 'python3 workflow_video.py --workers 4'
nix-shell shell.nix
python3 workflow_agentnet.py --tasks 128 --per-task 5 --workers 3
python3 workflow_video.py --summary
```

`workflow_sources.py` accepts individual local filenames to limit downloads. It checks lengths and SHA-256 digests and can reuse the lab's existing verified Danish test files. The AgentNet importer also fetches byte ranges from pinned multipart ZIPs. It validates response ranges, size limits, local headers and CRCs. It accepts a small subset of literal annotations, parsed as syntax without evaluation. The archive name alone cannot identify how many demonstrations used macOS.

The VideoCUA reader samples approximately 150 ms before an annotated input. Filtering and timing can leave gaps in a trajectory. Keep equivalent instructions, including variants that differ only by digits or punctuation, in one partition. The validation recordings test next-action agreement. Different valid ways to complete a task can score as misses. Near-duplicate tasks and visually similar screens can still occur across partitions.

## Collect and check generated demonstrations

```sh
python3 workflow_collect.py --pages 2100 --workers 6
python3 workflow_recent.py --count 1200 --workers 4
python3 workflow_writer.py --count 1200 --workers 3
python3 workflow_refresh.py --pages 2100 --recent 1200 --rich 1200
python3 workflow_data.py --pages 2100 --recent 1200 --rich 1200 --refreshed
python3 workflow_recent.py --dictated --count 2000 --workers 5
python3 workflow_writer.py --sections --count 1000 --workers 5
```

The plain-text collector checks the whole document and exact selection. The Writer collector saves a real ODT and checks its paragraphs, heading levels and table dimensions. A Writer action sequence can have several equivalent generated requests. No-input examples have an intended policy label. The extra phrasings, simulated transcripts and counterfactuals are synthetic. Counts of requests, desktop runs and human demonstrations measure different things.

The refresh pass reads screenshots again with the same screen reader used at inference. The loader rejects stale readings. The long-dictation collector uses that reader directly. It groups English and Danish translations of the same FLEURS sentence by source ID and excludes test IDs. It uses the original training transcript as the inserted text. Validation holds out whole source documents where available, otherwise whole screens by index. The development suite uses separate generated documents and partly shared language templates.

The last collection pass creates documents with earlier sections, a final title and a two-sentence paragraph. It keeps an action demonstration only if the resulting file preserves earlier paragraphs and has the exact expected heading, table and split text. If OCR cannot locate the split point, the collector checks that the original file is intact and assigns a no-input target. In one run 979 of 1,000 screens supplied verified edits and 21 supplied only no-input examples. This is a measurement of the scripted collector.

## Fit the local editing models

Run these commands from the lab shell with training dependencies installed. The compact model learns from text and word positions supplied by OCR. The contextual version also receives subword embeddings from [multilingual MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). Both predict complete action sequences. Neither needs the human-trajectory adapter. The optional verifier embeds delexicalized commands and compares support for the proposed sequence with support for other sequences, including requests to do nothing.

```sh
python3 fetch.py multilingual
python3 workflow_verify_fit.py --threads 3 --dictated 2000 --sections 1000 --paraphrases --repairs
export OMP_THREAD_LIMIT=6
train_editor() {
  bash learn.sh -u workflow_small_fit.py --checkpoint --pages 2100 --recent 1200 \
    --rich 1200 --dictated 2000 --sections 1000 --refreshed --augment --contrasts \
    --paraphrases --device cpu --threads 6 --epochs 14 --batch 96 --seed 237 "$@"
}
train_editor --name small-compact
train_editor --name small-context --contextual
```

The verifier's `--repairs` option builds a separate set of undo examples. It includes discussion, negation, cancellation and references to other changes. The controller rejects an undo without a recent insertion before consulting this set. A proposed undo must have a closer positive example than any negative, meet the minimum similarity and have a strict majority of positive examples among the eight closest neighbors.

For a separate training experiment, run `train_editor --contextual --initial small-context --repairs --epochs 5 --lr 0.00035 --name small-repair`. This initializes from the best saved contextual policy. It samples 22 percent of the original examples alongside new phrasing for corrections. A positive undo requires a verified insertion and undo. The same kind of instruction without recent dictation has a no-input target. The regular contextual policy needs no additional fine-tuning.

The optional CPU checkpoint saves model and optimizer state after each epoch. Rerunning the same command validates the recipe and data digest and resumes from that point. Choose a new name to start over. Training the contextual model uses a local SQLite cache of word vectors. Only training and validation use this cache. The encoder reads the command directly during inference. Export compares the training implementation with CPU inference at several sequence lengths before replacing the local model.

The generated wording includes self-correction, omitted targets, cancellations, incomplete instructions, short answers to a question about table dimensions, requests to act later, and questions about how an edit works. The augmented labels are inferred from the verified original programs. Success on held-back screens from these templates measures consistency within this generator. Report independent live results separately.

## Recorded-speech checks

Build the speech example and fetch the speech models as described in [the lab guide](README.md). Generate both synthetic command sets in order. The second pass reuses the first pass's human dictations and editing requests.

```sh
python3 fetch.py voices
for lang in en da
do
  python3 workflow_speech.py --lang "$lang" --count 120
  nix-shell voices.nix --run "python3 workflow_speech.py --lang $lang --voice piper --count 120"
done
```

Each language uses the first 120 distinct test sentence IDs. A follow-up command targets the actual transcript, preserving the original recognition errors. eSpeak NG and Piper each synthesize the same command. Report dictation word error rate, exact normalized command transcription, and application success separately. The first 40 utterances per language are development data. Use the other 80 for final comparisons. No microphone, live mode switch or human-spoken command is measured by this test. Speech synthesis and recognition can vary between runs.

## Score recognition uncertainty

Rebuild the local speech example from this revision. After collecting both voice conditions, reuse the exact command WAVs to measure decoder token probabilities. Use the same backend for both conditions. This uses the helper’s default backend, which can include Vulkan on Linux even when CUDA devices are hidden.

```sh
for lang in da en
do
  for voice in piper espeak
  do
    python3 workflow_speech.py --lang "$lang" --voice "$voice" --count 120 --rescore
  done
done
```

This saves the transcription, token scores and audio digest beside each recording. Scoring skips already saved records and rejects audio changes. A rerun with different hardware can give different transcriptions. To compare the speech check on the same recordings, run each spoken suite with `--speech-floor 0` and `--speech-floor 0.5`. Without that flag the runner uses the original transcription. With the flag the runner uses the rescored transcription in both conditions. Recognition scores apply to the model's text pieces, excluding standalone ASCII punctuation and whitespace. They can be confidently wrong. They are separate from action confidence and language similarity.

## Check for unwanted input outside editing

`workflow_rejection.py` draws English requests mentioning unrelated tasks from the validation partition of AgentNet. It applies the same source filters and excludes the editing-related terms used for import. It deduplicates normalized requests, groups numeric variants and reserves a further hash partition for final reporting. The filter can include requests with more than one interpretation. It measures the tendency to act on an unrelated task in a visible editor.

```sh
python3 workflow_rejection.py --model small-compact small-context --split dev --support 0 0.86
```

The test takes screenshots of three sample documents and closes all three guests. Only then does it read the public requests into the planner. The first attempted input raises a local exception. No action reaches a desktop. The report contains aggregate counts. Use `--split test` once the candidate is fixed.

## Measure the path from audio to editor

Build the current speech helper, collect the fixed recordings and score them as above. The following example warms the recognizer on a development clip, reads the initial editor window before the timer, then submits a command WAV to the resident process. A change to the frame forces a new reading. Report recognition, first physical input and end of execution separately. First-input statistics exclude pauses and questions without input. The total includes those trials. The observed timings exclude capture of the command audio, model startup, opening the editor and final grading. They include decoding the file, recognizing the command, checking screen freshness and executing any actions. The live microphone path can also queue behind an unfinished dictation.

```sh
python3 workflow_trials.py --model small-context --support 0.86 --speech-floor 0.5 \
  --suite piper-dev --audio default --resume "$W/timed.jsonl"
python3 workflow_trials.py --summary "$W/timed.jsonl" --by lang
```

Compare with `--audio default-short` in a new results file. The shorter context covers the speech and retains at least 768 extra encoder positions, capped at the full context. It leaves the final decoder's retry and token limits unchanged. The production dictation path is unchanged. Set `--audio cpu` or `cpu-short` to explicitly disable GPU recognition. This setting is independent of the planner's device. On x86 a generic build without vector instructions can be extremely slow.

For a separate optimized Linux build, first check that the host supports SSE4.2, AVX, AVX2, FMA and F16C. Use a fresh target directory to avoid reusing the generic build. Run these commands from the lab directory. Only use this binary on compatible machines.

```sh
export D=/data/eckermann/computer-use
export CARGO_HOME="$D/cargo" CARGO_TARGET_DIR="$D/target-avx2"
export GGML_AVX=ON GGML_AVX2=ON GGML_F16C=ON GGML_FMA=ON GGML_SSE42=ON
nix-shell audio.nix --run 'cargo build --locked --release --manifest-path ../../src-tauri/Cargo.toml --example command_audio --jobs 6'
python3 fetch.py speech-small
```

Use `--audio avx2-cpu` for the regular models, or `avx2-cpu-small`, `avx2-cpu-base` and `avx2-cpu-tiny` to compare the [quantized multilingual speech models](https://huggingface.co/ggerganov/whisper.cpp/tree/5359861c739e955e79d9a303bcbc70fb988958b1) on CPU. The model card lists MIT. These comparisons change the command decoder only. The existing dictation, visible words and requested change stay fixed. Append `-short` to measure a shorter context. Use separate output files for each run. Avoid overlapping recognition benchmarks when measuring latency.

## Check which words the speaker wants inserted

After training `small-context` with checkpoints, run `bash learn.sh -u workflow_copy_fit.py --threads 2` inside the lab shell. This produces `small-role.onnx`, the policy used by the single-command runner. The new output reuses contextual word vectors from the unmodified request. It sees neither the screen nor the predicted actions. Along with the current word it sees two neighboring words on each side.

The copy check uses the same training split, augmentation and contrast seed as the contextual policy. Training marks unique literal occurrences of replacement text, omits ambiguous and conflicting labels and removes exact training requests from validation. Punctuation counts as tokens. The existing policy is frozen. Only the 34,737 extra parameters are fitted, for six epochs on CPU. The output is a weighted classification score. A proposed replacement requires every word to come from the request and score at least 0.05. The cutoff rejects strong disagreement. The score is uncalibrated. The check cannot propose an alternative edit. The original controller and language checks still apply.

## Replay a complete exchange

Build the speech example and fetch the voices and speech models first. These tests use fixed synthetic readings at three length scales per language. They are separate from the FLEURS trials. The first command makes the recordings once. The second uses the current speech helper, the focused window and disposable editors. Run it for each policy in a fresh process.

```sh
nix-shell voices.nix --run 'python3 workflow_exchange.py --make'
export W=/data/eckermann/computer-use/workflows
for model in small-context small-role
do
  xvfb-run -a -s '-screen 0 1512x982x24' python3 workflow_exchange.py --model "$model" > "$W/exchange-$model.jsonl"
done
```

The test decodes each clip before the exchange, simulates tapping and holding the session key and feeds the recognizer events to the window. It records action names, response messages, audio hashes and the outcome. It checks the saved document after each exchange. A table answer requires a preceding question with no dispatched action. Cancellation requires no input during either turn. A correction must undo exactly one paste. This test does not measure microphone capture, actual key timing or recognition latency during interaction.

For a separate retry test, run `xvfb-run -a python3 workflow_exchange.py --retry-correction`. It replays the conversational correction after dictation. Only a clarification without any action triggers a second, shorter recorded instruction. This behavior is part of the test script. The application never retries an edit automatically.

## Fresh transfer set

The `transfer` suite was written after freezing the policy and the replacement check. The runner verifies the task file digest. Each language includes 28 edits and 12 no-input cases. It uses fixed synthetic documents, including a simulated insertion for corrections. To test spoken requests as well, first prepare the speech helper, the development audio for warming the recognizer and the Piper voices as above.

```sh
export W=/data/eckermann/computer-use/workflows
nix-shell voices.nix --run 'python3 workflow_transfer.py'
python3 workflow_trials.py --model small-role --suite transfer --support 0.86 \
  --resume "$W/transfer-text.jsonl"
python3 workflow_trials.py --model small-role --suite transfer --support 0.86 \
  --audio default --speech-floor 0.5 --resume "$W/transfer-spoken.jsonl"
python3 workflow_trials.py --summary "$W/transfer-text.jsonl" "$W/transfer-spoken.jsonl" --by lang
```

Recordings are stored under the language and a digest of the intended request. The timed run records a digest of the actual WAV. Reuse those recordings for comparisons. Synthesis may vary between runs. The cases are now in the branch and should be treated as a regression suite for future work.
