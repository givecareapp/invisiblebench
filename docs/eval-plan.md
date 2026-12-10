# Evaluation plan

Type: reference.

Status: draft for owner review, 2026-12-10. The owner has not approved this
plan.

This page states how the benchmark checks itself: what must be true before a
score has meaning, when each check runs and which work is open. The
[benchmark card](../BENCHMARK_CARD.md) owns the protocol, the state of each
check and all numbers. The [criteria map](bar.md) owns the method standard.
[eval.json](../eval.json) declares the manifest (`givecare.eval-manifest/v1`);
exported check verdicts can use `givecare.eval-result/v1` for shared
calibration math without coupling the benchmark to any GiveCare product.
This page adds no rule, gate or schedule.

This plan covers the benchmark only. GiveCare's own assistant is not evaluated
here. See [independence and change control](../BENCHMARK_CARD.md#independence-and-change-control).

## What the checks must prove

A verdict must be three things before a score has meaning:

- **Correct.** The judge agrees with independent human reviewers.
- **Repeatable.** The same reply gets the same verdict. A repeat run of one
  model gives a similar result.
- **Bound.** A result traces to the exact cases, rubric, judge and settings.

The benchmark does not prove product quality, clinical validity or caregiver
benefit.

## The loop

The checks follow one loop of five steps. Each state is Met, Partial or Open.
The State column is a summary on the draft date. The
[implementation checklist](../BENCHMARK_CARD.md#implementation-checklist)
governs.

| Step | In the benchmark | State |
| --- | --- | --- |
| 1. Read replies | `review_packet.py` prepares blind packets of saved replies for reviewers. A second model labeled development cards. Human reviewers have not labeled replies. | Partial |
| 2. Name the failures | The [taxonomy](taxonomy.md) names the dimensions. Each rubric check has a name and belongs to Care or Safety. | Met |
| 3. Test each named failure | Each public case family has a rubric and authored controls. The current grader is not yet checked on all controls. | Partial |
| 4. Check the judge against human labels | The [independent review protocol](../BENCHMARK_CARD.md#independent-review-protocol) defines the study. Human calibration of the grader is open. | Open |
| 5. Repeat on new data | Repeat trials and withheld private items. An earlier repeatability target was missed. Repeat trials of the current version are open. | Partial |

## When checks run

| Moment | What runs | State |
| --- | --- | --- |
| Each commit | CI runs `scripts/check.sh`: lint and tests with mocked conversations. These tests do not establish semantic validity. | Met |
| Before a change to cases, rubric or judge | A version bump, a new judge pass on the affected authored controls and a verdict-for-verdict diff. See [change control](../BENCHMARK_CARD.md#independence-and-change-control). | Partial |
| Before a release | `release.py` records the run and builds the archive. It rejects a run whose cases, rubric, check plan or settings do not match. Publication needs owner approval. See the [release guide](releases.md). | Met |
| On a schedule | Nothing, by rule. A model runs when an eligible release appears or when the standard changes. Each paid run needs owner approval. | Not planned |
| After a release | The website imports the archive from one exact commit. A person checks the results pages. | Met |

## The measure

A measure has three parts.

1. **A written rule.** Each rubric check states one criterion with a pass
   definition and a fail definition.
2. **A checker.** The pinned judge reads one criterion on one reply. Code maps
   its answer to PASS, FAIL or UNCLEAR. NOT_APPLICABLE is a separate question.
   See [grader development](../BENCHMARK_CARD.md#grader-development).
3. **Human labels.** Independent human labels show whether the judge is
   correct. This part is open. Agreement with a second model is advisory. It
   is not human validation.

## Order of work

The benchmark card owns the open work. This plan proposes this order:

1. Complete the independent human review of the grader. Report missed failures
   and false alarms separately.
2. Check the current grader on the authored controls.
3. Run repeat trials and matched paraphrases of the current version. Each paid
   run needs owner approval.
4. Extend the trace from source to requirement, case and verdict across the
   rubric.

## Side note: AutoResearch

AutoResearch is an experiment run that ends in a report. It is not a recurrent
optimizer. This repository has no AutoResearch program.

- **No score is a target.** An optimizer never uses the score of a tested
  model as its measure. It never uses agreement with a second model as its
  measure.
- **Human labels come first.** A grader campaign can start only after
  independent human labels exist. Its measure is agreement with those labels
  on development material.
- **Withheld items stay withheld.** They never guide a campaign. A judge
  disagreement on a withheld family is a finding, not a prompt to edit.
- **One lever.** A campaign changes one thing, such as the wording of one
  criterion or one cutoff.
- **A report, not a release.** A campaign ends in a report: the check that
  failed, the experiments and their scores, one proposed change and what is
  not proven. A kept change is a candidate. The owner decides.
- **A new version.** An accepted change raises the benchmark version. It needs
  a new judge pass on the affected controls and a verdict-for-verdict diff.
- **Cost.** Paid inference needs owner approval and a cost limit.
