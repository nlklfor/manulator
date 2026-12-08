# Is Kraken's confidence reliable?

Issue: #221 · Story: #218 · Author: Isabelle Bustamante · Last updated: 08-12-2026

## Question

The app underlines a word when Kraken was unsure about one of its characters (confidence below 0.5,
`backend/app/services/confidence.py`, #255). Do the underlined words really contain Kraken's mistakes,
so that the user can check them first?

## What we tried

Script: [`ml/eval/confidence_check.py`](../../ml/eval/confidence_check.py).

1. Kraken (our fine-tuned model, [htr-finetuning.md](htr-finetuning.md)) reads every test line the same way
   as in the app and keeps the confidence of each character.
2. Its text is lined up with the correct text (edit distance), so we know which characters are wrong.
   A letter Kraken left out has no confidence of its own; it counts for the character next to it.
3. We count how much of the text is marked uncertain and how many mistakes are inside the uncertain
   words, for the app's threshold (0.5) and for 0.3, 0.7 and 0.9.

## Test data

The frozen test set `ml/test_set/test_lines.csv` (#124): 9,493 lines from TRIDIS and CATMuS Medieval,
never used for training, compared with the full words (`text_full`). Kraken's CER on it is **15.8%**,
the same as in [htr-finetuning.md](htr-finetuning.md), so the script reads the lines like the earlier test.

## Results

**Headline: the app underlines 1 word in 5. Those words contain almost half (47%) of Kraken's mistakes,
and 85% of the underlined words really are wrong.**

| Threshold | Words marked | Text to check | Mistakes inside marked words | Marked words that are really wrong |
|---|---|---|---|---|
| below 0.3 | 4.7% | 5.1% | 15.6% | 94.6% |
| **below 0.5 (app)** | **19.7%** | **21.8%** | **46.9%** | **84.6%** |
| below 0.7 | 38.6% | 42.8% | 72.0% | 75.2% |
| below 0.9 | 60.3% | 65.7% | 89.0% | 63.9% |

- **Underlining is trustworthy.** When the app marks a word, it is wrong 85% of the time.
- **It does not find everything.** 36% of the words that are *not* marked still have a mistake.
  Half of all mistakes (50%) are letters Kraken **left out** (e.g. Kraken `bie`, correct `bien`;
  `aqullas`, correct `aquellas`). A missing letter has no confidence, so no threshold can flag it.
- **The confidence itself is honest.** In the chart, the bars follow the dashed line: characters with
  about 80% confidence are right about 80% of the time, characters above 90% are right 98% of the time.
  Below 0.5 Kraken is too pessimistic: characters at 0.2–0.3 are still right 40% of the time.
- TRIDIS lines are harder: 26% of the words are marked and they hold 54% of
  the mistakes. On CATMuS: 16% and 41%.

![Kraken's confidence vs. how often it was really right, per character](../images/confidence_reliability.svg)

## Decision

Keep 0.5. It is a good balance: the user checks about a fifth of the text and finds about half of the
mistakes there, with few false alarms. 0.7 would find 72% of the mistakes, but the user would have to
check 43% of the text, and a quarter of the marked words would be fine.

The app should not suggest that unmarked words are correct: one in three of them still has a mistake,
many of them missing letters. Users still need to read the whole line.

## Limitations

- Line images cut out by the datasets, not lines found by Kraken on a whole page.
- Part of the CATMuS correct text was written out by an LLM (#124); 48 of 50 checked lines were right.
- A missing letter is counted for the character next to it, so a few mistakes may land in the
  neighbouring word.
- 290 correct texts stored letters like ç as two characters; we compared them as one, as Kraken writes them.

## Sources

- Test set and model: [htr-finetuning.md](htr-finetuning.md) (#124, #146)
- Reliability diagrams: Guo et al., [On Calibration of Modern Neural Networks](https://arxiv.org/abs/1706.04599), ICML 2017
