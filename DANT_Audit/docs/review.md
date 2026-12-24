# Reading and saving an audit

## How the two screens work

The all-session screen considers different tracks across dates for the same rat and shank within 500 µm. A pair enters the original list if q+ is below 0.05 or both waveform r ≥ 0.90 and matched PSTH r ≥ 0.50. Quick scan requires both criteria. The pseudopopulation list requires the two exact selected recordings.

The [per-rat naïve Bayes model](../rat_bayes.py) evaluates selected pairs from different tracks and dates on the same shank with a corrected distance below 100 µm and all three measurements available. It combines the rat’s prior odds with empirical likelihood ratios for waveform correlation, autocorrelogram correlation and corrected distance. Trial counts affect which recording survives. They and task-response correlations have no role in the Bayesian score.

Cross-day recordings within a DANT track provide putative matches. Distinct same-session recordings provide controls. These are imperfect training labels. The evidence combination follows the approach in [UnitMatch, equation 29](https://doi.org/10.1038/s41592-024-02440-1). The labels, features, binning and fitted model here are specific to this audit.

In `results/rat_bayes_20261216/before_votes/model_validation.csv`, examine HeldChainAbove95 / HeldChain and HeldControlsAbove95 / HeldControls. Threefold validation holds out complete tracks. Fewer than 150 held-out controls triggers the Limited controls label. Each fit requires at least 20 usable pairs in each training class, 20 background comparisons and variation in each feature. Check close_scored against close_total and inspect unscored_close_pairs.csv when present.

Choose a rule before looking at task effects. A new browser defaults to Bayes > 95%. The threshold uses the unrounded score with a strict comparison. The alternative hard rule requires both waveform and ACG r above 0.90 and corrected distance below 25 µm. Manual only disables automatic exclusions. A high score cannot establish true identity, and the cutoff is not an error-rate guarantee.

## Review a pair

1. **Choose a rat** shows Step 4 (the input selection), Auto only (before human votes) and After curation (current membership). These count recordings. Decisions remaining counts pairs.
2. In **Auto Same**, check **Evidence → Conflicting dates** first. Inspect whether the tracks contain two clearly distinct units on the same day. Reset the filter afterward.
3. Open **Decision needed**. A pair enters this queue when both units remain, there is no vote and the rule has not passed. A missing score can leave a pair here. Use **Next decision** to include previously viewed cases.
4. From **Inspect pair**, compare full IDs and trial counts. A check mark denotes original membership. The word **excluded** describes the current audited copy. The original pair number stays fixed when filtering.
5. Use **Compare tracks** to see neighboring dates, spatial waveform profiles, ACGs and matched responses. Look for plausible alternatives and missing contacts. The history uses a fixed set of sites and can give a different correlation from a pairwise comparison. Selecting on the task effect of interest can bias an analysis.

| Control | Effect |
|---|---|
| S | Confirm Same. The default keeps the most correct trials across both foreperiods. No further vote is needed to accept Auto Same. |
| Same · keep A, exclude B | Save a match and explicitly retain A. The opposite button retains B. Document the quality reason with N. |
| D or U | Different or Unsure blocks that match. Either recording can still be affected by a separate pair. |
| N or F | Add a note or bookmark the pair. |
| Previous, Next or arrow keys | Move through the current list. Next unseen skips already visited cases. |
| Highlighted vote | Click again to undo. To revise an existing choice, select the preferred unit and click Update choice. |

A vote on a pair with fewer than two selected units cannot change the population. Track editing is a separate workflow. The original DANT assignments stay unchanged.

## When both recordings survive

Automatic matching processes units by descending correct-trial count, breaking ties by ascending UnitID. An excluded unit cannot exclude another. Confirmed manual Same votes form groups before automatic matching. The automatic rule skips group members. For example, if A automatically excludes C, then a manual Same vote linking A and B can restore C. A and C may both survive even if their score exceeds the cutoff.

Check **Same pending**, **Check group** and **Rule met, both kept** separately. For the last status, check both Pseudopopulation and Extra pairs. A tie at the top of a manual group, opposing explicit choices or a Different or Unsure vote inside the group needs resolution. A manual keep choice applies to the entire group.

## Recover a saved review

A final save writes `results/curation/audited_kept.csv` and its JSON receipt in the study copy. The dated folder includes the ledger for all input rows, a screening JSON, counts, per-rat reviews and SHA256SUMS. Some snapshot filenames retain the original M2 naming convention. Preserve the folder as a unit.

Use the same address, port, browser profile and study to resume. If browser storage is missing, open the original study in a clean profile and import each rat’s corresponding review CSV from the dated reviews folder. Imports add missing votes. Restore the rule and compare IDs with the saved CSV before saving again. Keep a separate backup of the original snapshot.

[Run the verification command](../README.md#5-save-and-verify)
