# Mutants of the lines PR #66 changes that the 2,160 tests of 7d7f894 did not catch

1357 mutants, seed 66. Checked on the fixed code. 'not finished': passed its fastest tests for 100 s, the slow old tests were not run to the end; a new test catches it.

|id|file:line (7d7f894)|change|old tests|now|
|-|-|-|-|-|
|15|aborts.py:133|`self._within(self.intervals.get(self._key(symbol, on), []), on) or (on is None and symbol in self.undated)` -> `(self._within(self.intervals.get(self._key(symbol, on), []), on))`|survived|caught by test_a_symbol_in_scope_for_undated_problems_only|
|18|aborts.py:133|`on is None` -> `(on is not None)`|survived|caught by test_a_symbol_in_scope_for_undated_problems_only|
|21|aborts.py:133|`on is None and symbol in self.undated` -> `(symbol in self.undated)`|survived|caught by test_a_symbol_in_scope_for_undated_problems_only|
|38|actions.py:133|`source` -> `purpose`|survived|no difference: every row the loader reads has a source, so the other name is never used|
|45|actions.py:135|`source` -> `purpose`|survived|no difference: the swapped field is the third one of the tuple; `of` returns the first two only|
|65|actions.py:208|`re.search(rf"(?:^\|{_MARK})\s*$", text[:m.start()], re.I) and re.match(rf"\s*(?:$\|{_MARK})", text[m.end():], re.I)` -> `(re.search(f'(?:^\|{_MARK})\\s*$', text[:m.start()], re.I) or re.match(f'\\s*(?:$\|{_MARK})', text[m.end():], re.I))`|survived|caught by test_a_part_that_is_also_inside_another_part[Dividend - Rs 8 Per Share-Special Dividend - Rs 8 Per Share]|
|66|actions.py:208|`re.search(rf"(?:^\|{_MARK})\s*$", text[:m.start()], re.I) and re.match(rf"\s*(?:$\|{_MARK})", text[m.end():], re.I)` -> `(re.match(f'\\s*(?:$\|{_MARK})', text[m.end():], re.I))`|survived|caught by test_a_part_that_is_also_inside_another_part[Dividend - Rs 8 Per Share-Special Dividend - Rs 8 Per Share]|
|67|actions.py:208|`re.search(rf"(?:^\|{_MARK})\s*$", text[:m.start()], re.I) and re.match(rf"\s*(?:$\|{_MARK})", text[m.end():], re.I)` -> `(re.search(f'(?:^\|{_MARK})\\s*$', text[:m.start()], re.I))`|survived|caught by test_a_part_that_is_also_inside_another_part[Bonus 1:1-Bonus 1:10]|
|68|actions.py:208|`re.search(rf"(?:^\|{_MARK})\s*$", text[:m.start()], re.I) and re.match(rf"\s*(?:$\|{_MARK})", text[m.end():], re.I)` -> `(True)`|survived|caught by test_a_part_that_is_also_inside_another_part[Dividend - Rs 8 Per Share-Special Dividend - Rs 8 Per Share]|
|102|actions.py:224|`t.kind is Kind.NO_EFFECT and read[0] and read[1]` -> `(t.kind is Kind.NO_EFFECT and read[1])`|survived|caught by test_no_effect_on_a_meeting_alone_needs_no_part|
|103|actions.py:224|`0` -> `1`|survived|caught by test_no_effect_on_a_meeting_alone_needs_no_part|
|107|actions.py:226|`any` -> `all`|survived|caught by test_two_records_on_one_event_of_which_one_names_it|
|119|actions.py:231|`purpose is None or (len(one[0]) > 1 if one else read is not None)` -> `(len(one[0]) > 1 if one else read is not None)`|survived|caught by test_a_part_the_row_does_not_have_beside_one_it_has|
|139|actions.py:239|`readings is None or any(x.kind in (Kind.SPLIT, Kind.REDUCTION) for x in readings) or bool(re.search(_FACE_WORDS, purpose, re.I))` -> `(readings is None or bool(re.search(_FACE_WORDS, purpose, re.I)))`|survived|caught by test_a_row_tells_the_face_value_exactly_when_it_moves_the_reading[Capital Reduction/ Dividend - Rs 2 Per Share]|
|140|actions.py:239|`any` -> `all`|survived|caught by test_a_row_tells_the_face_value_exactly_when_it_moves_the_reading[Capital Reduction/ Dividend - Rs 2 Per Share]|
|142|actions.py:240|`readings is None or any(x.kind in (Kind.SPLIT, Kind.REDUCTION) for x in readings) or bool(re.search(_FACE_WORDS, purpose, re.I))` -> `(readings is None or any((x.kind in (Kind.SPLIT, Kind.REDUCTION) for x in readings)))`|survived|caught by test_a_row_tells_the_face_value_exactly_when_it_moves_the_reading[Dividend - Rs 2 Per Share (Stock Split Revised)]|
|144|actions.py:240|`re.search(_FACE_WORDS, purpose, re.I)` -> `(re.search(purpose, _FACE_WORDS, re.I))`|survived|caught by test_a_row_tells_the_face_value_exactly_when_it_moves_the_reading[Dividend - Rs 2 Per Share (Stock Split Revised)]|
|151|actions.py:534|`r.part` -> `r.row`|not finished|caught by test_records_of_parts_that_are_no_two_events[dividend]|
|152|actions.py:534|`r.part and r.kind is not Kind.NO_EFFECT` -> `(r.part or r.kind is not Kind.NO_EFFECT)`|not finished|caught by test_records_of_parts_that_are_no_two_events[dividend]|
|153|actions.py:534|`r.part and r.kind is not Kind.NO_EFFECT` -> `(r.kind is not Kind.NO_EFFECT)`|not finished|caught by test_records_of_parts_that_are_no_two_events[dividend]|
|154|actions.py:534|`r.part and r.kind is not Kind.NO_EFFECT` -> `(r.part)`|survived|caught by test_records_of_parts_that_are_no_two_events[no_effect_scheme]|
|155|actions.py:534|`r.part and r.kind is not Kind.NO_EFFECT` -> `(True)`|not finished|caught by test_records_of_parts_that_are_no_two_events[dividend]|
|162|actions.py:537|`0` -> `1`|survived|no difference: both records are in one group, so the first and any other carry the same terms|
|201|actions.py:701|`trading - fits` -> `(trading)`|survived|no difference: `fits` holds only companies that are in `company`, so leaving them in changes no answer|
|203|actions.py:701|`security_of.last[next(iter(fits))] < on` -> `(security_of.last[next(iter(fits))] <= on)`|survived|caught by test_the_named_company_s_last_day_of_trading_is_still_its_own|
|212|actions.py:720|`holders(r["symbol"]) \| ({security} - {None})` -> `(holders(r['symbol']))`|not finished|caught by test_a_row_under_a_symbol_the_old_company_never_reached|
|221|actions.py:722|`among and COVERAGE[0] <= r["ex_date"] <= COVERAGE[1]` -> `(among)`|not finished|caught by test_a_row_of_nobody_on_the_first_and_last_day_of_the_coverage[day2-False]|
|222|actions.py:722|`COVERAGE[0] <= r["ex_date"] <= COVERAGE[1]` -> `(COVERAGE[0] < r['ex_date'] <= COVERAGE[1])`|survived|caught by test_a_row_of_nobody_on_the_first_and_last_day_of_the_coverage[day0-True]|
|223|actions.py:722|`COVERAGE[0] <= r["ex_date"] <= COVERAGE[1]` -> `(COVERAGE[0] <= r['ex_date'] < COVERAGE[1])`|survived|caught by test_a_row_of_nobody_on_the_first_and_last_day_of_the_coverage[day1-True]|
|266|actions.py:727|`said or means` -> `(means)`|survived|caught by test_a_split_on_the_last_day_of_the_coverage_that_a_record_places|
|278|actions.py:880|`a.kind not in (Kind.DIVIDEND, Kind.RIGHTS, Kind.NO_EFFECT)` -> `(True)`|survived|caught by test_a_faulty_dividend_before_the_first_trade_is_no_problem|
|286|audit.py:67|`r["ex_date"]` -> `(True)`|survived|caught by test_the_audit_of_an_export_leaves_out_undated_rows|
|292|cases.py:110|`p.security in market.rows` -> `(False)`|survived|caught by test_a_case_shows_the_records_of_its_own_company|
|294|cases.py:110|`p.on and symbol(s, p.on) == p.symbol` -> `(p.on or symbol(s, p.on) == p.symbol)`|survived|caught by test_a_case_shows_the_records_of_its_own_company|
|295|cases.py:110|`p.on and symbol(s, p.on) == p.symbol` -> `(p.on)`|survived|caught by test_a_case_shows_the_records_of_its_own_company|
|296|cases.py:110|`p.on and symbol(s, p.on) == p.symbol` -> `(symbol(s, p.on) == p.symbol)`|survived|no difference: a problem without a date has no symbol on that date either: no row in both cases|
|297|cases.py:110|`p.on and symbol(s, p.on) == p.symbol` -> `(True)`|survived|caught by test_a_case_shows_the_records_of_its_own_company|
|324|loader.py:118|`isinstance(r[k], str) and r[k].strip()` -> `(r[k].strip())`|survived|no difference: a value that is not text raises, and the file check turns that into the same SCHEMA stop|
|332|loader.py:215|`set(self.by_symbol.get(symbol, ())) \| self.waiting.get(symbol, set())` -> `(set(self.by_symbol.get(symbol, ())))`|not finished|caught by test_a_record_under_the_symbol_of_an_acquirer_yet_to_list|
|338|loader.py:218|`left and c.effective > left and self(name, left - timedelta(days=1))` -> `(left and self(name, left - timedelta(days=1)))`|survived|caught by test_two_changes_of_one_date_may_be_one_chain|
|344|loader.py:218|`c.effective > left` -> `(c.effective >= left)`|survived|caught by test_two_changes_of_one_date_may_be_one_chain|
|348|loader.py:218|`1` -> `2`|survived|caught by test_a_company_that_takes_a_symbol_whose_holder_traded_under_it_for_one_day|
|359|loader.py:221|`1` -> `2`|not finished|caught by test_a_company_that_traded_for_one_day_before_its_later_symbol|
|382|loader.py:391|`path == "actions"` -> `(path != 'actions')`|not finished|caught by test_a_blank_part_is_a_schema_error|
|392|loader.py:409|`files.sort()` -> `(None)`|not finished|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|394|loader.py:422|`day.weekday() < 5` -> `(day.weekday() <= 5)`|survived|caught by test_another_name_on_a_saturday_is_no_missing_rename|
|398|loader.py:422|`5` -> `4`|not finished|caught by test_a_rename_on_a_friday_filed_for_the_monday|
|399|loader.py:422|`5` -> `6`|not finished|caught by test_another_name_on_a_saturday_is_no_missing_rename|
|404|loader.py:424|`before and before[1] != r.symbol and before[0] < day` -> `(before and before[0] < day)`|survived|line rewritten by a fix; the mutants of the new line are caught|
|405|loader.py:424|`before and before[1] != r.symbol and before[0] < day` -> `(before and before[1] != r.symbol)`|survived|line rewritten by a fix; the mutants of the new line are caught|
|409|loader.py:424|`1` -> `0`|survived|line rewritten by a fix; the mutants of the new line are caught|
|413|loader.py:424|`before[0] < day` -> `(before[0] <= day)`|survived|line rewritten by a fix; the mutants of the new line are caught|
|434|loader.py:456|`1` -> `2`|not finished|caught by test_a_row_on_the_last_day_before_another_company_takes_symbol_and_name|
|435|loader.py:457|`{chains.security_of.get(r.isin) for day in sessions[bisect_left(sessions, on):][:1] for r in by_day[day] if r.symbol == symbol} - {None}` -> `({chains.security_of.get(r.isin) for day in sessions[bisect_left(sessions, on):][:1] for r in by_day[day] if r.symbol == symbol})`|survived|**UNEXPLAINED: only adds a stop, and only if every company on every list trades; no test built**|
|444|loader.py:460|`(isin in chains.security_of or {a, b} & wanted) and idn.canonical(a, last, changes) != idn.canonical(b, day, changes)` -> `(idn.canonical(a, last, changes) != idn.canonical(b, day, changes))`|survived|no difference: only adds companies that no list, record or link names; none of them can come into scope|
|446|loader.py:460|`isin in chains.security_of` -> `(isin not in chains.security_of)`|not finished|caught by test_two_missing_renames_of_which_the_first_is_before_the_ranking_year|
|447|loader.py:460|`isin in chains.security_of or {a, b} & wanted` -> `(isin in chains.security_of and {a, b} & wanted)`|not finished|caught by test_two_missing_renames_of_which_the_first_is_before_the_ranking_year|
|448|loader.py:460|`isin in chains.security_of or {a, b} & wanted` -> `(isin in chains.security_of)`|survived|caught by test_a_missing_rename_of_a_name_that_only_ever_trades_in_bz|
|449|loader.py:460|`isin in chains.security_of or {a, b} & wanted` -> `({a, b} & wanted)`|not finished|caught by test_two_missing_renames_of_which_the_first_is_before_the_ranking_year|
|450|loader.py:460|`{a, b} & wanted` -> `(wanted)`|survived|no difference: only adds companies that no list, record or link names; none of them can come into scope|
|451|loader.py:460|`{a, b} & wanted` -> `({a, b})`|survived|no difference: only adds companies that no list, record or link names; none of them can come into scope|
|471|loader.py:466|`r.isin in whole and (day not in whole[r.isin] or SERIES.index(r.series) < SERIES.index(whole[r.isin][day].series))` -> `(r.isin in whole)`|survived|line rewritten by a fix; the mutants of the new line are caught|
|476|loader.py:466|`day not in whole[r.isin] or SERIES.index(r.series) < SERIES.index(whole[r.isin][day].series)` -> `(day not in whole[r.isin])`|survived|line rewritten by a fix; the mutants of the new line are caught|
|477|loader.py:466|`SERIES.index(r.series) < SERIES.index(whole[r.isin][day].series)` -> `(SERIES.index(r.series) <= SERIES.index(whole[r.isin][day].series))`|survived|line rewritten by a fix; the mutants of the new line are caught|
|483|loader.py:468|`security` -> `symbol`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|485|loader.py:470|`k.new` -> `k.old`|not finished|caught by test_a_new_company_that_trades_only_in_bz[change0-False]|
|486|loader.py:470|`k.source and k.kind in idn.CAPITAL_EVENTS` -> `(k.source or k.kind in idn.CAPITAL_EVENTS)`|not finished|caught by test_a_new_company_that_trades_only_in_bz[change2-True]|
|487|loader.py:470|`k.source and k.kind in idn.CAPITAL_EVENTS` -> `(k.kind in idn.CAPITAL_EVENTS)`|survived|caught by test_a_new_company_that_trades_only_in_bz[change1-True]|
|488|loader.py:470|`k.source and k.kind in idn.CAPITAL_EVENTS` -> `(k.source)`|not finished|caught by test_a_new_company_that_trades_only_in_bz[change2-True]|
|489|loader.py:470|`k.source and k.kind in idn.CAPITAL_EVENTS` -> `(True)`|survived|caught by test_a_new_company_that_trades_only_in_bz[change2-True]|
|490|loader.py:470|`k.kind in idn.CAPITAL_EVENTS` -> `(k.kind not in idn.CAPITAL_EVENTS)`|not finished|caught by test_a_new_company_that_trades_only_in_bz[change2-True]|
|493|loader.py:473|`r.series == "BZ"` -> `(r.series != 'BZ')`|not finished|caught by test_a_new_company_that_trades_only_in_bz[change2-True]|
|494|loader.py:473|`r.series == "BZ" and r.isin not in chains.security_of and r.isin not in documented \| unknown` -> `(r.series == 'BZ' or r.isin not in chains.security_of or r.isin not in documented \| unknown)`|not finished|caught by test_a_record_dated_before_the_first_trade_of_the_only_holder|
|497|loader.py:473|`r.series == "BZ" and r.isin not in chains.security_of and r.isin not in documented \| unknown` -> `(r.isin not in chains.security_of and r.isin not in documented \| unknown)`|survived|no difference: every ISIN outside BZ is in the chains, so the condition that is left is false for those rows|
|498|loader.py:473|`r.series == "BZ" and r.isin not in chains.security_of and r.isin not in documented \| unknown` -> `(r.series == 'BZ' and r.isin not in chains.security_of)`|survived|caught by test_a_new_company_that_trades_only_in_bz[change0-False]|
|499|loader.py:473|`r.series == "BZ" and r.isin not in chains.security_of and r.isin not in documented \| unknown` -> `(r.series == 'BZ' and r.isin not in documented \| unknown)`|caught by the full set only: test_from_files_to_result|caught by test_a_name_that_moves_to_bz_under_its_own_isin|
|502|loader.py:473|`documented \| unknown` -> `(documented)`|survived|**OPEN: question 1 to Sam (new ISIN only in BZ)**|
|503|loader.py:473|`documented \| unknown` -> `(unknown)`|survived|caught by test_a_new_company_that_trades_only_in_bz[change0-False]|
|504|loader.py:474|`unknown.add(r.isin)` -> `(None)`|survived|**OPEN: question 1 to Sam (new ISIN only in BZ)**|
|528|loader.py:527|`sorted(lookup.holders(symbol)) or [None]` -> `(sorted(lookup.holders(symbol)))`|not finished|caught by test_a_faulty_record_of_a_symbol_nobody_has_is_listed|
|549|loader.py:534|`on and len(among) > 1 and sessions[0] <= on < min(rows.get(security, ()), default=on)` -> `(on and sessions[0] <= on < min(rows.get(security, ()), default=on))`|survived|line rewritten by a fix; the mutants of the new line are caught|
|551|loader.py:534|`len(among) > 1` -> `(len(among) >= 1)`|survived|line rewritten by a fix; the mutants of the new line are caught|
|553|loader.py:534|`1` -> `0`|survived|line rewritten by a fix; the mutants of the new line are caught|
|556|loader.py:534|`sessions[0] <= on < min(rows.get(security, ()), default=on)` -> `(sessions[0] < on < min(rows.get(security, ()), default=on))`|survived|line rewritten by a fix; the mutants of the new line are caught|
|557|loader.py:534|`sessions[0] <= on < min(rows.get(security, ()), default=on)` -> `(sessions[0] <= on <= min(rows.get(security, ()), default=on))`|survived|line rewritten by a fix; the mutants of the new line are caught|
|560|loader.py:534|`0` -> `1`|survived|line rewritten by a fix; the mutants of the new line are caught|
|570|loader.py:536|`return None` -> `pass`|survived|caught by test_a_record_that_quotes_another_company_s_undated_row_keeps_its_date[Alpha Ltd.]|
|577|loader.py:538|`on` -> `day`|survived|caught by test_a_faulty_record_of_a_symbol_nobody_has_is_listed|
|578|loader.py:539|`return None` -> `pass`|survived|caught by test_a_record_with_an_isin_nobody_has_is_nobody_s|
|600|loader.py:551|`chains.security_of.get(r.get("isin")) or lookup(r["security"], date.fromisoformat(on))` -> `(chains.security_of.get(r.get('isin')) and lookup(r['security'], date.fromisoformat(on)))`|not finished|caught by test_the_old_company_of_a_listing_is_the_only_one_of_its_symbol|
|601|loader.py:551|`chains.security_of.get(r.get("isin")) or lookup(r["security"], date.fromisoformat(on))` -> `(chains.security_of.get(r.get('isin')))`|not finished|caught by test_the_old_company_of_a_listing_is_the_only_one_of_its_symbol|
|602|loader.py:551|`chains.security_of.get(r.get("isin")) or lookup(r["security"], date.fromisoformat(on))` -> `(lookup(r['security'], date.fromisoformat(on)))`|survived|caught by test_the_old_company_of_a_listing_is_the_one_whose_isin_the_record_states|
|607|loader.py:555|`lookup._holders.clear()` -> `(None)`|survived|no difference: nothing asks for the holders of a symbol before this line, so the memory it clears is empty|
|624|loader.py:592|`date.fromisoformat(archive.entries[r["file"]]["from"]) <= ac.COVERAGE[1]` -> `(date.fromisoformat(archive.entries[r['file']]['from']) < ac.COVERAGE[1])`|survived|caught by test_one_record_and_two_undated_rows_of_which_one_is_in_a_later_file[start0-True]|
|626|loader.py:592|`date.fromisoformat(archive.entries[r["file"]]["from"]) <= ac.COVERAGE[1]` -> `(True)`|survived|caught by test_one_record_and_two_undated_rows_of_which_one_is_in_a_later_file[start1-False]|
|627|loader.py:592|`1` -> `0`|survived|caught by test_one_record_and_two_undated_rows_of_which_one_is_in_a_later_file[start0-True]|
|644|loader.py:598|`(r["symbol"], r["purpose"]) == (symbol, purpose)` -> `(True)`|caught by the full set only: test_from_files_to_result|caught by test_undated_rows_of_two_companies_with_two_texts|
|682|loader.py:609|`raw.get("isin") and undated_row and chains.security_of.get(raw["isin"]) not in ( row_owners[record.symbol, None, record.row] or lookup.holde` -> `(False)`|not finished|caught by test_a_record_of_an_undated_row_of_a_symbol_nobody_has|
|688|loader.py:610|`row_owners[record.symbol, None, record.row] or lookup.holders(record.symbol)` -> `(row_owners[record.symbol, None, record.row] and lookup.holders(record.symbol))`|survived|caught by test_a_record_for_another_company_does_not_count_for_the_second_of_two_undated_rows|
|689|loader.py:610|`row_owners[record.symbol, None, record.row] or lookup.holders(record.symbol)` -> `(lookup.holders(record.symbol))`|survived|caught by test_a_record_for_another_company_does_not_count_for_the_second_of_two_undated_rows|
|690|loader.py:610|`row_owners[record.symbol, None, record.row] or lookup.holders(record.symbol)` -> `(row_owners[record.symbol, None, record.row])`|survived|no difference: the set left out is used only if the first one is empty, and then it is empty too (both come from the same holders)|
|693|loader.py:610|`record.symbol` -> `record.security`|survived|caught by test_a_record_of_an_undated_row_of_a_symbol_nobody_has|
|694|loader.py:611|`False` -> `True`|survived|caught by test_a_record_of_an_undated_row_of_a_symbol_nobody_has|
|700|loader.py:612|`undated_row and (record.source or "").strip() and (record.ex_date or record.kind is ac.Kind.NO_EFFECT)` -> `(undated_row and (record.source or '').strip())`|survived|caught by test_a_dividend_without_a_date_does_not_clear_an_undated_row|
|703|loader.py:612|`record.source or ""` -> `(record.source)`|survived|caught by test_a_record_of_an_undated_row_whose_source_is_null|
|721|loader.py:619|`on` -> `day`|survived|caught by test_a_faulty_record_of_a_symbol_nobody_has_is_listed|
|723|loader.py:624|`second and (not lookup.holders(record.symbol) or quoted and not own_row)` -> `(False)`|not finished|caught by test_a_typed_dividend_of_a_second_security|
|726|loader.py:624|`second and (not lookup.holders(record.symbol) or quoted and not own_row)` -> `(second)`|not finished|caught by test_a_typed_dividend_that_quotes_the_company_s_own_row[True]|
|735|loader.py:624|`quoted and not own_row` -> `(quoted)`|survived|caught by test_a_typed_dividend_that_quotes_the_company_s_own_row[True]|
|744|loader.py:640|`on` -> `day`|survived|caught by test_a_typed_action_that_may_be_either_security_s_is_shown_on_its_date|
|746|loader.py:641|`len(lookup.holders(record.symbol)) > 1` -> `(len(lookup.holders(record.symbol)) >= 1)`|not finished|caught by test_a_later_circular_replaces_a_record_without_its_amount|
|747|loader.py:641|`len(lookup.holders(record.symbol)) > 1` -> `(False)`|not finished|caught by test_a_faulty_record_that_states_one_holder_is_a_problem_of_both[fault1-UNDOCUMENTED_EVENT]|
|750|loader.py:641|`1` -> `0`|not finished|caught by test_a_later_circular_replaces_a_record_without_its_amount|
|751|loader.py:641|`1` -> `2`|not finished|caught by test_a_faulty_record_that_states_one_holder_is_a_problem_of_both[fault1-UNDOCUMENTED_EVENT]|
|752|loader.py:643|`ac.factor(record, float("inf"), 1.0)` -> `(None)`|survived|caught by test_a_faulty_record_that_states_one_holder_is_a_problem_of_both[fault1-UNDOCUMENTED_EVENT]|
|753|loader.py:645|`exc.problem.reason in (Reason.UNDOCUMENTED_EVENT, Reason.MISSING_TERMS)` -> `(exc.problem.reason not in (Reason.UNDOCUMENTED_EVENT, Reason.MISSING_TERMS))`|survived|caught by test_a_faulty_record_that_states_one_holder_is_a_problem_of_both[fault1-UNDOCUMENTED_EVENT]|
|754|loader.py:645|`exc.problem.reason in (Reason.UNDOCUMENTED_EVENT, Reason.MISSING_TERMS)` -> `(False)`|survived|caught by test_a_faulty_record_that_states_one_holder_is_a_problem_of_both[fault1-UNDOCUMENTED_EVENT]|
|756|loader.py:646|`doubt(exc.problem.reason, exc.problem.detail, record.symbol, record.ex_date)` -> `(None)`|survived|caught by test_a_faulty_record_that_states_one_holder_is_a_problem_of_both[fault1-UNDOCUMENTED_EVENT]|
|763|loader.py:647|`undated_row` -> `False`|survived|line rewritten by a fix; the mutants of the new line are caught|
|788|loader.py:661|`min` -> `max`|survived|caught by test_every_part_of_two_equal_undated_rows_needs_two_records|
|791|loader.py:661|`0` -> `1`|survived|no difference: without a record `rest` is None, so the count is not looked at|
|800|loader.py:662|`rest == "" or rest and ac.harmless(rest)` -> `(rest == '')`|survived|caught by test_a_meeting_left_of_an_undated_row_needs_no_record|
|815|loader.py:664|`row_owners[symbol, None, purpose] or lookup.holders(symbol) or { s for s, known in company_names.items() if s and ml.name_key(r["company"]) ` -> `(row_owners[symbol, None, purpose] or lookup.holders(symbol))`|survived|caught by test_an_undated_row_under_an_unknown_symbol_with_a_listed_company_s_name|
|816|loader.py:664|`row_owners[symbol, None, purpose] or lookup.holders(symbol) or { s for s, known in company_names.items() if s and ml.name_key(r["company"]) ` -> `(row_owners[symbol, None, purpose] or {s for s, known in company_names.items() if s and ml.name_key(r['company']) in known})`|survived|no difference: the set left out is used only if the first one is empty, and then it is empty too (both come from the same holders)|
|820|loader.py:664|`symbol` -> `security`|survived|caught by test_an_undated_row_under_an_unknown_symbol_with_a_listed_company_s_name|
|824|loader.py:665|`s and ml.name_key(r["company"]) in known` -> `(ml.name_key(r['company']) in known)`|survived|caught by test_an_undated_row_under_an_unknown_symbol_with_a_listed_company_s_name|
|829|loader.py:666|`r["series"] not in SERIES` -> `(False)`|survived|caught by test_an_undated_row_of_a_second_security_that_trades[PREFCO-whose0]|
|831|loader.py:667|`s` -> `who`|survived|caught by test_an_undated_row_of_a_second_security_that_trades[PREFCO-whose0]|
|833|loader.py:668|`p.series == r["series"]` -> `(p.series != r['series'])`|survived|caught by test_an_undated_row_of_a_second_security_that_trades[PREFCO-whose0]|
|834|loader.py:668|`p.series == r["series"] and of_second((p.isin, p.series), symbol)` -> `(p.series == r['series'] or of_second((p.isin, p.series), symbol))`|survived|caught by test_an_undated_row_of_one_of_two_second_securities|
|835|loader.py:668|`p.series == r["series"] and of_second((p.isin, p.series), symbol)` -> `(of_second((p.isin, p.series), symbol))`|survived|caught by test_an_undated_row_of_one_of_two_second_securities|
|836|loader.py:668|`p.series == r["series"] and of_second((p.isin, p.series), symbol)` -> `(p.series == r['series'])`|survived|caught by test_an_undated_row_of_a_second_security_that_trades[OTHER-whose1]|
|837|loader.py:668|`p.series == r["series"] and of_second((p.isin, p.series), symbol)` -> `(True)`|survived|caught by test_an_undated_row_of_one_of_two_second_securities|
|838|loader.py:668|`symbol` -> `security`|survived|caught by test_an_undated_row_of_a_second_security_that_trades[PREFCO-whose0]|
|859|loader.py:711|`c.effective or c.suspended` -> `(c.effective)`|survived|caught by test_a_record_with_only_a_suspension_date_is_no_crash[swap]|
|879|loader.py:735|`ac.COVERAGE[0] <= r["ex_date"] <= ac.COVERAGE[1]` -> `(ac.COVERAGE[0] < r['ex_date'] <= ac.COVERAGE[1])`|survived|no difference: only a row on the first day of the data, before every ranking year: out of scope either way|
|880|loader.py:735|`ac.COVERAGE[0] <= r["ex_date"] <= ac.COVERAGE[1]` -> `(ac.COVERAGE[0] <= r['ex_date'] < ac.COVERAGE[1])`|survived|caught by test_a_split_on_the_last_day_of_the_coverage_that_a_record_places|
|884|loader.py:735|`0` -> `1`|not finished|caught by test_a_split_row_a_record_gives_to_the_other_company_does_not_hide_the_face_value|
|885|loader.py:735|`1` -> `0`|not finished|caught by test_a_split_on_the_last_day_of_the_coverage_that_a_record_places|
|887|loader.py:739|`owners.get(r["source"]) or ac.whose(r, among, company_names, lookup)` -> `(owners.get(r['source']) and ac.whose(r, among, company_names, lookup))`|survived|caught by test_a_split_on_the_last_day_of_the_coverage_that_a_record_places|
|888|loader.py:739|`owners.get(r["source"]) or ac.whose(r, among, company_names, lookup)` -> `(ac.whose(r, among, company_names, lookup))`|survived|caught by test_a_split_on_the_last_day_of_the_coverage_that_a_record_places|
|889|loader.py:739|`owners.get(r["source"]) or ac.whose(r, among, company_names, lookup)` -> `(owners.get(r['source']))`|survived|caught by test_a_split_after_the_coverage_tells_the_face_value_before_it|
|909|loader.py:744|`not who and ac.tells_face_value(r["purpose"])` -> `(not who)`|survived|caught by test_a_meeting_of_a_company_nobody_knows_does_not_hide_the_face_value|
|918|loader.py:749|`s == chains.security_of.get(k.new) and abs((d - k.effective).days) <= ac.MOVED_DAYS` -> `(s == chains.security_of.get(k.new))`|survived|caught by test_a_split_row_more_than_60_days_before_the_link_does_not_date_it|
|920|loader.py:749|`abs((d - k.effective).days) <= ac.MOVED_DAYS` -> `(abs((d - k.effective).days) < ac.MOVED_DAYS)`|survived|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|922|loader.py:749|`d - k.effective` -> `(d)`|caught by the full set only: test_from_files_to_result|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|923|loader.py:749|`d - k.effective` -> `(d + k.effective)`|caught by the full set only: test_from_files_to_result|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|927|loader.py:749|`k.effective` -> `k.terms_dated`|caught by the full set only: test_from_files_to_result|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|932|loader.py:751|`t.kind in (ac.Kind.SPLIT, ac.Kind.REDUCTION)` -> `(True)`|not finished|caught by test_a_typed_bonus_does_not_change_the_face_value|
|937|loader.py:752|`c.effective` -> `c.terms_dated`|survived|caught by test_a_reduction_without_a_date_leaves_the_face_value_known|
|939|loader.py:752|`c.kind == "reduction"` -> `(c.kind != 'reduction')`|not finished|caught by test_a_reduction_without_a_date_leaves_the_face_value_known|
|940|loader.py:752|`c.kind == "reduction"` -> `(True)`|not finished|caught by test_a_reduction_without_a_date_leaves_the_face_value_known|
|946|loader.py:754|`k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k)` -> `(k.source or k.continuing or k.kind in ('split', 'consolidation', 'face_value', 'capital_reduction') or (not shown(k)))`|not finished|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|947|loader.py:754|`k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k)` -> `(k.continuing and k.kind in ('split', 'consolidation', 'face_value', 'capital_reduction') and (not shown(k)))`|survived|caught by test_links_that_do_not_change_the_face_value[change0]|
|948|loader.py:754|`k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k)` -> `(k.source and k.continuing and (k.kind in ('split', 'consolidation', 'face_value', 'capital_reduction')))`|survived|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|949|loader.py:754|`k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k)` -> `(k.source and k.continuing and (not shown(k)))`|survived|caught by test_links_that_do_not_change_the_face_value[change1]|
|950|loader.py:754|`k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k)` -> `(k.source and k.kind in ('split', 'consolidation', 'face_value', 'capital_reduction') and (not shown(k)))`|survived|caught by test_links_that_do_not_change_the_face_value[change2]|
|951|loader.py:754|`k.source and k.continuing and k.kind in ("split", "consolidation", "face_value", "capital_reduction") and not shown(k)` -> `(True)`|survived|caught by test_a_split_row_exactly_60_days_before_the_link_shows_the_face_value|
|954|loader.py:755|`on` -> `day`|not finished|caught by test_a_reduction_without_a_date_leaves_the_face_value_known|
|958|loader.py:755|`on and (s, on) not in dated` -> `((s, on) not in dated)`|survived|caught by test_a_reduction_without_a_date_leaves_the_face_value_known|
|966|loader.py:756|`on` -> `day`|survived|caught by test_a_typed_split_before_the_dividend_leaves_the_face_value_known|
|970|loader.py:763|`t.row not in purposes and (t.symbol, t.row) in undated_rows` -> `((t.symbol, t.row) in undated_rows)`|survived|caught by test_a_record_of_the_dated_row_of_two_beside_another_dividend|
|980|loader.py:764|`t.row not in purposes and t not in apart` -> `(t.row not in purposes)`|survived|caught by test_a_record_of_an_undated_row_on_the_day_of_a_meeting|
|1009|loader.py:777|`quoted` -> `False`|not finished|caught by test_a_record_that_says_what_the_text_says_is_reported_as_agreeing[Dividend - Rs 8 Per Share/ Bonus 1:4-record0]|
|1013|loader.py:778|`quoted` -> `unquoted`|survived|caught by test_a_record_that_says_what_the_text_says_is_reported_as_agreeing[Dividend - Rs 8 Per Share/ Bonus 1:4-record0]|
|1014|loader.py:778|`rest` -> `False`|survived|caught by test_a_record_that_says_what_the_text_says_is_reported_as_agreeing[Dividend - Rs 8 Per Share/ Bonus 1:4-record0]|
|1032|loader.py:782|`quoted` -> `True`|survived|no difference: parts of rows no record quotes are not compared, and the terms leave the part out|
|1041|loader.py:807|`words` -> `purpose`|survived|no difference: for a row no record quotes the two texts are the same|
|1069|loader.py:885|`rest is None` -> `(False)`|survived|caught by test_a_record_on_a_compound_row_of_a_second_security_names_its_part|
|1071|loader.py:886|`dates.add(r["ex_date"])` -> `(None)`|survived|caught by test_a_record_on_a_compound_row_of_a_second_security_names_its_part|
|1085|loader.py:906|`k.source and k.kind in idn.CAPITAL_EVENTS and not k.count_unchanged and key[0] in (k.old, k.new)` -> `(k.kind in idn.CAPITAL_EVENTS and (not k.count_unchanged) and (key[0] in (k.old, k.new)))`|survived|caught by test_which_links_put_the_units_of_a_second_security_in_doubt[change1-False]|
|1086|loader.py:906|`k.source and k.kind in idn.CAPITAL_EVENTS and not k.count_unchanged and key[0] in (k.old, k.new)` -> `(k.source and (not k.count_unchanged) and (key[0] in (k.old, k.new)))`|survived|caught by test_which_links_put_the_units_of_a_second_security_in_doubt[change2-False]|
|1088|loader.py:906|`k.source and k.kind in idn.CAPITAL_EVENTS and not k.count_unchanged and key[0] in (k.old, k.new)` -> `(k.source and k.kind in idn.CAPITAL_EVENTS and (not k.count_unchanged))`|survived|caught by test_which_links_put_the_units_of_a_second_security_in_doubt[change3-False]|
|1100|loader.py:917|`found.add(lookup(c["security"], c["from"]))` -> `(None)`|survived|caught by test_an_open_case_reaches_the_company_its_symbol_led_from_on_its_date|
|1109|loader.py:925|`k.source and k.continuing and k.kind in idn.CAPITAL_EVENTS` -> `(k.source and k.continuing)`|survived|caught by test_a_change_that_is_no_share_count_event|
|1113|loader.py:927|`k.new` -> `k.old`|survived|caught by test_an_isin_two_others_merge_into|
|1118|loader.py:928|`a.kind.value in (*ac.SHARE_BASIS, k.kind) and a.ex_date` -> `(a.kind.value in (*ac.SHARE_BASIS, k.kind))`|survived|caught by test_an_undated_bonus_does_not_explain_an_isin_change|
|1120|loader.py:929|`known += [c.effective for c in cessations.get(s, ()) if c.kind == "reduction" and c.effective]` -> `pass`|survived|caught by test_which_ledger_records_explain_an_isin_change[reduction-0-True]|
|1126|loader.py:929|`c.kind == "reduction"` -> `(c.kind != 'reduction')`|survived|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1127|loader.py:929|`c.kind == "reduction" and c.effective` -> `(c.kind == 'reduction' or c.effective)`|survived|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1128|loader.py:929|`c.kind == "reduction" and c.effective` -> `(c.effective)`|survived|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1129|loader.py:929|`c.kind == "reduction" and c.effective` -> `(c.kind == 'reduction')`|survived|caught by test_which_ledger_records_explain_an_isin_change[reduction-None-False]|
|1130|loader.py:929|`c.kind == "reduction" and c.effective` -> `(True)`|survived|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1139|loader.py:930|`abs((d - k.effective).days) <= ac.MOVED_DAYS` -> `(abs((d - k.effective).days) < ac.MOVED_DAYS)`|survived|caught by test_a_bonus_exactly_60_days_before_the_change_explains_it|
|1172|runner.py:147|`scope.add_id(security, d.sessions[max(0, i - 252)], d.sessions[min(i + 1, len(d.sessions) - 1)])` -> `(None)`|not finished|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1175|runner.py:147|`0` -> `1`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1177|runner.py:147|`252` -> `251`|not finished|caught by test_an_isin_change_at_the_start_of_the_ranking_year[-252-True]|
|1178|runner.py:147|`252` -> `253`|not finished|caught by test_an_isin_change_at_the_start_of_the_ranking_year[-253-False]|
|1179|runner.py:147|`min` -> `max`|not finished|caught by test_an_isin_change_after_the_sale[1-False]|
|1180|runner.py:147|`i + 1` -> `(i - 1)`|not finished|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1181|runner.py:147|`1` -> `0`|not finished|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[0-True]|
|1182|runner.py:147|`1` -> `2`|not finished|caught by test_an_isin_change_of_a_ranked_name_that_was_never_bought[1-False]|
|1183|runner.py:147|`len(d.sessions) - 1` -> `(len(d.sessions) + 1)`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1184|runner.py:147|`1` -> `0`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1185|runner.py:147|`1` -> `2`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1186|runner.py:179|`scope.add_id(security, d.sessions[max(0, index[start] - 252)], last)` -> `(None)`|not finished|caught by test_an_isin_change_of_an_acquirer_in_the_year_before_its_delivery[-252-True]|
|1189|runner.py:179|`0` -> `1`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1191|runner.py:179|`start` -> `end`|not finished|caught by test_an_isin_change_of_an_acquirer_in_the_year_before_its_delivery[-252-True]|
|1192|runner.py:179|`252` -> `251`|not finished|caught by test_an_isin_change_of_an_acquirer_in_the_year_before_its_delivery[-252-True]|
|1193|runner.py:179|`252` -> `253`|not finished|caught by test_an_isin_change_of_an_acquirer_in_the_year_before_its_delivery[-253-False]|
|1198|runner.py:184|`scope.add_id(security, start, end)` -> `(None)`|not finished|caught by test_an_unreadable_row_of_an_acquirer_under_its_old_symbol|
|1208|runner.py:192|`valid_observation(row)` -> `(True)`|survived|caught by test_a_link_on_the_first_day_a_name_trades[True]|
|1215|runner.py:194|`first and first < simulator._session(d.sessions, on) and scope(None, on, security)` -> `(first and scope(None, on, security))`|survived|caught by test_an_isin_change_on_the_first_day_of_trading[0-False]|
|1217|runner.py:194|`first < simulator._session(d.sessions, on)` -> `(first <= simulator._session(d.sessions, on))`|survived|caught by test_an_isin_change_on_the_first_day_of_trading[0-False]|
|1232|runner.py:202|`listed & {security, old, new}` -> `(listed)`|survived|caught by test_a_missing_rename_of_a_company_only_a_record_names|
|1233|runner.py:202|`listed & {security, old, new}` -> `({security, old, new})`|survived|caught by test_a_missing_rename_of_a_company_only_a_record_names|
|1234|runner.py:202|`listed & {security, old, new} and d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)] and passes_raw_checks(row` -> `(listed & {security, old, new} or d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)] or passes_raw_checks(rows`|survived|caught by test_a_missing_rename_of_a_listed_name_too_young_to_rank|
|1237|runner.py:202|`listed & {security, old, new} and d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)] and passes_raw_checks(row` -> `(d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)] and passes_raw_checks(rows, d.sessions, rank))`|survived|caught by test_a_missing_rename_of_a_company_only_a_record_names|
|1238|runner.py:202|`listed & {security, old, new} and d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)] and passes_raw_checks(row` -> `(listed & {security, old, new} and passes_raw_checks(rows, d.sessions, rank))`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1242|runner.py:202|`d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)]` -> `(d.sessions[max(0, i - 252)] < on <= d.sessions[min(i + 1, len(d.sessions) - 1)])`|survived|caught by test_the_first_day_of_the_ranking_year_under_an_unlinked_name[-252-True]|
|1243|runner.py:202|`d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)]` -> `(d.sessions[max(0, i - 252)] <= on < d.sessions[min(i + 1, len(d.sessions) - 1)])`|survived|caught by test_an_unlinked_name_from_the_execution_of_the_last_list_on[1-True]|
|1247|runner.py:202|`0` -> `1`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1249|runner.py:202|`252` -> `251`|survived|caught by test_the_first_day_of_the_ranking_year_under_an_unlinked_name[-252-True]|
|1250|runner.py:202|`252` -> `253`|survived|caught by test_the_first_day_of_the_ranking_year_under_an_unlinked_name[-253-False]|
|1252|runner.py:202|`min` -> `max`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1253|runner.py:202|`i + 1` -> `(i - 1)`|survived|caught by test_an_unlinked_name_from_the_execution_of_the_last_list_on[1-True]|
|1254|runner.py:202|`1` -> `0`|survived|caught by test_an_unlinked_name_from_the_execution_of_the_last_list_on[1-True]|
|1255|runner.py:202|`1` -> `2`|survived|caught by test_an_unlinked_name_from_the_execution_of_the_last_list_on[2-False]|
|1256|runner.py:202|`len(d.sessions) - 1` -> `(len(d.sessions) + 1)`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1257|runner.py:202|`1` -> `0`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1258|runner.py:202|`1` -> `2`|survived|no difference: a bound at the ends of the data; the first ranking has over 252 sessions before it and data run on after the last, so it never binds|
|1259|runner.py:203|`listed & {security, old, new} and d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)] and passes_raw_checks(row` -> `(listed & {security, old, new} and d.sessions[max(0, i - 252)] <= on <= d.sessions[min(i + 1, len(d.sessions) - 1)])`|survived|caught by test_a_missing_rename_of_a_listed_name_too_young_to_rank|
|1268|runner.py:205|`security in held` -> `(security not in held)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|1269|runner.py:205|`security in held and any(c.kind in simulator.CONSIDERATION and c.effective and c.effective < on for c in d.cessations.get(security, ()))` -> `(security in held or any((c.kind in simulator.CONSIDERATION and c.effective and (c.effective < on) for c in d.cessations.get(security, ())))`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1270|runner.py:205|`security in held and any(c.kind in simulator.CONSIDERATION and c.effective and c.effective < on for c in d.cessations.get(security, ()))` -> `(False)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|1272|runner.py:205|`security in held and any(c.kind in simulator.CONSIDERATION and c.effective and c.effective < on for c in d.cessations.get(security, ()))` -> `(any((c.kind in simulator.CONSIDERATION and c.effective and (c.effective < on) for c in d.cessations.get(security, ()))))`|survived|caught by test_a_company_paid_out_that_trades_on_under_an_unlinked_name|
|1273|runner.py:205|`security in held and any(c.kind in simulator.CONSIDERATION and c.effective and c.effective < on for c in d.cessations.get(security, ()))` -> `(security in held)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1275|runner.py:205|`c.kind in simulator.CONSIDERATION` -> `(c.kind not in simulator.CONSIDERATION)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|1276|runner.py:205|`c.kind in simulator.CONSIDERATION and c.effective and c.effective < on` -> `(c.kind in simulator.CONSIDERATION or c.effective or c.effective < on)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1277|runner.py:205|`c.kind in simulator.CONSIDERATION and c.effective and c.effective < on` -> `(c.effective and c.effective < on)`|survived|caught by test_a_sold_name_with_no_record_of_an_end|
|1278|runner.py:205|`c.kind in simulator.CONSIDERATION and c.effective and c.effective < on` -> `(c.kind in simulator.CONSIDERATION and c.effective < on)`|survived|caught by test_a_sold_name_with_no_record_of_an_end|
|1279|runner.py:205|`c.kind in simulator.CONSIDERATION and c.effective and c.effective < on` -> `(c.kind in simulator.CONSIDERATION and c.effective)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1286|runner.py:205|`c.effective` -> `c.suspended`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|1288|runner.py:205|`c.effective < on` -> `(c.effective <= on)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[0-False]|
|1292|runner.py:207|`scope.add_id(security, on, on)` -> `(None)`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|1296|runner.py:207|`on` -> `day`|survived|caught by test_a_sold_name_is_in_scope_only_if_its_record_came_first[-1-True]|
|1302|runner.py:300|`r["ex_date"] and r["ex_date"].isoformat()` -> `(r['ex_date'] or r['ex_date'].isoformat())`|survived|caught by test_an_undated_row_in_the_record_of_the_run|
|1303|runner.py:300|`r["ex_date"] and r["ex_date"].isoformat()` -> `(r['ex_date'])`|survived|caught by test_an_undated_row_in_the_record_of_the_run|
|1304|runner.py:300|`r["ex_date"] and r["ex_date"].isoformat()` -> `(r['ex_date'].isoformat())`|survived|caught by test_an_undated_row_in_the_record_of_the_run|
|1305|simulator.py:390|`False` -> `True`|not finished|caught by test_a_reduction_after_the_mark_of_a_name_that_trades_again_is_worth_its_first_close[basket]|
|1306|simulator.py:390|`False` -> `True`|survived|no difference: `exits` counts only together with `resumed`, and every caller that gives one gives both|
|1312|simulator.py:398|`c.kind == "swap" and c.acquirer == s` -> `(c.acquirer == s)`|survived|caught by test_a_record_of_another_kind_that_names_the_company_is_no_swap[benchmark]|
|1323|simulator.py:399|`x.kind == "reduction" and x.effective and c.effective and self.session(x.effective) == self.session(c.effective)` -> `(x.kind == 'reduction' and c.effective and (self.session(x.effective) == self.session(c.effective)))`|survived|caught by test_a_swap_into_the_own_shares_beside_an_undated_record[dates0]|
|1324|simulator.py:399|`x.kind == "reduction" and x.effective and c.effective and self.session(x.effective) == self.session(c.effective)` -> `(x.kind == 'reduction' and x.effective and (self.session(x.effective) == self.session(c.effective)))`|survived|caught by test_a_swap_into_the_own_shares_beside_an_undated_record[dates1]|
|1333|simulator.py:400|`x.kind == "reduction" and x.effective and c.effective and self.session(x.effective) == self.session(c.effective)` -> `(x.kind == 'reduction' and x.effective and c.effective)`|survived|caught by test_a_swap_into_the_own_shares_and_a_reduction[3-NO_ACQUIRER_CLOSE]|
|1345|simulator.py:401|`stop(Reason.SAME_DAY_ORDER, "capital reduction on the session of a swap that names the company " "itself", s, c.effective)` -> `(stop(Reason.SAME_DAY_ORDER, 'capital reduction on the session of a swap that names the company itself', c.effective, s))`|survived|caught by test_a_swap_into_the_own_shares_and_a_reduction[0-SAME_DAY_ORDER]|
|1350|simulator.py:402|`c.effective` -> `c.terms_dated`|survived|caught by test_a_swap_into_the_own_shares_and_a_reduction[0-SAME_DAY_ORDER]|
|1357|simulator.py:403|`c.effective or day` -> `(c.effective and day)`|survived|caught by test_a_swap_into_the_own_shares_and_a_reduction[3-NO_ACQUIRER_CLOSE]|
|1358|simulator.py:403|`c.effective or day` -> `(c.effective)`|survived|caught by test_a_swap_into_the_own_shares_beside_an_undated_record[dates1]|
|1359|simulator.py:403|`c.effective or day` -> `(day)`|survived|caught by test_a_swap_into_the_own_shares_and_a_reduction[3-NO_ACQUIRER_CLOSE]|
|1361|simulator.py:403|`day` -> `on`|survived|caught by test_a_swap_into_the_own_shares_beside_an_undated_record[dates1]|
|1369|simulator.py:407|`exits and resumed` -> `(exits)`|survived|no difference: `exits` is asked for resumed names only|
|1385|simulator.py:412|`c.effective <= day` -> `(c.effective < day)`|survived|caught by test_a_reduction_and_a_cancellation_on_the_day_of_an_execution[368]|
|1389|simulator.py:412|`c.effective <= day and self.session(c.effective) <= ends and not trading_cash_reduction(self.m, s, c, day)` -> `(self.session(c.effective) <= ends and (not trading_cash_reduction(self.m, s, c, day)))`|survived|no difference: follows from the other condition: its session is on or before that of the cancellation, itself by that day|
|1391|simulator.py:412|`day` -> `ends`|survived|no difference: the same: the effective date is on or before the cancellation in both forms|
|1400|simulator.py:413|`c.effective <= day and self.session(c.effective) <= ends and not trading_cash_reduction(self.m, s, c, day)` -> `(c.effective <= day and self.session(c.effective) <= ends)`|survived|caught by test_a_reduction_that_kept_trading_leaves_no_cash_to_a_cancellation[basket]|
|1410|simulator.py:414|`(s, c.effective) not in spent` -> `(True)`|survived|caught by test_a_cancellation_after_the_execution_that_booked_the_reduction[basket]|
|1412|simulator.py:414|`c.effective` -> `c.listing_date`|survived|caught by test_a_cancellation_after_the_execution_that_booked_the_reduction[basket]|
|1431|simulator.py:417|`not self.traded_since(replace(c, kind="swap", acquirer=s), s, day)` -> `(True)`|survived|caught by test_shares_bought_long_after_a_reduction_get_none_of_its_cash[basket]|
|1461|simulator.py:420|`resumed or c in dark` -> `(True)`|survived|line rewritten by a fix; the mutants of the new line are caught|
|1463|simulator.py:420|`dark` -> `paid`|survived|line rewritten by a fix; the mutants of the new line are caught|
|1483|simulator.py:466|`self.session(record.share_date) < (on := self.session(record.effective))` -> `(self.session(record.share_date) <= (on := self.session(record.effective)))`|survived|no difference: replaces a date by the session it already counts as; an event in between is on a closed day and stops the run (A9 §7)|
|1494|simulator.py:467|`on` -> `day`|survived|caught by test_shares_dated_before_the_swap_are_due_on_its_effective_session|
|1553|simulator.py:652|`record.kind == "swap" and record.acquirer != s` -> `(record.kind == 'swap' or record.acquirer != s)`|not finished|caught by test_an_isin_change_of_the_company_that_pays_cash[benchmark]|
|1554|simulator.py:652|`record.kind == "swap" and record.acquirer != s` -> `(record.acquirer != s)`|not finished|caught by test_an_isin_change_of_the_company_that_pays_cash[benchmark]|
|1555|simulator.py:652|`record.kind == "swap" and record.acquirer != s` -> `(record.kind == 'swap')`|survived|no difference: for a company's own reduction it only checks the same company twice|
|1566|simulator.py:655|`not dates` -> `(False)`|not finished|caught by test_two_records_are_a_conflict_also_when_the_acquirer_never_closes|
|1569|simulator.py:656|`continue` -> `pass`|not finished|caught by test_two_records_are_a_conflict_also_when_the_acquirer_never_closes|
|1581|simulator.py:658|`record.acquirer == s and record.share_date > self.m.terminal and self.closed_from(s, record.effective)` -> `(record.acquirer == s and record.share_date > self.m.terminal)`|survived|caught by test_an_old_isin_change_and_new_shares_that_never_trade[benchmark-350]|
|1582|simulator.py:658|`record.acquirer == s and record.share_date > self.m.terminal and self.closed_from(s, record.effective)` -> `(record.acquirer == s and self.closed_from(s, record.effective))`|survived|caught by test_an_isin_change_after_the_delivery_does_not_touch_the_terms[350]|
|1589|simulator.py:658|`record.share_date > self.m.terminal` -> `(record.share_date >= self.m.terminal)`|survived|caught by test_an_isin_change_after_the_delivery_does_not_touch_the_terms[368]|
|1603|simulator.py:659|`self.valued_after_mark(record, s) or end` -> `(self.valued_after_mark(record, s))`|survived|caught by test_an_old_isin_change_and_new_shares_that_never_trade[benchmark-351]|
|1620|simulator.py:662|`s` -> `who`|survived|caught by test_an_acquirer_without_a_close_is_a_problem_of_the_old_company|
|1627|simulator.py:663|`record.share_date or self.m.terminal` -> `(record.share_date)`|survived|caught by test_a_swap_without_a_share_date_beside_an_isin_change|
|1641|simulator.py:668|`d >= self.m.sessions[0]` -> `(d > self.m.sessions[0])`|survived|caught by test_an_isin_change_on_the_first_session_and_an_undated_document|
|1642|simulator.py:668|`0` -> `1`|survived|caught by test_an_isin_change_on_the_first_session_and_an_undated_document|
|1650|simulator.py:668|`min(record.terms_dated, settled) <= on <= max(record.terms_dated, end)` -> `(min(record.terms_dated, settled) < on <= max(record.terms_dated, end))`|survived|caught by test_an_isin_change_since_the_terms_of_a_cash_record[200]|
|1667|simulator.py:670|`Problem(Reason.MISSING_TERMS, f"claim from {s}: the ISIN of {who} changes on {d}, and no " "source says by what share ratio", s, record.effe` -> `(Problem(Reason.MISSING_TERMS, f'claim from {s}: the ISIN of {who} changes on {d}, and no source says by what share ratio', record.effective`|caught by the full set only: test_fuzz[generate12]|caught by test_an_isin_change_since_the_terms_of_a_cash_record[321]|
|1685|simulator.py:834|`record is None or record.acquirer != source or not (cancelled := self.cancellations(source, day))` -> `(record is None or not (cancelled := self.cancellations(source, day)))`|not finished|caught by test_a_later_cancellation_of_the_old_company_leaves_the_claim_on_the_acquirer[basket-368]|
|1689|simulator.py:834|`record.acquirer` -> `record.security`|not finished|caught by test_a_later_cancellation_of_the_old_company_leaves_the_claim_on_the_acquirer[basket-368]|
|1718|simulator.py:840|`c.effective and self.session(after) < self.session(c.effective) <= ends and (c.kind in ("cash", "swap") or c.kind == "reduction" and c.cash_` -> `(self.session(after) < self.session(c.effective) <= ends and (c.kind in ('cash', 'swap') or (c.kind == 'reduction' and c.cash_per_share and `|survived|caught by test_a_notice_without_an_effective_date_is_no_record_with_proceeds[benchmark]|
|1719|simulator.py:840|`self.session(after) < self.session(c.effective) <= ends` -> `(self.session(after) < self.session(c.effective) < ends)`|survived|caught by test_a_cash_record_on_the_session_of_the_cancellation[350-366]|
|1736|simulator.py:841|`c.kind == "reduction" and c.cash_per_share and not trading_cash_reduction(self.m, s, c, day)` -> `(c.cash_per_share and (not trading_cash_reduction(self.m, s, c, day)))`|survived|**UNEXPLAINED: differs if a record says 'cancelled without consideration' and also states cash; the loader accepts that and ignores the cash**|
|1737|simulator.py:841|`c.kind == "reduction" and c.cash_per_share and not trading_cash_reduction(self.m, s, c, day)` -> `(c.kind == 'reduction' and (not trading_cash_reduction(self.m, s, c, day)))`|survived|caught by test_a_reduction_without_cash_before_the_cancellation_pays_nothing[basket]|
|1738|simulator.py:842|`c.kind == "reduction" and c.cash_per_share and not trading_cash_reduction(self.m, s, c, day)` -> `(c.kind == 'reduction' and c.cash_per_share)`|survived|caught by test_a_reduction_of_a_trading_name_before_its_cancellation[basket]|
|1744|simulator.py:842|`day` -> `ends`|survived|no difference: differs only if the name trades after its cancellation, and that stops the run (A6, 2)|
|1747|simulator.py:850|`self.observed(s, self.m.terminal)` -> `(False)`|survived|caught by test_a_record_after_the_mark_of_a_name_that_trades_at_the_mark[benchmark]|
|1749|simulator.py:850|`self.observed(s, self.m.terminal)` -> `(self.observed(self.m.terminal, s))`|survived|caught by test_a_record_after_the_mark_of_a_name_that_trades_at_the_mark[benchmark]|
|1751|simulator.py:851|`return False` -> `pass`|survived|caught by test_a_record_after_the_mark_of_a_name_that_trades_at_the_mark[benchmark]|
|1752|simulator.py:851|`False` -> `True`|survived|caught by test_a_record_after_the_mark_of_a_name_that_trades_at_the_mark[benchmark]|
|1754|simulator.py:852|`1` -> `2`|survived|caught by test_a_cancellation_on_the_last_day_of_the_data[benchmark]|
|1758|simulator.py:853|`record is not None and record.kind != "cancelled"` -> `(False)`|survived|caught by test_a_second_equal_reduction_after_the_mark_competes_in_any_order[False]|
|1764|simulator.py:854|`raise stop(Reason.CONFLICTING_EVIDENCE, "a further record after its capital reduction", s, record.effective)` -> `pass`|survived|caught by test_a_second_equal_reduction_after_the_mark_competes_in_any_order[False]|
|1765|simulator.py:854|`stop(Reason.CONFLICTING_EVIDENCE, "a further record after its capital reduction", s, record.effective)` -> `(stop(Reason.CONFLICTING_EVIDENCE, 'a further record after its capital reduction', record.effective, s))`|survived|caught by test_a_second_equal_reduction_after_the_mark_competes_in_any_order[False]|
|1777|simulator.py:864|`spent and self.cancelled_after_mark(s, spent)` -> `(self.cancelled_after_mark(s, spent))`|survived|no difference: in the sensitivity new shares are always delivered when they are booked, so nothing is undelivered there|
|1828|simulator.py:990|`6` -> `5`|not finished|caught by test_the_close_that_values_a_claim_five_sessions_later_is_in_scope|
|1829|simulator.py:990|`6` -> `7`|survived|no difference: a first close on the 6th session stops the run anyway|
|1846|simulator.py:1015|`record.kind != "swap" or record.acquirer != s` -> `(record.kind != 'swap')`|survived|no difference: asked about a name that trades only if its own reduction is due; a swap beside it is a conflict and stops first|
|1854|simulator.py:1016|`Problem(Reason.CONFLICTING_EVIDENCE, "trades after its consideration took effect", s, day)` -> `(Problem(Reason.CONFLICTING_EVIDENCE, 'trades after its consideration took effect', day, s))`|survived|caught by test_a_company_that_trades_on_the_mark_after_its_cancellation_is_named|
|1868|simulator.py:1048|`cancel(day)` -> `(None)`|not finished|caught by test_new_shares_cancelled_between_two_executions_before_their_delivery[basket]|
|1891|simulator.py:1084|`bought(record, s)` -> `(None)`|not finished|caught by test_a_reduction_on_the_day_the_shares_were_bought|
|1901|simulator.py:1093|`record.acquirer != s or record.kind == "cash"` -> `(record.acquirer != s and record.kind == 'cash')`|not finished|caught by test_a_cancelled_company_that_trades_again|
|1902|simulator.py:1093|`record.acquirer != s or record.kind == "cash"` -> `(False)`|not finished|caught by test_a_cancelled_company_that_trades_again|
|1904|simulator.py:1093|`record.acquirer != s or record.kind == "cash"` -> `(record.acquirer != s)`|survived|caught by test_new_shares_of_a_reduction_that_were_cancelled_and_trade_again|
|1905|simulator.py:1093|`record.acquirer != s or record.kind == "cash"` -> `(record.kind == 'cash')`|not finished|caught by test_a_cancelled_company_that_trades_again|
|1908|simulator.py:1102|`shares_due[:] = [x for x in shares_due if x[0] > day]` -> `pass`|not finished|caught by test_shares_of_a_swap_are_held_until_the_sale[331]|
|1910|simulator.py:1102|`x[0] > day` -> `(x[0] >= day)`|survived|caught by test_shares_of_a_swap_are_held_until_the_sale[347]|
|1911|simulator.py:1102|`x[0] > day` -> `(True)`|not finished|caught by test_shares_of_a_swap_are_held_until_the_sale[331]|
|1921|simulator.py:1168|`booked is not None and booked.kind == "swap" and booked.acquirer == s and not data.closed_from(s, booked.effective)` -> `(False)`|survived|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|1923|simulator.py:1168|`booked is not None and booked.kind == "swap" and booked.acquirer == s and not data.closed_from(s, booked.effective)` -> `(booked is not None and booked.acquirer == s and (not data.closed_from(s, booked.effective)))`|survived|no difference: cash of an own reduction already cancelled: asked again at the end of the data, the same record comes back|
|1925|simulator.py:1168|`booked is not None and booked.kind == "swap" and booked.acquirer == s and not data.closed_from(s, booked.effective)` -> `(booked is not None and booked.kind == 'swap' and (not data.closed_from(s, booked.effective)))`|survived|caught by test_a_swap_before_the_mark_that_a_cancellation_follows_after_it|
|1927|simulator.py:1168|`booked.kind == "swap"` -> `(booked.kind != 'swap')`|survived|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|1929|simulator.py:1168|`booked.acquirer == s` -> `(booked.acquirer != s)`|survived|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|1953|simulator.py:1173|`record and record.acquirer == s and record.kind == "swap" and not resumed and data.traded_since(record, s, end)` -> `(record and record.acquirer == s and (not resumed) and data.traded_since(record, s, end))`|survived|caught by test_a_part_nobody_can_settle_of_a_cancelled_company_that_trades_after_the_mark[part0]|
|1954|simulator.py:1173|`record and record.acquirer == s and record.kind == "swap" and not resumed and data.traded_since(record, s, end)` -> `(record and record.acquirer == s and (record.kind == 'swap') and (not resumed))`|survived|caught by test_the_scope_of_new_shares_that_are_not_delivered_by_the_mark|
|1955|simulator.py:1173|`record and record.acquirer == s and record.kind == "swap" and not resumed and data.traded_since(record, s, end)` -> `(record and record.acquirer == s and (record.kind == 'swap') and data.traded_since(record, s, end))`|survived|**OPEN: question 3 to Sam (reduction, dark, trades again before the final date)**|
|1956|simulator.py:1173|`record and record.acquirer == s and record.kind == "swap" and not resumed and data.traded_since(record, s, end)` -> `(record and record.kind == 'swap' and (not resumed) and data.traded_since(record, s, end))`|survived|caught by test_an_old_company_that_trades_after_the_mark_leaves_its_claim_in_scope|
|1984|simulator.py:1199|`got and got[0] >= mark` -> `(False)`|survived|caught by test_shares_worth_their_close_on_the_mark_are_not_held|
|1989|simulator.py:1199|`got[0] >= mark` -> `(got[0] > mark)`|survived|caught by test_shares_worth_their_close_on_the_mark_are_not_held|
|1997|simulator.py:1200|`record is not None and record.kind == "cash"` -> `(False)`|survived|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|1999|simulator.py:1200|`record is not None and record.kind == "cash"` -> `(record is not None)`|caught by the full set only: test_variant_markets_agree[few_targets-basket-INVESTED_GATE]|caught by test_a_reduction_to_nothing_before_the_mark[benchmark]|
|2001|simulator.py:1200|`record.kind == "cash"` -> `(record.kind != 'cash')`|caught by the full set only: test_variant_markets_agree[few_targets-basket-INVESTED_GATE]|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|2002|simulator.py:1201|`rests_on(record, s, record.effective)` -> `(None)`|survived|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|2015|simulator.py:1204|`record.acquirer == s and record.kind == "swap" and data.closed_from(s, record.effective)` -> `(record.acquirer == s and data.closed_from(s, record.effective))`|survived|caught by test_a_scheme_after_the_reduction_of_a_company_cancelled_since[basket-355]|
|2017|simulator.py:1204|`record.acquirer == s and record.kind == "swap" and data.closed_from(s, record.effective)` -> `(record.kind == 'swap' and data.closed_from(s, record.effective))`|survived|no difference: checks a date again that was checked just before, or a close on or after the mark, which already stops the run (A9 §10)|
|2031|simulator.py:1206|`0` -> `1`|survived|caught by test_a_reduction_before_the_mark_with_its_first_close_after_it_stops[None]|
|2033|simulator.py:1206|`got[0] >= mark` -> `(got[0] > mark)`|survived|no difference: checks a date again that was checked just before, or a close on or after the mark, which already stops the run (A9 §10)|
|2034|simulator.py:1206|`got[0] >= mark` -> `(False)`|survived|no difference: checks a date again that was checked just before, or a close on or after the mark, which already stops the run (A9 §10)|
|2039|simulator.py:1207|`got[0] < mark < record.share_date` -> `(got[0] < mark <= record.share_date)`|survived|caught by test_a_scheme_after_new_shares_were_delivered_on_the_mark[basket-380]|
|2041|simulator.py:1207|`got[0] < mark < record.share_date` -> `(got[0] <= mark < record.share_date)`|survived|no difference: a close exactly on the mark means the name trades there, and then nothing is booked|
|2043|simulator.py:1207|`got[0] < mark < record.share_date` -> `(False)`|survived|caught by test_a_scheme_after_the_mark_of_new_shares_that_never_trade[basket]|
|2047|simulator.py:1207|`record.share_date` -> `record.effective`|survived|caught by test_a_scheme_after_the_mark_of_new_shares_that_never_trade[basket]|
|2052|simulator.py:1209|`record.share_date` -> `record.cash_date`|survived|caught by test_a_scheme_between_the_later_close_and_the_delivery|
|2054|simulator.py:1209|`later` -> `False`|survived|caught by test_a_scheme_between_the_later_close_and_the_delivery|
|2056|simulator.py:1209|`0` -> `1`|survived|caught by test_a_scheme_after_the_mark_of_new_shares_that_never_trade[basket]|
|2079|simulator.py:1213|`spent \| {(s, on)}` -> `({(s, on)})`|survived|no difference: two different cash reductions of one company already conflict|
|2083|simulator.py:1227|`Walk(intervals, list(cases.values()), list(dict.fromkeys(problems)), uncredited, claims, basis)` -> `(Walk(intervals, list(cases.values()), list(dict.fromkeys(problems)), uncredited, basis, claims))`|not finished|caught by test_a_reduction_on_the_mark_is_in_scope_from_its_document_on|
|2102|simulator.py:1331|`mark and record.kind == "swap" and record.acquirer == s and not data.closed_from(s, record.effective)` -> `(mark and record.acquirer == s and (not data.closed_from(s, record.effective)))`|survived|no difference: the final valuation books the same cash with the same number of shares|
|2105|simulator.py:1331|`mark and record.kind == "swap" and record.acquirer == s and not data.closed_from(s, record.effective)` -> `(record.kind == 'swap' and record.acquirer == s and (not data.closed_from(s, record.effective)))`|survived|no difference: at a rebalance a record without an earlier close has already stopped, or is still carried|
|2119|simulator.py:1344|`record.acquirer` -> `record.security`|survived|no difference: a second guard: the check before the simulation (walk) has the same condition and stops first|
|2121|simulator.py:1344|`record.acquirer != s or record.kind == "cash"` -> `(record.acquirer != s and record.kind == 'cash')`|survived|no difference: a second guard: the check before the simulation (walk) has the same condition and stops first|
|2122|simulator.py:1344|`record.acquirer != s or record.kind == "cash"` -> `(False)`|survived|no difference: a second guard: the check before the simulation (walk) has the same condition and stops first|
|2124|simulator.py:1344|`record.acquirer != s or record.kind == "cash"` -> `(record.acquirer != s)`|survived|no difference: a second guard: the check before the simulation (walk) has the same condition and stops first|
|2125|simulator.py:1344|`record.acquirer != s or record.kind == "cash"` -> `(record.kind == 'cash')`|survived|no difference: a second guard: the check before the simulation (walk) has the same condition and stops first|
|2131|simulator.py:1353|`mark and data.valued_at_mark(record, s)` -> `(data.valued_at_mark(record, s))`|survived|no difference: at a rebalance a record without an earlier close has already stopped, or is still carried|
|2147|simulator.py:1355|`due <= day` -> `(due < day)`|survived|no difference: shares delivered at an open into a company with its own record on the same interval always stop the run (A9 §10)|
|2159|simulator.py:1485|`record.acquirer` -> `record.security`|survived|no difference: other records effective by the mark have been booked by then; only own reductions are left|
|2161|simulator.py:1485|`record.acquirer == s and data.session(record.effective) <= day` -> `(record.acquirer == s or data.session(record.effective) <= day)`|survived|caught by test_a_split_between_the_mark_and_a_reduction_of_a_dark_name[basket]|
|2164|simulator.py:1485|`record.acquirer == s and data.session(record.effective) <= day` -> `(data.session(record.effective) <= day)`|survived|no difference: other records effective by the mark have been booked by then; only own reductions are left|
|2165|simulator.py:1485|`record.acquirer == s and data.session(record.effective) <= day` -> `(record.acquirer == s)`|survived|caught by test_a_split_between_the_mark_and_a_reduction_of_a_dark_name[basket]|
|2166|simulator.py:1485|`data.session(record.effective) <= day` -> `(data.session(record.effective) < day)`|survived|no difference: differs only for an event on the session of the reduction, and that stops the run|
|2176|simulator.py:1486|`bisect_left(data.m.sessions, record.effective) - 1` -> `(bisect_left(data.m.sessions, record.effective) + 1)`|survived|caught by test_a_dividend_beside_a_reduction_with_no_later_close[benchmark-351-7.0-30.0-350]|
|2179|simulator.py:1486|`record.effective` -> `record.share_date`|survived|caught by test_a_dividend_beside_a_reduction_with_no_later_close[benchmark-351-7.0-30.0-373]|
|2182|simulator.py:1486|`1` -> `0`|survived|no difference: differs only for an event on the session of the reduction, and that stops the run|
|2183|simulator.py:1486|`1` -> `2`|survived|caught by test_a_dividend_beside_a_reduction_with_no_later_close[basket-349-10.0-27.0-373]|

## The lines the fixes wrote: 38 mutants

37 caught (N57 by the check of the date in test_a_record_that_quotes_another_company_s_undated_row_keeps_its_date). N77, `>` to `>=` the final date: no difference, a reduction effective on that date either makes the name trade there, which stops the run, or is an ordinary action.
