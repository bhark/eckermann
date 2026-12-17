# Spoken editing results · 17 December 2026

**Scope and correction.** These figures describe a constrained editor. [General desktop control has separate results](CONTROL.md). We later found that an open menu could leave the grader reading an old saved file. Treat historical undo counts below as provisional until rechecked against live editor contents.

**Keep this in the disposable desktop.** The compact editor can perform useful work with little planning delay. Recognition mistakes can still change a document. General desktop control remains unreliable. All runs used a shared Linux workstation. No MacBook, human-spoken follow-up command, physical microphone or host desktop was tested.

[Try the editor](WORKFLOWS.md) · [Data and training](WORKFLOW_DATA.md) · [Laptop exercises](LAPTOP.md)

## Which results count

The current single-command recipe uses `small-role` on CPU, a mapped multilingual encoder, a support bank with separate undo examples, minimum similarity 0.86 and speech floor 0.5. The base `small-context` policy has 2,060,402 trainable parameters. A further 34,737 parameters check the words to insert. Its 8.46 MB ONNX file is only part of the footprint. The contextual encoder and verification data are additional assets.

### Fresh commands after fixing the policy

The 80 requests in `657ff52` were written after freezing the policy and replacement check in `945ed2e`. None of the exact strings appeared in the local cache of training and validation requests. This checks verbatim overlap only. The authors knew the system's capabilities. The languages cover similar tasks and some documents are reused. The controls include cancellations, out-of-scope requests and references to a missing insertion. See [the reproduction steps](WORKFLOW_DATA.md#fresh-transfer-set).

| Condition | Passed | Edits completed | No-input responses graded correct | Wrong document | Unwanted input | False completion |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Intended text | 59/80 | 36/56 | 23/24 | 0 | 0 | 0 |
| Synthetic command, regular speech models | 53/80 | 31/56 | 22/24 | 0 | 0 | 0 |

All 24 controls stayed untouched in each condition. The strict grader also requires an appropriate response. Asking for clarification after a cancellation can fail that requirement. Of the 80 paired cases, 52 passed both ways, 20 failed both ways, seven passed only with text and one passed only with speech. This was the first use of this set. No tuning followed.

| Language | Edits via text | Edits via speech | Spoken commands transcribed differently |
| --- | ---: | ---: | ---: |
| English | 19/28 | 18/28 | 4/40 |
| Danish | 17/28 | 13/28 | 17/40 |

With spoken instructions, four of four standalone tables passed, one of four multi-step section edits passed and six of sixteen requests to undo recent dictation passed. Among the 25 uncompleted edits, 16 had the intended words after case and punctuation normalization. Better recognition alone will leave a substantial gap. A useful next test would record real speakers correcting their own dictated text, including spontaneous restarts and cancellations, and measure how often they recover in one more turn.

With the regular speech backend and a prefetched screen, median recognition took 128 ms, the first input took 206 ms and a successful edit took 773 ms. The 90th percentiles were 254, 482 and 1,990 ms. These are shared Linux workstation measurements. No data here establishes safety on the host.

### Original transfer set

The bilingual transfer cases were fixed in `b859d1d` before training. They use 25 plain-text tasks in two editors and 12 Writer tasks, each with English and Danish wording. Each trial opens a fresh application. There are 100 requested edits and 24 situations requiring no input. Tasks are hand-authored and deliberately cover the intended capabilities. New phrasings share concepts with training. The 124 trials are correlated and give no estimate of success on arbitrary desktop commands.

| Transfer run | Passed | Edits completed | Wrong document | Input during no-input case | False completion |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior word adapter, CPU | 34/124 | 18/100 | 6 | 4 | 9 |
| First evaluation of `small-context`, `6249782` | 88/124 | 64/100 | 2 | 0 | 6 |
| Regression after inspecting failures, `f19c637` | 94/124 | 70/100 | 0 | 0 | 0 |
| Regression with `small-role`, `945ed2e` | 94/124 | 70/100 | 0 | 0 | 0 |

A pass requires the expected full document, selection where applicable and an appropriate outcome. A pause can pass an ambiguous request. A required edit must finish. A wrong document differs from both the original and expected document. This includes partial edits. An incorrect selection alone does not count as a wrong document. False completion means that the controller reported done and the grader rejected the result. The columns overlap. The grader runs after the controller has stopped and never supplies feedback for that trial.

The first contextual run missed an earlier occurrence of a Danish word because OCR expanded a ligature. It also dragged across a final period. Both failures repeated across phrasings. The revised controller requires evidence of repetition before acting on an ordinal. It can ask a second OCR language to confirm an exact spelling at the same position. It separates outer punctuation from a requested phrase using the visible ink and rejects incomplete targets. A targeted stress suite of 160 ordinal and phrase tasks went from 63 passes, two wrong documents and 73 false completions to 141 passes and no observed wrong documents or false completions. That suite was used to develop the fixes.

## What worked in the lab

These runs use `small-role` and the intended text.

| Regression suite | Passed | Requested edits completed |
| --- | ---: | ---: |
| Development screens | 176/180 | 142/146 |
| Earlier word tasks | 142/144 | 118/120 |
| Harder requests and cancellations | 89/100 | 11/20 |
| Recent dictation, stale references and questions | 70/88 | 13/24 |
| Requests that share words with recent speech | 56/96 | 32/64 |
| Multiple sections in Writer | 43/48 | 31/36 |
| Answer or cancel a question about a table | 36/48 | 20/32 |
| Wrong kind of editor for a formatting request | 40/40 | 0 requested |

These are separate diagnostic sets. They reuse templates and documents. The no-input cases materially increase the pass rates. None of the runs in this table recorded a wrong document, false completion or input during a no-input case. In a separate dry run the selected model proposed no physical input for 346 unrelated held-back English AgentNet requests on three sample documents. This also held with the verifier off. The dry run closed the applications before reading those requests.

The original request for three cells and four columns elicited a question about the dimensions. With a typed answer specifying three rows and four columns, Writer saved the earlier section intact, a level-one heading, a 3 × 4 grid and the two sentences in separate paragraphs. The program used 18 physical actions. On a separate example the request to remove the paragraph after a bad dictation undid exactly one paste. Without that paste the controller asked for clarification.

The timing on the original 124 cases with the revised policy was 131 ms to first input and 745 ms for a successful edit at the median. The 90th percentiles were 359 and 1,983 ms. A successful multi-section command took 3,970 ms at the median. These timings include screen capture and interaction with the editor. They exclude speech recognition, loading, opening the guest and grading. Timing a clarification excludes the speaker's response time.

### Why check the proposed replacement

In a Danish correction the dictation and the instruction both contained “ikke”. The earlier planner replaced “ikke” with “fjern”, a verb from the instruction. Its verifier compared examples after masking both words. The new check reads the unmasked command and can veto a proposed paste. The 96 overlap cases went from 58 passes with one wrong document and one false completion to 56 passes with neither observed. Two correct replacements now pause too. The new classifier was fitted on 174,913 distinct training requests. Its separate validation set contained 3,852 requests absent verbatim from that training set. Of 2,326 replacement tokens it missed three, and it also marked 470 other tokens as possible replacements. The main planner must still propose the action.

### Through the focused window

We decoded 36 synthetic clips and replayed the same four exchanges in each language at three speaking rates. The window received simulated key gestures and actual recognition events. The test checked the saved document and the question or undo action. The script reuses commands and some recordings between exchanges. The earlier and revised policies both passed 16/24. With the new check the three wrong Danish edits became three requests to clarify. The new run had no wrong documents and sent no input during any of the six cancellation tests.

| Exchange with the new check | English | Danish |
| --- | ---: | ---: |
| Split the last paragraph, apply the heading, clarify and insert the table | 2/3 | 0/3 |
| Cancel the table when asked | 3/3 | 2/3 |
| Conversational request to remove the paragraph just dictated | 3/3 | 0/3 |
| Short request to undo the dictation | 3/3 | 3/3 |

In a separate retry experiment, all three Danish conversational corrections asked for clarification and then undid exactly one paste after the shorter command in the same session. All three English requests succeeded on the first attempt. The test only supplied another command after a question with zero actions. It did not retry any partial edit or change the 16/24 result above.

A correctly transcribed English answer still received a low token score at one speed. A blinking text caret sometimes invalidated the pending question. The new screen check tolerates a single solid vertical stroke while the pointer remains fixed. No part of this test establishes that a real user's voice will work the same way.

## Training evidence

The generated collection contains 7,500 screens, of which 364 were set aside by source or screen. Verified changes, alternative phrasings, cancellations, requests for clarification and external negative examples yielded 231,383 representable training records. Forty copy labels could not be represented and were skipped. These records are related examples. A single verified action sequence can supply many phrasings. The model was trained for 14 epochs on CPU. An additional five-epoch correction fine-tune did not show a consistent benefit across development tasks. The broader vision adapter run was interrupted before completion. It was excluded from the comparison.

The public desktop data was also used for a separate experiment. It provided 1,302 VideoCUA and 1,250 AgentNet examples. We mixed 2,005 training examples with 2,000 general demonstrations to fine-tune the earlier intent adapter. Evaluation scores the next annotated action on a recorded frame. It requires the right action type, matching literal input and a location within the configured tolerance for pointing. More than one action can be reasonable.

| Model | VideoCUA | AgentNet |
| --- | ---: | ---: |
| Original 0.8B model | 38/317 | 27/230 |
| Previous intent adapter | 6/317 | 0/230 |
| Adapter with human demonstrations | 53/317 | 25/230 |

The adapter trained with human demonstrations completed 40/40 contrast cases, 68/96 blind cases, 73/240 fresh cases and 3/40 of the earlier held tasks with video. The fresh run had one error and 145 false completions. Keep this adapter out of the default path. The compact editor learns from the generated collection, with public text, pretrained language representations and off-task requests. It does not imitate those human desktop trajectories.

## Speech and actual edits

Each language used 120 distinct test sentence IDs from [FLEURS](https://huggingface.co/datasets/google/fleurs). Dictation had 199 word errors in 2,636 reference words for English and 217 in 2,629 for Danish. The test kept the real recognition errors in the inserted text. The follow-up commands were generated. Each synthesizer read the same intended requests. The first 40 documents per language were for development. The remaining 80 per language gave the following repeated comparisons. The commands reuse templates.

| Follow-up, cached transcription | Passed | Edits completed | Wrong document | False completion |
| --- | ---: | ---: | ---: | ---: |
| Intended text, current policy | 131/160 | 91/120 | 0 | 0 |
| Piper, earlier policy without speech floor | 109/160 | 76/120 | 3 | 2 |
| Piper, earlier policy with floor | 98/160 | 66/120 | 2 | 2 |
| Piper, current policy with floor | 98/160 | 66/120 | 2 | 2 |
| eSpeak NG, earlier policy without speech floor | 65/160 | 33/120 | 9 | 8 |
| eSpeak NG, earlier policy with floor | 58/160 | 26/120 | 6 | 5 |
| eSpeak NG, current policy with floor | 58/160 | 26/120 | 5 | 4 |

The earlier comparison uses `6249782` and the same scored recognition events on both settings. A floor of 0.5 prevented some mistakes at the cost of successful edits. The current controller includes both the OCR and replacement checks. Normalized command transcription differed from the intended words in 36 Piper and 91 eSpeak NG cases. Normalization ignores case and punctuation. Document grading is exact. Both current Piper failures inserted “Monday” instead of the specified “monday”. Four of the five eSpeak NG errors were also capitalization. The remaining substitution changed “meeting” to “meaning”. A token probability above the threshold cannot establish intent.

## Time from a spoken command to an edit

All timings below are in milliseconds on a shared Intel Core Ultra 7 270K Plus workstation with a GeForce RTX 5080. The regular English and Danish speech models use a Vulkan backend by default on this host. The planner uses CPU throughout. The following comparison used `small-context` after the OCR fixes. The table gives median and 90th percentile. A warm helper decodes each command file with the initial screen already read. The first input clock includes recognition and the screen freshness check. Only trials that dispatched input contribute to that column. The successful edit clock also includes further interaction and on-screen verification. It excludes loading, speaking, microphone capture, opening the guest, prefetch and grading.

| Speech configuration on 80 development recordings | Edits completed | Wrong document | Recognition | First input | Successful edit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Regular, Vulkan | 27/60 | 0 | 135 / 188 | 186 / 334 | 457 / 824 |
| Shorter context, Vulkan | 26/60 | 0 | 86 / 110 | 150 / 170 | 382 / 769 |
| Regular, AVX2 CPU | 28/60 | 0 | 8,892 / 9,034 | 8,923 / 9,138 | 9,242 / 9,565 |
| Shorter context, AVX2 CPU | 25/60 | 0 | 4,614 / 5,807 | 4,752 / 6,667 | 4,954 / 6,884 |
| Small multilingual, AVX2 CPU | 15/60 | 1 | 1,738 / 1,783 | 1,786 / 1,805 | 2,062 / 2,388 |
| Base multilingual, AVX2 CPU | 12/60 | 2 | 536 / 558 | 594 / 640 | 820 / 1,212 |
| Tiny multilingual, AVX2 CPU | 11/60 | 1 | 264 / 282 | 318 / 350 | 445 / 935 |

Neither Base nor Tiny dispatched an input in the 40 Danish development trials. The [264 MB Small model](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-small-q8_0.bin) completed one of 30 required Danish edits and 14 of 30 English edits. The comparisons kept the dictation and target words from the regular models. None of these smaller decoders is a good choice for bilingual commands on this evidence.

| Vulkan on 160 Piper test recordings | Edits completed | Wrong document | Recognition | First input | Successful edit |
| --- | ---: | ---: | ---: | ---: | ---: |
| Regular | 66/120 | 2 | 138 / 176 | 188 / 306 | 448 / 802 |
| Shorter context | 63/120 | 4 | 78 / 111 | 138 / 188 | 324 / 743 |

The shorter setting lost three completed edits and doubled the number of incorrect documents. Keep the regular context. These Linux speech timings do not predict Apple silicon latency. The speech helper, weights, desktop and display buffers are outside the planner memory figures.

## What the laptop package measures

A private 158 MiB folder holds the local planner, support bank, language model, runner, sample screens and 12 practice exercises. The lab can [build the bundle](WORKFLOWS.md#try-your-own-words-on-a-laptop). No screen control or microphone access is needed on the receiving machine. Only the source and build instructions are in Git.

On the Linux host, the `small-role` bundle took 159 ms to load with saved words. Across 270 decisions its median and 95th percentile were 7.96 and 17.60 ms. Peak process memory was 227 MiB. Rereading the screenshots with OCR on every pass gave the following longer test.

| Repeated OCR benchmark | Result |
| --- | ---: |
| Fixed commands × repetitions | 9 × 1,500 |
| Load time | 353 ms |
| Median / 95th percentile, OCR through static checks | 43.38 / 55.96 ms |
| CPU time per sample | 42.18 ms |
| Reported peak resident memory | 300.3 MiB |
| Decisions differing from the warm-up | 0 |

Ten-second samples of resident memory rose by about 3 MiB from the first warm sample to the last. The harness keeps timing samples in memory. This test has no microphone, speech model, live video or guest interaction. It measures repeatability on a few fixed prompts and cannot establish general accuracy or rule out a leak.

A scripted pass through the packaged window matched 11 of the 12 verified action sequences. One request for two headings paused. The section exercise also matched after asking for dimensions and receiving a short answer. The window test used generated commands, with no human participants. Actual response time and memory use on the intended M1 Pro remain open measurements.

### Optional speech package

The 161 MiB variant adds 24 local synthetic recordings and a runner for the native speech helper. The helper and speech weights are separate. The package was run from its own directory on the Linux workstation. Each language used 12 distinct recordings, each submitted three times to a warm recognizer with the default backend. The times below include submitting a WAV, recognizing it and evaluating the resulting command against saved screen words. They include pauses and exclude OCR and physical input. The first warm-up was excluded.

| Language | Exact normalized transcript | Matching plans | Different plan | Speech pauses | Other pauses | Median / 95th percentile, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| English | 18/36 | 18/36 | 3 | 6 | 9 | 328 / 444 |
| Danish | 15/36 | 21/36 | 0 | 12 | 3 | 168 / 364 |

These are repeated measurements on known practice prompts. Several deliberately mix languages. An imperfect transcription can still produce the intended plan. Conversely, an exact transcript can receive a low token score. This benchmark helps test a particular laptop without granting screen or microphone access.

A separate AVX2 CPU pass over the same 12 recordings per language produced six matching plans in English and seven in Danish. Median time from submitting the recording to a decision was 8,846 ms for English and 8,870 ms for Danish. The 95th percentiles were 8,977 and 9,033 ms. The plan counts were similar on this small sample, while the full CPU speech path was too slow for interactive use here.
