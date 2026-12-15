# Demo pages

12 pages in 9 languages (9th–17th century) to show the app in the final presentation (#244).

## What is here?

- `pages.csv`: one row per page, with the same columns as the categorization test set (#195) plus licence and correct text.
- `<name>.jpg`: the page image. Not in Git (`ml/.gitignore`); download it from the link in `pages.csv`.
- `<name>.txt`: the correct text, one line per row, where it exists.

## Which pages are easy or hard?

- Easy: Latin, French, Spanish, Italian (in our training data).
- Hard: German, Dutch, 17th century (Kraken is weaker here, so expect more highlighted words).

## Is the correct text comparable to our CER?

Not always. The HTRomance pages (03–08) keep the abbreviation signs (diplomatic); our model writes full words. Page 12 and the charter are in full words.

## Can we show them?

Yes, with credit. Every image is public domain or free for non-commercial use (see `licence` in `pages.csv`).
