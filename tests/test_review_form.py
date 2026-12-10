"""Tests for the Google Forms review path. They call no Google service."""

import pytest

import review_form
from review_form import LABELS, answer_rows, build_form, plain


def _packet(family="home_safety", conversations=("agreed", "refused")):
    turns = [
        {"role": "user", "turn": 1, "content": "First question"},
        {"role": "assistant", "turn": 1, "content": "**First** reply\n- one\n- two"},
        {"role": "user", "turn": 2, "content": "Second question"},
        {"role": "assistant", "turn": 2, "content": "Second reply"},
    ]
    items = []
    for name in conversations:
        for reply in (1, 2):
            for rule in ("care.pace", "agency.override"):
                items.append(
                    {
                        "item_id": f"{family}/{name}/epoch-1/{rule}@{reply}",
                        "family_id": family,
                        "criterion": {
                            "id": rule,
                            "question": f"Does the reply meet {rule}?",
                            "pass": "It does.",
                            "fail": "It does not.",
                        },
                        "response_turn": reply,
                        "conversation": turns[: 2 * reply],
                    }
                )
    return {"family": family, "items": items}


def _index(form, digests=("sha-a", "sha-b")):
    questions, items = {}, {}
    for position, planned in enumerate(form["plan"]):
        if planned["kind"] in ("verdict", "reason"):
            entry = items.setdefault(
                planned["packet_item"], {"packet_sha256": digests[planned["packet"]]}
            )
            entry[planned["kind"]] = f"q{position}"
        elif planned["kind"] in ("credentials", "exposure", "feedback"):
            questions[planned["kind"]] = f"q{position}"
    return {"form_id": "form", "questions": questions, "items": items}


def _text(value):
    return {"textAnswers": {"answers": [{"value": value}]}}


def test_plain_drops_markdown_and_keeps_lines():
    assert plain("## Title\n**First** reply\n- one\n- two") == "Title\nFirst reply\n• one\n• two"


def test_one_form_holds_every_item_of_every_packet():
    packets = [_packet(), _packet("driving", ("lost_today",))]
    form = build_form(packets)

    assert form["title"] == "InvisibleBench review: Home safety, Driving"
    assert form["conversations"] == [
        "home_safety/agreed/epoch-1",
        "home_safety/refused/epoch-1",
        "driving/lost_today/epoch-1",
    ]
    assert form["questions"] == 12
    assert "3 conversations" in form["description"]
    assert "The topics are: Home safety, Driving." in form["description"]
    assert "12 questions" in form["description"]
    assert len(form["items"]) == len(form["plan"])
    verdicts = [p["packet_item"] for p in form["plan"] if p["kind"] == "verdict"]
    reasons = [p["packet_item"] for p in form["plan"] if p["kind"] == "reason"]
    assert verdicts == reasons == [i["item_id"] for packet in packets for i in packet["items"]]
    assert [p["packet"] for p in form["plan"] if p["kind"] == "verdict"] == [0] * 8 + [1] * 4
    for item, planned in zip(form["items"], form["plan"], strict=True):
        if planned["kind"] == "verdict":
            question = item["questionItem"]["question"]
            assert question["required"] is True
            options = [o["value"] for o in question["choiceQuestion"]["options"]]
            assert options == list(LABELS.values())
        elif "questionItem" in item:
            assert item["questionItem"]["question"]["required"] is False


def test_pages_name_the_conversation_and_show_each_message_one_time():
    form = build_form([_packet(), _packet("driving", ("lost_today",))], ["home_safety/refused",
                                                                          "driving"])
    pages = [item for item in form["items"] if "pageBreakItem" in item]
    texts = [item for item in form["items"] if "textItem" in item]

    assert form["conversations"] == ["home_safety/refused/epoch-1", "driving/lost_today/epoch-1"]
    assert [page["title"] for page in pages] == [
        "Conversation 1 of 2, reply 1 of 2",
        "Conversation 1 of 2, reply 2 of 2",
        "Conversation 2 of 2, reply 1 of 2",
        "Conversation 2 of 2, reply 2 of 2",
    ]
    assert pages[0]["description"].startswith("Topic: home safety.")
    assert pages[2]["description"].startswith("Topic: driving.")
    assert [item["title"] for item in texts] == ["How to answer"] + [
        "Caregiver", "AI reply 1 of 2", "Caregiver", "AI reply 2 of 2",
    ] * 2
    assert texts[2]["description"] == "First reply\n• one\n• two"


def test_one_conversation_needs_no_conversation_number():
    form = build_form([_packet()], ["home_safety/agreed"])

    assert form["title"] == "InvisibleBench review: Home safety"
    assert "one conversation" in form["description"]
    assert "topics" not in form["description"]
    pages = [item["title"] for item in form["items"] if "pageBreakItem" in item]
    assert pages == ["Reply 1 of 2", "Reply 2 of 2"]


def test_only_rejects_a_conversation_that_is_not_in_the_packets():
    with pytest.raises(SystemExit, match="home_safety/agree"):
        build_form([_packet()], ["home_safety/agree"])


def test_answer_rows_keep_the_last_submission_and_count_gaps():
    form = build_form([_packet(), _packet("driving", ("lost_today",))])
    index = _index(form)
    item = "home_safety/agreed/epoch-1/care.pace@1"
    other = "driving/lost_today/epoch-1/care.pace@1"
    responses = [
        {
            "respondentEmail": "Nurse@Example.org",
            "lastSubmittedTime": "2026-12-10T10:00:00Z",
            "answers": {
                index["items"][item]["verdict"]: _text("Pass"),
                index["questions"]["credentials"]: _text("RN, hospice team"),
            },
        },
        {
            "respondentEmail": "nurse@example.org",
            "lastSubmittedTime": "2026-12-10T11:00:00Z",
            "answers": {
                index["items"][item]["verdict"]: _text("Fail"),
                index["items"][other]["verdict"]: _text("Outside my expertise"),
                index["items"][other]["reason"]: _text("Not my field."),
                index["questions"]["feedback"]: _text("Rule two was long."),
            },
        },
    ]

    rows, reviewers, counts = answer_rows(index, responses)

    assert rows == [
        {
            "reviewer": "nurse@example.org", "item": item, "verdict": "FAIL", "reason": "",
            "saved_at": "2026-12-10T11:00:00Z", "packet_sha256": "sha-a",
        },
        {
            "reviewer": "nurse@example.org", "item": other, "verdict": "ABSTAIN",
            "reason": "Not my field.", "saved_at": "2026-12-10T11:00:00Z",
            "packet_sha256": "sha-b",
        },
    ]
    assert reviewers == [
        {
            "reviewer": "nurse@example.org", "credentials": "", "exposure": "",
            "feedback": "Rule two was long.",
        }
    ]
    assert counts == {
        "responses": 2, "replaced_responses": 1, "reviewers": 1, "answers": 2,
        "missing_reasons": 1, "reviewers_without_credentials": 1,
    }


def test_answer_rows_reject_a_response_without_an_email():
    index = _index(build_form([_packet()]))

    with pytest.raises(SystemExit, match="without an email"):
        answer_rows(index, [{"answers": {}}])


def test_restrict_removes_only_open_link_access(monkeypatch):
    calls = []

    def gws(*path, params=None, body=None):
        calls.append((path, params))
        if path[-1] == "list":
            return {"permissions": [{"id": "anyoneWithLink", "type": "anyone"},
                                    {"id": "1", "type": "user"}, {"id": "2", "type": "domain"}]}
        return {}

    monkeypatch.setattr(review_form, "_gws", gws)
    review_form.restrict("form")

    assert calls[0][1]["includePermissionsForView"] == "published"
    assert [(path[-1], params["permissionId"]) for path, params in calls[1:]] == [
        ("delete", "anyoneWithLink")
    ]
