# Answers of 28 December 2026: mutants and comparison with e5ede2c

Code: c27c991; tests of the gaps: fa74449. Made-up data only.

## Mutants of the lines changed against e5ede2c: 174, all run (`mutants.jsonl`, `results.jsonl`)

158 were caught by the tests of f00b7cb. 11 more got a test in fa74449:

|id|line|change|test|
|-|-|-|-|
|31|loader 459|`day` -> `on`|a_row_dated_on_a_closed_day_goes_by_the_company_name_too|
|52|loader 478|`security` -> `symbol`|a_new_isin_in_bz_under_the_symbols_of_two_companies_is_a_problem_of_both|
|80|runner 187|`p.symbol` -> `p.security`|a_new_isin_in_bz_under_a_symbol_that_a_held_company_takes_later|
|123, 125, 131|simulator 399|an earlier close no longer looked for|a_close_before_the_reduction_still_holds_the_cash (its prices hid it: 30 + 60 = 90)|
|145, 148-151|simulator 419|the day named in the stop|the_stop_names_the_day_of_the_cancellation|

18 and 21 are counted as caught: they never end on a chain of symbol changes.

5 make no difference:

- 11 (actions 704, `- fits` dropped): the test there asks for a company without a name on any list; those in `fits` have one.
- 29 (loader 459, `- {None}` dropped): mutant 435 of the first run, left as it is by Sam's answer 6; it only adds a stop.
- 45 (loader 476, `series == "BZ"` dropped): every ISIN outside BZ is in the chains, so what is left is false for those rows.
- 75 (loader 701, `continue` dropped): the undated problem of that record stops the run whenever a company it may mean is in scope at all; out of scope the record is not read.
- 120 (simulator 399, `> mark` -> `>= mark`): a company dark at the mark has no close on it. With a close in the 5 sessions after a reduction on the mark it is an ordinary action, without one the run stops.

## Comparison with e5ede2c

See `markets.txt` (10,000 markets) and `arc.txt`, `arcrev.txt` (2,000 archives).
