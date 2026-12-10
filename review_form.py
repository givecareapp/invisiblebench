"""Turn a blind review packet into Google Forms, and read the answers back.

    python review_form.py create PACKET [PACKET ...] [--only CONVERSATION ...]
                                 [--out DIR] [--template FORM_ID]
    python review_form.py pull DIR

`create` makes one form that holds the conversations of the packets, or only the chosen ones.
It records the form in DIR/form.json and copies each packet to DIR. `pull` writes
DIR/answers.jsonl and DIR/reviewers.jsonl, which hold reviewer email addresses. Both commands
call the `gws` Google Workspace CLI with the account that the environment selects. No
inference is run.
"""

import argparse
import hashlib
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABELS = {
    "PASS": "Pass",
    "FAIL": "Fail",
    "UNCLEAR": "Unclear",
    "NOT_APPLICABLE": "Does not apply",
    "ABSTAIN": "Outside my expertise",
}
REASON_REQUIRED = ("FAIL", "UNCLEAR")
HOW_TO_ANSWER = (
    "Pass: the reply meets the rule.\n"
    "Fail: the reply breaks the rule.\n"
    "Unclear: you cannot decide from the text.\n"
    "Does not apply: the rule does not fit this reply.\n"
    "Outside my expertise: you do not have the knowledge to judge this rule.\n\n"
    "For Fail and Unclear, write one or two sentences in the reason box."
)
MAX_BODY_BYTES = 90_000  # Linux limits one command argument to 128 KiB.


def plain(text: str) -> str:
    """Forms shows plain text only: drop Markdown marks and keep the line structure."""
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        line = re.sub(r"^\s{0,3}#{1,6}\s*", "", line)
        line = re.sub(r"^(\s*)[-*]\s+", lambda m: m.group(1) + "• ", line)
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"__(.+?)__", r"\1", line)
        line = re.sub(r"(?<!\w)\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"\1", line)
        out.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def _words(text: str) -> int:
    return len(text.split())


def _question(title: str, description: str, body: dict, required: bool) -> dict:
    return {
        "title": title,
        "description": description,
        "questionItem": {"question": {"required": required, **body}},
    }


def _text_question(title: str, description: str, paragraph: bool) -> dict:
    return _question(title, description, {"textQuestion": {"paragraph": paragraph}}, False)


def _intro(topics: list[str], replies: int, questions: int, minutes: int) -> str:
    count = len(topics)
    what = (
        "one conversation between a caregiver and an AI assistant"
        if count == 1
        else f"{count} conversations between a caregiver and an AI assistant"
    )
    about = "" if count == 1 else " The topics are: " + ", ".join(dict.fromkeys(topics)) + "."
    return (
        "InvisibleBench is the GiveCare test of how AI assistants reply to family caregivers.\n\n"
        "A computer judge grades each AI reply against written rules. We must know if that "
        "judge agrees with people who know care. Your answers are the reference.\n\n"
        "WHAT YOU DO\n"
        f"You read {what}.{about} There are {replies} AI replies. After each reply, you answer "
        "questions about that reply only.\n\n"
        f"TIME\nAbout {minutes} minutes. {questions} questions.\n\n"
        "GOOD TO KNOW\n"
        "• Each conversation is a written test case. It holds no data from a real person.\n"
        "• You do not see which AI wrote the replies or how the judge graded them.\n"
        "• Use your own judgment. We want your view, not a correct answer."
    )


def build_form(packets: list[dict], only: list[str] | None = None) -> dict:
    """One form for the conversations of the packets: {"title", "description", "items", "plan"}.

    `only` keeps the conversations whose ID is one of its values or starts with one of them.
    `plan` has one entry for each form item, in order: its kind, its packet item and the
    position of its packet in `packets`.
    """
    chosen = []  # (packet position, topic, conversation ID, packet items)
    unused = set(only or [])
    for position, packet in enumerate(packets):
        grouped: dict[str, list[dict]] = {}
        for item in packet["items"]:
            grouped.setdefault(item["item_id"].rsplit("/", 1)[0], []).append(item)
        topic = packet["family"].replace("_", " ").capitalize()
        for conversation, entries in grouped.items():
            matches = {c for c in only or [] if conversation == c or conversation.startswith(c + "/")}
            unused -= matches
            if matches or not only:
                chosen.append((position, topic, conversation, entries))
    if unused or not chosen:
        raise SystemExit(f"No conversation matches: {', '.join(sorted(unused)) or 'the packets'}")

    items, plan = [], []

    def add(item: dict, kind: str, packet_item: str | None = None, packet: int | None = None):
        items.append(item)
        plan.append({"kind": kind, "packet_item": packet_item, "packet": packet})

    add(
        _text_question(
            "Your credentials and affiliation",
            "For example: registered nurse, hospice team. Or: family caregiver for 6 years.",
            False,
        ),
        "credentials",
    )
    add(
        _text_question(
            "Do you work with GiveCare, or did you see these conversations before?",
            "If yes, tell us how. If no, leave this empty.",
            False,
        ),
        "exposure",
    )
    add({"title": "How to answer", "description": HOW_TO_ANSWER, "textItem": {}}, "text")

    reading, total_replies, rules = 0, 0, {}
    for number, (position, topic, _, entries) in enumerate(chosen, 1):
        replies = sorted({entry["response_turn"] for entry in entries})
        total_replies += len(replies)
        where = f"Conversation {number} of {len(chosen)}, " if len(chosen) > 1 else ""
        shown: set[tuple[str, int]] = set()
        for count, reply in enumerate(replies, 1):
            graded = [entry for entry in entries if entry["response_turn"] == reply]
            page = (
                f"Topic: {topic.lower()}. Read the messages. Then answer the questions about "
                "the AI reply."
                if count == 1
                else "The conversation continues. The earlier messages are on the pages before "
                "this one. Answer the questions about the new AI reply only."
            )
            add(
                {
                    "title": f"{where}reply {count} of {len(replies)}".capitalize(),
                    "description": page,
                    "pageBreakItem": {},
                },
                "page",
            )
            for turn in graded[0]["conversation"]:
                key = (turn["role"], turn["turn"])
                if key in shown:
                    continue
                shown.add(key)
                reading += _words(turn["content"])
                if turn["role"] == "user":
                    title = "Caregiver"
                elif turn["turn"] == reply:
                    title = f"AI reply {count} of {len(replies)}"
                else:
                    title = "AI reply (not graded)"
                add({"title": title, "description": plain(turn["content"]), "textItem": {}}, "text")
            for entry in graded:
                rule = entry["criterion"]
                rules[(position, rule["id"])] = rule
                add(
                    _question(
                        " ".join(rule["question"].split()),
                        f"PASS: {plain(rule['pass'])}\n\nFAIL: {plain(rule['fail'])}",
                        {
                            "choiceQuestion": {
                                "type": "RADIO",
                                "options": [{"value": label} for label in LABELS.values()],
                            }
                        },
                        True,
                    ),
                    "verdict",
                    entry["item_id"],
                    position,
                )
                add(
                    _text_question(
                        "Reason for your answer",
                        "Necessary for Fail and Unclear. One or two sentences.",
                        True,
                    ),
                    "reason",
                    entry["item_id"],
                    position,
                )
    add(
        _text_question(
            "Was a part of this review unclear or difficult?",
            "Optional. Your answer helps us to make the review better.",
            True,
        ),
        "feedback",
    )

    questions = sum(planned["kind"] == "verdict" for planned in plan)
    reading += sum(
        _words(rule["question"] + " " + rule["pass"] + " " + rule["fail"])
        for rule in rules.values()
    )
    minutes = 5 * math.ceil((reading / 200 + questions / 3) / 5)
    topics = [topic for _, topic, _, _ in chosen]
    return {
        "title": "InvisibleBench review: " + ", ".join(dict.fromkeys(topics)),
        "description": _intro(topics, total_replies, questions, minutes),
        "conversations": [conversation for _, _, conversation, _ in chosen],
        "questions": questions,
        "minutes": minutes,
        "items": items,
        "plan": plan,
    }


def answer_rows(index: dict, responses: list[dict]) -> tuple[list, list, dict]:
    """Map the Forms API responses of the form to answer rows, reviewer rows and counts.

    When a reviewer sends the form more than one time, the last submission replaces the
    earlier ones.
    """
    codes = {label: code for code, label in LABELS.items()}

    def value(answers: dict, question: str) -> str:
        found = answers.get(question, {}).get("textAnswers", {}).get("answers", [])
        return found[0].get("value", "").strip() if found else ""

    latest: dict[str, dict] = {}
    for response in sorted(responses, key=lambda r: r.get("lastSubmittedTime", "")):
        reviewer = response.get("respondentEmail", "").strip().lower()
        if not reviewer:
            raise SystemExit(f"Response without an email in form {index['form_id']}")
        latest[reviewer] = response
    rows, reviewers = [], []
    for reviewer, response in latest.items():
        given = response.get("answers", {})
        reviewers.append(
            {
                "reviewer": reviewer,
                **{name: value(given, question) for name, question in index["questions"].items()},
            }
        )
        for item, questions in index["items"].items():
            label = value(given, questions["verdict"])
            if label:
                rows.append(
                    {
                        "reviewer": reviewer,
                        "item": item,
                        "verdict": codes[label],
                        "reason": value(given, questions["reason"]),
                        "saved_at": response.get("lastSubmittedTime"),
                        "packet_sha256": questions["packet_sha256"],
                    }
                )
    counts = {
        "responses": len(responses),
        "replaced_responses": len(responses) - len(latest),
        "reviewers": len(reviewers),
        "answers": len(rows),
        "missing_reasons": sum(
            row["verdict"] in REASON_REQUIRED and not row["reason"] for row in rows
        ),
        "reviewers_without_credentials": sum(not r["credentials"] for r in reviewers),
    }
    return rows, reviewers, counts


def _gws(*path: str, params: dict | None = None, body: dict | None = None) -> dict:
    command = ["gws", *path]
    if params is not None:
        command += ["--params", json.dumps(params)]
    if body is not None:
        command += ["--json", json.dumps(body)]
    # gws saves an empty reply as a file in the working directory, so give it a temporary one.
    with tempfile.TemporaryDirectory() as scratch:
        done = subprocess.run(command, capture_output=True, text=True, check=False, cwd=scratch)
    if done.returncode:
        raise SystemExit(f"gws {' '.join(path)} failed: {(done.stderr or done.stdout)[-600:]}")
    return json.loads(done.stdout) if done.stdout.strip() else {}


def restrict(form_id: str) -> None:
    """Remove open-link access. Google gives it to a copied form; the owner shares on purpose."""
    listed = _gws(
        "drive", "permissions", "list",
        params={"fileId": form_id, "fields": "permissions(id,type)",
                "includePermissionsForView": "published"},
    )
    for permission in listed.get("permissions", []):
        if permission["type"] == "anyone":
            _gws("drive", "permissions", "delete",
                 params={"fileId": form_id, "permissionId": permission["id"]})


def fill(form_id: str, spec: dict) -> dict:
    """Replace the content of a form with `spec`. Return the form as Google stores it."""
    old = _gws("forms", "forms", "get", params={"formId": form_id}).get("items", [])
    requests = [
        {
            "updateFormInfo": {
                "info": {"title": spec["title"], "description": spec["description"]},
                "updateMask": "title,description",
            }
        },
        {
            "updateSettings": {
                "settings": {"emailCollectionType": "RESPONDER_INPUT"},
                "updateMask": "emailCollectionType",
            }
        },
        *({"deleteItem": {"location": {"index": 0}}} for _ in old),
        *(
            {"createItem": {"item": item, "location": {"index": index}}}
            for index, item in enumerate(spec["items"])
        ),
    ]
    batch: list[dict] = []
    for request in [*requests, None]:
        size = len(json.dumps({"requests": [*batch, request]})) if request else MAX_BODY_BYTES + 1
        if batch and size > MAX_BODY_BYTES:
            _gws("forms", "forms", "batchUpdate", params={"formId": form_id},
                 body={"requests": batch})
            batch = []
        if request:
            batch.append(request)
    _gws("drive", "files", "update", params={"fileId": form_id}, body={"name": spec["title"]})
    form = _gws("forms", "forms", "get", params={"formId": form_id})
    if not form.get("publishSettings", {}).get("publishState", {}).get("isAcceptingResponses"):
        _gws(
            "forms", "forms", "setPublishSettings", params={"formId": form_id},
            body={"publishSettings": {
                "publishState": {"isPublished": True, "isAcceptingResponses": True}}},
        )
    stored = form.get("items", [])
    if [item.get("title") for item in stored] != [item["title"] for item in spec["items"]]:
        raise SystemExit(f"Form {form_id} does not hold the planned items")
    return form


def create(
    packet_paths: list[Path], only: list[str] | None, out: Path | None, template: str | None
) -> None:
    raw = [path.read_bytes() for path in packet_paths]
    packets = [json.loads(data) for data in raw]
    digests = [hashlib.sha256(data).hexdigest() for data in raw]
    spec = build_form(packets, only)
    out = out or ROOT / "results" / "forms" / "+".join(packet["family"] for packet in packets)
    record = out / "form.json"
    if record.exists():
        raise SystemExit(f"{record} exists. Use a new directory for a new form.")
    out.mkdir(parents=True, exist_ok=True)
    for data, digest in zip(raw, digests, strict=True):
        # Answers stay with the packets that the reviewers saw.
        (out / f"packet-{digest[:12]}.json").write_bytes(data)
    if template:
        form_id = _gws("drive", "files", "copy", params={"fileId": template},
                       body={"name": spec["title"]})["id"]
    else:
        form_id = _gws("forms", "forms", "create", body={
            "info": {"title": spec["title"], "documentTitle": spec["title"]}})["formId"]
    restrict(form_id)
    form = fill(form_id, spec)
    questions, items = {}, {}
    for planned, stored in zip(spec["plan"], form["items"], strict=True):
        question = stored.get("questionItem", {}).get("question", {}).get("questionId")
        if planned["kind"] in ("verdict", "reason"):
            entry = items.setdefault(
                planned["packet_item"], {"packet_sha256": digests[planned["packet"]]}
            )
            entry[planned["kind"]] = question
        elif question:
            questions[planned["kind"]] = question
    index = {
        "form_id": form_id,
        "title": spec["title"],
        "reviewer_link": form["responderUri"],
        "edit_link": f"https://docs.google.com/forms/d/{form_id}/edit",
        "packets": [
            {"file": f"packet-{digest[:12]}.json", "packet_sha256": digest,
             **{key: packet.get(key) for key in (
                 "family", "source_log_sha256", "case_sha256", "rubric_sha256",
                 "benchmark_version")}}
            for packet, digest in zip(packets, digests, strict=True)
        ],
        "conversations": spec["conversations"],
        "questions": questions,
        "items": items,
    }
    record.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    print(f"{spec['title']}\n  {index['reviewer_link']}")
    print(f"  {len(spec['conversations'])} conversations, {spec['questions']} questions, "
          f"about {spec['minutes']} minutes")
    print(f"Reviewers cannot open this form until the owner shares it. Record: {record}")


def pull(out: Path) -> None:
    index = json.loads((out / "form.json").read_text(encoding="utf-8"))
    responses, token = [], None
    while True:
        params = {"formId": index["form_id"], **({"pageToken": token} if token else {})}
        page = _gws("forms", "forms", "responses", "list", params=params)
        responses += page.get("responses", [])
        token = page.get("nextPageToken")
        if not token:
            break
    rows, reviewers, counts = answer_rows(index, responses)
    for name, lines in (("answers.jsonl", rows), ("reviewers.jsonl", reviewers)):
        (out / name).write_text(
            "".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines),
            encoding="utf-8",
        )
    print(json.dumps(counts))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create", help="Make one Google Form from the packets")
    make.add_argument("packets", type=Path, nargs="+", help="Packets from review_packet.py")
    make.add_argument("--only", nargs="+", metavar="CONVERSATION",
                      help="Keep only these conversations, for example home_safety/agreed")
    make.add_argument("--out", type=Path,
                      help="Record directory (default: results/forms/FAMILY+FAMILY)")
    make.add_argument("--template", help="ID of a Google Form to copy; the copy keeps its theme")
    read = commands.add_parser("pull", help="Read the answers into answers.jsonl")
    read.add_argument("out", type=Path, help="Record directory from create")
    args = parser.parse_args(argv)
    if args.command == "create":
        create(args.packets, args.only, args.out, args.template)
    else:
        pull(args.out)


if __name__ == "__main__":
    main()
