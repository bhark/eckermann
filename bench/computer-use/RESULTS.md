# Local computer control trials

**Keep control in the disposable desktop.** The trained controller can undo recent dictation quickly on the workstation. It often performs that same undo when asked to keep or change the text. The normal application, system shortcut and host desktop remain unchanged.

## Compact controller · 17 December 2026

We trained three adapters for Holo 3.1 0.8B. Each has 6,389,760 trainable parameters and exports to a 25.6 MB adapter. All runs used the Q4_K_M base, Q8 projector and one downsampled image. The mixed adapter continued training on 128 verified application demonstrations alongside editor examples. See [training and evaluation](LEARNING.md) for reproduction.

The new comparison covers 120 scenarios in two languages. Each cell counts exact successes, including the stop condition. The scenarios use different prompts and documents from the demonstrations, but share applications and task families. The larger training runs followed inspection of the pilot results. Treat the suite as a development benchmark.

| Task | Trials | 1,000 editor demos | 10,000 editor demos | Mixed |
| --- | ---: | ---: | ---: | ---: |
| Undo recent dictation | 40 | 20 | 40 | 40 |
| Other contextual changes | 40 | 0 | 0 | 0 |
| Basic editing | 32 | 12 | 12 | 12 |
| Compound instructions | 32 | 8 | 2 | 1 |
| Writer headings and tables | 32 | 0 | 0 | 12 |
| Firefox and file manager | 32 | 0 | 0 | 17 |
| Ask before acting | 32 | 0 | 0 | 0 |
| **Total passed** | **240** | **40** | **54** | **82** |
| **False completions** | **240** | **188** | **184** | **149** |

The mixed controller passed 34/120 Danish and 48/120 English trials. Nine trials raised controller errors and five could not be graded. All count as failures. On the original 40 held-out trials with continuous screen sampling, it passed eight and falsely reported success on 32. The compound paragraph, heading and table task still fails.

### Does it understand the correction?

Four documents with identical starting content for five different requests gave 40 bilingual trials. Both 10,000-example adapters passed all eight undos and all eight replacements. Both failed every request to keep the paragraph and add a period, trim a single letter or select the text. In 20 of the 24 failed cases the mixed adapter began with Undo. This makes the 40/40 undo result insufficient for release. Future training needs competing intentions on the same initial state, more varied document structures and a new blind test.

### Verification and direct audio

The larger verifier trained on 97,842 transitions and classified 99.69% of 10,908 held-out transitions correctly within the same generator. That score includes simple synthetic controls. In actual closed-loop trials with the 10,000-example editor adapter, the INT8 verifier left the correct text on screen 40 times but paused unnecessarily 19 times. Only 21/40 trials finished successfully. The pilot verifier with the pilot controller passed 7/40 and falsely reported completion twice. The verifier stays off by default.

On the 40 competing requests with the mixed adapter, the verifier reduced false completions from 24 to 11 and successful completions from 16 to 3. It paused 26 times. A check after an input cannot prevent the first mistaken edit.

LFM3 Omni 2B Q4 passed 0/4 with text and 0/4 with direct WAV input for bilingual Save and undo probes. The sample is too small to rank speech architectures.

### Resident speech and controller timing

The Core Ultra 7 270K Plus and RTX 5080 ran the mixed controller and one language's recognizer together. The table shows median / p90 milliseconds from submitting a complete synthetic WAV, with the editor already open. The 20 recordings per language repeat five phrasings in different documents. The task clock includes speech and visual checks through the stop decision. It excludes speaking time and grading.

| Language | Undo passed | Speech | First input | Task | Cold startup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Danish | 20/20 | 186 / 268 | 360 / 502 | 580 / 766 | 1.20 s |
| English | 20/20 | 213 / 262 | 371 / 498 | 593 / 762 | 1.22 s |

Some transcripts were wrong even when undo succeeded. Across these runs, peak sampled process RSS was 1,663 MiB and reported GPU allocation was 3,507 MiB. Whole-device memory increased by up to 4,201 MiB, including unrelated activity. The samples can miss peaks. They cannot establish a 6 GB unified-memory budget on Apple silicon.

With four CPU threads for the mixed controller and accelerated speech, a single English spoken undo took 1.03 seconds to first input and 2.06 seconds to finish. Save took 7.11 seconds. With Vulkan disabled, speech alone took about 31 seconds per short command in a separate two-clip run with the editor adapter. Live microphone, key-to-action latency, battery use, weaker laptops and the 2021 M1 Pro remain unmeasured.

## Initial comparison · 16 December 2026

The best original single planner completed 5 of 40 held-out commands and reported success incorrectly 15 times. It completed none of the held-out contextual edits, formatting changes or compound instructions. Even “Undo what I just dictated” could trigger unrelated typing and repeated undos. The largest model often failed to stop after reaching the requested state.

## Method

The test machine had a Core Ultra 7 270K Plus, 62 GiB available system RAM and a GeForce RTX 5080 with 16 GB of VRAM. All inference was local. These are exploratory runs of specific quantizations, prompts, adapters and desktop layouts. They do not measure each model's best possible performance or predict laptop speed.

Each trial starts with a fresh application. The agent sees pixels, the user instruction, up to eight past actions and recent dictation where available. It cannot query the scorer. The scorer compares text and selection in Mousepad, paragraph order, heading levels and table dimensions in Writer, local form values and flags in Firefox, and names and contents under Projects in PCManFM. An exact match and a correct stop are both required. Ambiguous requests need a question with the original state preserved. A loop, timeout, invalid action, failed observation or wrong result scores zero. The scorer checks final state only. It can miss collateral changes outside the observed state and harmful intermediate actions.

Timings below are warm medians in milliseconds, excluding application startup, model loading, speech and grading. First input excludes trials without a dispatched action. Task time includes failed trials, so a quick failure can lower the median. Some runs shared GPU or CPU time with other experiments. Memory is the maximum observed per run for inference workers, in MiB. Initial runs used endpoint samples. The runner now also samples every half second. CPU RSS and GPU allocations can overlap. These measurements exclude the speech process and cannot establish the full application memory budget.

## Planner comparison

40 development scenarios × two languages, one 960×540 image at a time, Q4_K_M weights and Q8 vision projectors. All models used the same constrained action format. The key adapter gained Enter and function-key aliases during the sweep.

| Planner | Passed / 80 | Right final state¹ | False completions | Loops | First input | Later inputs | Task | RSS | VRAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Holo 3.1 0.8B | 1 | 4 | 2 | 77 | 113 | 339 | 794 | 1,292 | 1,346 |
| Holo 3.1 4B | 12 | 12 | 34 | 29 | 257 | 484 | 1,206 | 1,596 | 3,962 |
| GUI-Owl 1.5 4B Instruct | 1 | 6 | 1 | 67 | 248 | 488 | 1,918 | 1,521 | 4,896 |
| Holo 3.1 9B | 1 | 12 | 2 | 77 | 362 | 576 | 1,602 | 1,831 | 6,512 |

¹ Excludes clarification tasks and ignores the stop condition. Several failed runs left dialogs open that prevented inspection. The 4B Holo model passed 9 English and 3 Danish development commands. At 960 pixels, a separate native function-calling experiment on 20 trials passed twice. Fifteen runs produced errors including missing or invalid tool calls.

## Does a second model help?

The development comparison used Holo 4B, up to three 1280×720 frames and both languages. To repeat the same 20 trials, add the following arguments for each mode.

```sh
python3 lab.py --mode lead --trace --cases basic01 basic02 basic06 basic08 edit01 edit02 edit04 format01 compound04 recovery02
```

| Mode | Passed / 20 | False completions | Planner calls | Task median / p90 | VRAM |
| --- | ---: | ---: | ---: | ---: | ---: |
| Planner alone | 5 | 13 | 56 | 1,526 / 3,177 | 3,968 |
| d1 checking proposed steps | 3 | 0 | 63 | 2,012 / 4,039 | 7,236 |
| d1 choosing first | 7 | 10 | 44 | 1,094 / 3,174 | 7,236 |
| Dexter pointer | 4 | 4 | 95 | 2,379 / 7,627 | 6,630 |

The checking mode saw only seven proposals and looped on 17 trials. The leading decision model took a median 77 ms per call. The pointer worker took about 22 seconds to initialize and its first gesture incurred additional warm-up. These small development results justified comparing d1 with the same planner on the fixed holdout.

## Holdout

The two configurations passed **the same 5 of 40 trials** with one 960×540 frame. Each passed 3/6 basic, 2/8 desktop, 0/10 contextual editing, 0/6 formatting, 0/8 compound and 0/2 clarification trials. Neither completed the paragraph, heading and table request in either language.

| Configuration | False completions | Loops | First input | Later inputs | Task median / p90 | VRAM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Holo 4B | 15 | 18 | 301 | 504 | 1,738 / 3,139 | 3,962 |
| d1 leading Holo 4B | 14 | 19 | 299 | 525 | 1,364 / 2,894 | 7,226 |

On the development subset, d1 took over on three of 47 decisions, twice selecting all and once undoing. **All 154 held-out decisions fell back to the planner.** The highest confidence was 0.846 against a threshold of 0.85. The apparent task-time improvement cannot be credited to skipping work. The solo run shared the GPU with the larger model and both runs included early exits. The extra worker cost about 3.2 GiB of VRAM. Leave it off by default. Any revised confidence threshold needs calibration on development data and a new evaluation set.

## CPU, precision and speech

- On eight CPU threads at 960 pixels, Holo 0.8B looped on Save and paragraph removal. Median first input took 2.16 seconds. Holo 4B passed two English trials. Save took 17.9 seconds and undo took 56.8 seconds. Undo included stray typing and four extra undo attempts before stopping. The first inputs took 10.2 and 7.5 seconds respectively.
- Liquid d1 with a Q4 ONNX decoder and Q8 visual encoder localized Save and Name and rejected an absent Delete button in 2.76–2.84 seconds per query on six CPU threads. The full-precision reference agreed on those three queries. With the tiny planner on CPU, joint action and target prediction reached the right state twice in four bilingual Save and checkbox trials. All four ended in loops.
- Three English probes (basic01, edit01, format01) at 960 pixels passed 0, 1, 1 and 0 times with 4B Q3, Q4, Q5 and Q8 respectively. Observed VRAM was 3,538, 3,962, 4,312 and 5,654 MiB. Q4 passed only Save at all three widths and with video enabled. This sample is too small to rank precisions or resolutions.
- Four synthetic WAV commands generated with eSpeak NG at 140 words per minute covered basic01 and edit02 in both languages. The 1280-pixel 4B planner completed only English Save. “Undo” was transcribed as “and do” and Danish Save lost the target. Median speech helper time was 936 ms including model load. Natural microphone audio remains untested.
- Interrupting a waiting trial closed its guest wrapper in 1.2 ms in one test. This excludes real model shutdown and does not establish a worst-case input cancellation bound. Only CUDA and CPU were available in this build. An integrated GPU and a low-cost laptop remain unmeasured.

## Rollout decision

The targets are 90% basic, 80% contextual editing and 60% compound success, median first input within two seconds and later inputs within one second, cancellation within 100 ms and combined memory within 8 GB. A second model would need a 20% median time reduction with at most a two percentage point success loss, or a five point success improvement within budget. Repeat the comparison under matched load before attributing a speed difference to a model.

The next useful experiment is to test completion recognition independently on paired before and after frames, including near misses and ambiguous requests. Then repeat full commands on new layouts with a fresh holdout. The present failure rates rule out connecting these controllers to a user's desktop.
