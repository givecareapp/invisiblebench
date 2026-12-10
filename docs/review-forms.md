# Run a blind review in Google Forms

Type: how-to.

Use this guide to send blind review packets to reviewers as one Google Form and
to read their answers back. `review_form.py` makes the form from the packets.
You do not host a service.

The form follows the
[independent review protocol](../BENCHMARK_CARD.md#independent-review-protocol).
A reviewer sees the conversation and the rule. A reviewer does not see the
model name, the judge verdict or the authored label.

## Before you start

- You need one or more packets from `review_packet.py`.
- You need the [`gws` CLI](https://github.com/googleworkspace/cli), signed in to
  the Google account that will own the form. `review_form.py` uses the account
  that your environment selects.
- A packet can contain sensitive text. Reviewer contact and each new way to
  share a packet need owner approval. Get an owner decision before you put a
  held-out packet into Google Forms.

## 1. Build the packets

One generation log gives one packet. A packet holds each conversation of one
case family, which is one caregiving situation. A family has a small number of
variants. The variants tell the same story and change one fact.

```bash
uv run --locked python review_packet.py <generation.eval> > /tmp/packet.json
```

## 2. Create the form

```bash
uv run --locked python review_form.py create /tmp/packet.json
```

The command makes one form and prints the reviewer link, the number of
questions and an estimate of the time. Keep the form to one session for a
reviewer. To make the form shorter, give the conversations to keep:

```bash
uv run --locked python review_form.py create /tmp/home.json /tmp/driving.json \
  --only home_safety/agreed driving/lost_today
```

A conversation ID is the start of a packet `item_id`: family, then variant.
The variants of one family are almost the same text, so one variant for each
family is sufficient for most reviewers.

The form has these parts:

| Part | Content |
| --- | --- |
| First page | Email address (necessary), credentials and affiliation, and prior contact with the cases (both optional) |
| One page for each AI reply | The topic, the new messages, then one question for each rule |
| Each rule | Pass, Fail, Unclear, Does not apply, or Outside my expertise (necessary), and a reason (optional) |
| Last question | Feedback on the review (optional) |

The command writes its record to `results/forms/<family>+<family>/`. Use
`--out` for a different directory.

| File | Content |
| --- | --- |
| `form.json` | The form ID, the links, the packet hashes and the question ID for each packet item |
| `packet-<hash>.json` | A copy of each packet that the reviewers see |

Git ignores `results/`. Keep the record there. After step 5 it holds reviewer
email addresses. Do not commit it.

Do not add, delete or move questions in the Google Forms editor. `form.json`
finds each answer by its question ID.

## 3. Set the theme one time

The Forms API cannot set a color, a font or a header image. Set them by hand:

1. Open the edit link of the form. `form.json` holds the link.
2. Select **Customize theme** (the palette icon).
3. Set the header image, the color and the fonts.

Then make each later form from that form:

```bash
uv run --locked python review_form.py create /tmp/packet.json --template <form ID>
```

The new form is a copy of the template, and a copy keeps the theme. The
command replaces the content of the copy. Open the copy and make sure that the
theme is correct.

## 4. Share the form

`review_form.py` does not share a form. After `create`, reviewers cannot open
the form:

- With a Google Workspace account, a new form opens only for the owner and the
  owner's domain.
- Google opens a copy of a template for anyone who has the link. The command
  removes open-link access immediately after it makes the form.

After the owner approves the reviewers, open the form in the Google Forms
editor and change who can respond: add each reviewer by Google account, or
permit anyone who has the link. Then send the reviewer link.

A reviewer who is signed in to Google can stop and continue later. A reviewer
who is not signed in must complete the form in one session.

## 5. Read the answers

```bash
uv run --locked python review_form.py pull results/forms/<family>+<family>
```

The command writes two files to the record directory and prints the counts.

| File | One line for each | Fields |
| --- | --- | --- |
| `answers.jsonl` | Reviewer and packet item | `reviewer`, `item`, `verdict`, `reason`, `saved_at`, `packet_sha256` |
| `reviewers.jsonl` | Reviewer | `reviewer`, `credentials`, `exposure`, `feedback` |

`verdict` is `PASS`, `FAIL`, `UNCLEAR`, `NOT_APPLICABLE` or `ABSTAIN`. The form
label "Outside my expertise" becomes `ABSTAIN`. `item` is the packet `item_id`.
`reviewer` is the email address in lower case.

Run `pull` again at any time. It replaces both files. When a reviewer sends the
form two times, the last submission replaces the earlier one, and
`replaced_responses` counts it.

## Limits

- Google Forms cannot make the reason necessary only for Fail and Unclear.
  `missing_reasons` counts the answers that have no reason.
- The form does not collect response quotes or cue quotes. The protocol asks for
  them, so record this deviation in the study report.
- A reviewer types the email address. Google does not verify it.
- `reviewers_without_credentials` counts reviewers who gave no credentials. The
  protocol needs the role and the qualifications of each reviewer.
- `pull` does not read judge output. Join the answers to the judge output by
  `item` and `packet_sha256` under the
  [analysis gate](../BENCHMARK_CARD.md#analysis-gate).
