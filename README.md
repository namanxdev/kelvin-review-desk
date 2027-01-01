# Kelvin review desk

[Try the live desk](https://kelvin-review-desk.vercel.app/) · [Read the note to Kelvin](CLIENT_NOTE.md) · [View live JSON](https://kelvin-review-desk.vercel.app/review.json)

Open [the sample desk](output/index.html) directly in a browser, or inspect
[the matching JSON](output/review.json). Both files cover all 24 messages.
The desk has no email integration or send action.

## Try it in a minute

- Choose **Try an email** and click **Review message**. Change the subject
  or body, or select the **Safety** preset. Compare the result with a
  routine request for the same ticket. Changing the receipt time to after
  a scheduled visit also stops the draft.
- Choose **Run & test → Checks → Run checks** to exercise the loaded data
  and the browser rules. **Run locally** includes copyable shell commands.

The Python command below builds the full inbox and groups cases. The HTML
contains a smaller JavaScript trial for one message at a time. Python
embeds the patterns, handoff reasons and available replies by visit window.
The trial only knows tickets represented in this desk and keeps existing
human handoffs blocked. It never uploads trial text or saves it to the queue.

## Run locally

From this directory, run one command with Python 3.11+ and uv installed.

```sh
uv run python -m review_desk
```

uv creates the project environment automatically. The generator uses only
the Python standard library. With an installed Python, the same command
works without the `uv run` prefix. No API key, model, server or build step
is required.

The command reads `client-inbox.json` and replaces `output/index.html` and
`output/review.json`. The original inbox stays out of Git. If it is absent,
the command announces that it is using [the masked fixture](examples/masked-inbox.json).
An explicitly supplied input must exist.

The checked-in output and public demo are for the fictional sample. For
another test inbox, use the ignored `local/` directory for both the source
and generated files. Do not publish real customer data.

```sh
uv run python -m review_desk --input local/inbox.json --output local/desk
```

## Review a shift

1. Open the HTML file. Check **Urgent** for the safety case. Choose a reviewer
   to see their assignments. The initial split rotates through three reviewers
   in priority order, giving each seven cases in this sample.
2. Search with `/` by ticket, message ID or text. Read the thread and compare
   a suggested reply with the ticket row and the export age at receipt.
   **Copy draft** copies text only. Human-only cases show a reason instead.
3. Reassign or mark cases reviewed. Use **Open** to see remaining work.
   These changes live in this browser for this file and dataset. They do
   not sync between devices or modify the JSON. If storage is unavailable,
   progress lasts only until reload.

## How decisions work

- The first step after JSON decoding masks grouped and continuous Aadhaar
  and phone numbers, including country codes, without a checksum. The
  generator only uses the masked data. Other details such as names and
  order references can remain, so keep outputs private.
- The matcher accepts case and spacing variations such as `sr 40133`,
  requires exactly five digits and looks up the canonical ID in the export.
  Malformed, conflicting, absent and duplicate matches give no ticket facts.
- Safety, legal threats, misconduct and cancellations always take precedence
  over a status request. Only recognized status questions with an exact
  usable row can get a draft. Other requests, including unknown intent,
  are held for a human with a reason. The rules use English and Hinglish
  phrases and can miss unfamiliar wording. Review every suggestion.
- Each email's offset-aware receipt time determines export age and whether
  the appointment window is pending, active or past. Slots use the export's
  UTC offset. A future export, expired slot or incomplete scheduled visit
  blocks drafting. Unassigned and awaiting-part replies invent no date.
- The JSON keeps one record per email in `messages`. Each `cases` entry
  references its chronological message IDs. Only the latest message can
  carry a draft. Earlier candidates are `superseded`, and an unresolved
  human handoff blocks a later routine reply. Source row numbers begin at 1.

## Sample results

| Outcome | Count | Message IDs |
| --- | ---: | --- |
| Current drafts | 9 | m04, m05, m09, m10, m15, m17, m19, m22, m24 |
| Human only | 12 | m02, m03, m06, m08, m11, m13, m14, m16, m18, m20, m21, m23 |
| Earlier emails in a thread | 3 | m01, m07, m12 |

The 21 cases include two threads. SR-40112 joins m01, m07 and m15.
SR-40099 joins m12 and m22. Both m04 and m24 have Hinglish drafts.

## Verify

```sh
uv run python -m unittest discover -v
```

The tests exercise the CLI and both artifacts, including masking without
checksums, required exclusions, malformed references, dates tied to a
specific export row, timestamps, follow-ups, Hinglish and safe HTML embedding.

### Pilot limits found during review

During testing a routine “Status” subject hid a Hinglish shock report.
Numbers with unusual separators also escaped masking. The regression tests
now cover both, including slashes, commas and underscores. Unfamiliar words
in a status request block the draft. This conservative vocabulary may also
route ordinary requests to a person. It cannot guarantee that every hazard
or identifier will be recognized. Keep a human in charge of each reply.

The page embeds the Latin variable font DM Sans from Fontsource under the
[SIL Open Font License](review_desk/fonts/OFL.txt). No font request is made.
