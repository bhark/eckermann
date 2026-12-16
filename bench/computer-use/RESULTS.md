# Local computer control trials · 16 December 2026

**Keep control in the disposable desktop.** The best single planner completed 5 of 40 held-out commands and reported success incorrectly 15 times. It completed none of the held-out contextual edits, formatting changes or compound instructions. Even “Undo what I just dictated” could trigger unrelated typing and repeated undos. The largest model often failed to stop after reaching the requested state.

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
