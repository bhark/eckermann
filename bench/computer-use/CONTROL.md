# General desktop control

**This is an isolated experiment.** The controller makes damaging edits and can report success when the document is wrong. The Niri preview still runs the separate line editor. Its command key does not invoke this controller.

## What actually worked on 17 December 2026

We gave each controller the exact command text for 12 tasks in English and Danish across five applications. Each row covers all 24 trials. We replayed every apparent pass in a fresh desktop and removed one erroneous credit. No run completed any of the six LibreOffice Writer trials.

| Model and mode | Verified | Unverified completion claims | Loops | Other failures | Median first input | Median time to stop |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| LFM3-Omni 2B CPU solo | 0 | 1 | 22 | 1 question | 3.77 s (22) | 11.95 s |
| LFM3-Omni 2B CPU observe | 2 | 12 | 9 | 1 error | 6.64 s (23) | 23.93 s |
| Qwen3.5 4B GPU solo | 0 | 0 | 21 | 2 errors, 1 step limit | 0.29 s (22) | 1.97 s |
| Qwen3.5 4B GPU observe | 1 | 19 | 1 | 3 errors | 1.47 s (22) | 5.76 s |

The 2B controller undid recent dictation in Mousepad in Danish (37.5 s) and marked notes read in Firefox in English (62.0 s). The 4B controller entered a name in Firefox in English (6.9 s). Both observation runs produced many more incorrect completion claims. This is insufficient for use on real documents.

Timings exclude startup. The first input column counts only trials with a dispatched keyboard or pointer action or literal text, with the sample size in parentheses. Time to stop includes failures. We used quantized models on a shared Linux workstation, eight CPU threads for the 2B model and CUDA for the 4B model. Some runs overlapped. These timings cannot predict responsiveness or resource use on a MacBook. The modes change multiple things together, including capture resolution. Compare modes within a model with that in mind.

### Incomplete follow-up

We stopped the 4B `deliberate` run to release workstation resources after 21 of 24 trials. It is excluded from the comparison. Three results matched the grader (selecting a shipment code in English and filling a name in both languages). These have no fresh replay. One incorrect completion got through the second check. The model saved a city change without enabling the requested weekly news. Four trials paused, two looped, nine returned malformed JSON and two attempted invalid scrolls. The second check rejected 11 intermediate claims across seven trials. The grader could not confirm two Writer results, both already failures. The live text check described below was introduced partway through this run.

In a separate unscored test, Eckermann's recognizer correctly transcribed synthesized audio saying “Indsæt en ny overskrift”. The model inserted “Ny Overskrift” inside the existing sentence. The visual check rejected the completion, but the next proposal was malformed. The document still contained “RefeNy Overskriftratet er godkendt.” with no heading. This used the speech helper in the lab. It tells us nothing about microphone activation or accuracy on human speech.

## What the model receives

The same controller handles every application and language. It gets the original instruction, recent dictation, the screen and up to eight previous inputs. It has no application API, desired document, task identifier or per-command handler. The guest runs a real application in an offline temporary desktop. Only setup and grading know the task.

- `solo` is the earlier baseline. A vision model proposes the next physical input from a screenshot and the command.
- `observe` adds a 448-pixel overview, text recognized from the full frame with word centers in pointer coordinates, and a close-up before and after the last input. The close-up follows the pointer action or a region of changed pixels. The model describes a goal on the first step. Each later step can choose any valid keyboard or mouse input, wait, ask or finish. The runner compares a new frame and pointer position before dispatch. It discards a stale proposal and its proposed goal. Small changes and occluded content can escape detection.
- `deliberate` uses the same observations with a bounded local reasoning pass. A second call to the same model checks each completion claim against the request, recent dictation, original and current screens, and their recognized text. It sees neither the proposed goal nor the controller's action history. It can accept the claim, pause for uncertainty or report a visible discrepancy. The actor gets at most one chance to correct an incomplete result. A check can make the same mistake as the actor. A rejection cannot undo damage already done.

The input vocabulary is limited to physical actions, literal typing and session control. Generated key chords and coordinates are validated in the same place for every app. No proposed action from an incomplete or invalid response is executed. The output grammar and deadlines bound the experiment. They do not make real desktop input safe.

## How to reproduce

Run from `bench/computer-use` with the [local dependencies](README.md#start-here). The downloads are versioned and checked against the hashes in `models.json`. Both models use local inference.

```sh
python3 fetch.py omni qwen35
nix-shell shell.nix
LAB_DESKTOP=1 python3 -m unittest discover
python3 lab.py --model omni --device cpu --mode solo --split cross --frames 1 --width 960 --trace
python3 lab.py --model omni --device cpu --mode observe --split cross --frames 1 --width 1920 --trace
python3 lab.py --model qwen35 --device CUDA0 --mode solo --split cross --frames 1 --width 960 --trace
python3 lab.py --model qwen35 --device CUDA0 --mode observe --split cross --frames 1 --width 1920 --trace
python3 lab.py --model qwen35 --device CUDA0 --mode deliberate --split cross --frames 1 --width 1920 --trace
```

Each command prints a run directory. To compare two or more directories from the same parent, use `python3 cross_review.py --replay RUN_A RUN_B`. This writes a local HTML review alongside the runs. Keep the directories together. The review requires complete paired text runs, rejects repeated or missing cases and checks the recorded verdict against the final state and input log. With `--replay` it repeats every credited input sequence in a fresh guest on the recorded timeline. It only removes credit. A replay checks a particular sequence under similar conditions. It does not show how often the model can produce it.

For an unscored instruction, pass the initial screen and desired language explicitly. Replace `--text` with `--wav FILE` for a 16 kHz mono recording through [Eckermann's speech helper](README.md#speak-a-command). Use invented documents. Traces keep frame images, input text and results locally.

```sh
python3 lab.py --model qwen35 --mode deliberate --width 1920 --lang da --cases cross-heading --text 'Indsæt en ny overskrift' --trace
```

## Interpretation

The 12 paired tasks in `cross_app.py` were committed in `34f609d` before controller changes. Every task requires an observable change. Twenty of the 24 trials use an editor or browser with a short, artificial initial state, and the two languages share the same screen per task. The cases were authored within this project. They are useful for finding failures and cannot estimate success on a user's desktop. Once observed, these cases are regression tests. Future claims of generalization need new, independently authored requests and screens.

A pass requires the requested final state, an explicit completion and no recorded violation. A pause, a question or a loop always fails here. An unverified completion is a terminal completion claim that fails this test. Count blocked intermediate claims separately. A broken or unreadable result stays in the denominator. The grader runs after the controller stops. It compares document text and selection in plain editors, paragraph text and outline levels in Writer, the form state in Firefox, and names and contents under the test folder in PCManFM. It cannot detect every side effect.

A saved text file can be stale if a menu intercepts the grader's Save shortcut. That happened on the English undo in the 2B observation run. The screenshot showed the unsaved paragraph and an open Edit menu. The old file on disk happened to match the desired result. The revised guest requires fresh clipboard evidence from the live editor after saving plain text or a table-free Writer document. For empty text it checks a temporary marker only after execution, inside the discarded guest. The raw results of older runs retain their original grades. Historical undo scores from the same grader require revalidation.
