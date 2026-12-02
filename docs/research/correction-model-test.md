# Testing the correction model

Issue: #236 · Story: #182 · Author: Isabelle Bustamante · Last updated: 01-12-2026

## Question

Does the correction model fix Kraken's mistakes?

## What we tried

The model the app uses: [RomanoAISPEC/byt5-small-latin-correction_v3](https://huggingface.co/RomanoAISPEC/byt5-small-latin-correction_v3).
According to our research notes it was trained on [wnkh/IOC](https://huggingface.co/datasets/wnkh/IOC):
Latin text with mistakes added by a computer, not real reading mistakes.

## Test data

`ml/test_set/correction_lines.csv`: 100 Latin lines from the #124 test set, from 39 manuscripts.
Each line has what Kraken read and the correct text.
Measure: CER, the share of wrong characters (lower is better).

Run from `ml/`: `uv run python -m eval.correction_cer`

## Results

| | CER |
|---|---|
| Kraken, no correction | **16.3%** |
| Kraken + correction model | 27.2% |
| Kraken + correction model, only on uncertain words (confidence below 0.5) | 18.6% |

The correction model makes the text worse, even when it only changes uncertain words.
It fixes some small mistakes, but changes many correct words and often stops halfway through a line:

```
Kraken:     Omribus presentes littras jusprturs , Remigiis bi Sauni castrinantonis abbas ...
Corrected:  omnibus presentes litteras inspecturis Remigii Beati Nichasii
Correct:    Omnibus presentes litteras inspecturis. Remigius beati Seuerini castrinantonis abbas ...
```

Why:

- `correct_line` uses `no_repeat_ngram_size=3`. This model works letter by letter, so the setting forbids
  any 3 letters from appearing twice in a line. That is why it stops halfway. Without it the CER is 21.9%,
  still worse than no correction.
- It learned from made-up mistakes, which look different from the mistakes Kraken really makes.

## Decision

Don't use the correction model yet. Next steps:

1. Remove `no_repeat_ngram_size=3` from `correct_line`.
2. Train it on Kraken's real mistakes: let Kraken read TRIDIS lines it was not trained on, and pair its
   output with the correct text. Then run this test again.

## Limitations

- Only 100 lines, only Latin.
- The correct text of the CATMuS lines was written out by an LLM (#124); 48 of 50 checked lines were right.
