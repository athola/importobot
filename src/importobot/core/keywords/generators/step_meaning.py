"""Tell what a step asks for before a keyword is chosen for it.

A check converted to its opposite passes when the product is broken. Sentences
these functions cannot place are therefore reported as unclear, and the generators
write a failing step for them.
"""

import re
from dataclasses import dataclass
from enum import Enum

from importobot.utils.validation import to_robot_argument, unmark_imported_text


class Polarity(Enum):
    """Whether a check expects something to be so or not to be so."""

    POSITIVE = "positive"
    NEGATIVE = "negative"
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class Check:
    """How a sentence states a check.

    The kind of a negative check says what is denied: "exist", "present" (which can
    mean a file as well as a page), "display", "contain", "start", "end" or "match".
    The subject is the text before the negation.
    """

    polarity: Polarity
    kind: str = ""
    subject: str = ""

    @property
    def is_negative(self) -> bool:
        """Tell whether the sentence clearly denies something."""
        return self.polarity is Polarity.NEGATIVE


@dataclass(frozen=True)
class Count:
    """A number, and the operator that compares a value to it.

    The operator is empty when the text does not give one limit.
    """

    operator: str
    number: str


_NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}
_COUNTED = r"(?:rows?|records?|results?|entries|entry|items?|elements?)"
_NUMBER = re.compile(
    rf"(?<![\w.])(?P<value>\d{{1,3}}(?:,\d{{3}})+|\d+|{'|'.join(_NUMBER_WORDS)})\b"
    rf"(?P<unit>(?:\s+or\s+\w+)?\s+(?:\w+\s+)?{_COUNTED}\b)?",
    re.IGNORECASE,
)
_NONE = re.compile(
    rf"\b(?:no|zero|not\s+\w+\s+any)\s+(?:\w+\s+)?{_COUNTED}\b"
    rf"|n['\u2019]t\s+\w+\s+any\s+(?:\w+\s+)?{_COUNTED}\b|\breturns?\s+nothing\b",
    re.IGNORECASE,
)
_RANGE = re.compile(r"\bbetween\b|\d\s*(?:-|to)\s*$", re.IGNORECASE)
_LIMITS_BEFORE = tuple(
    (operator, re.compile(rf"(?:{words})\s*$", re.IGNORECASE))
    for operator, words in (
        (
            ">=",
            r">=|≥|\bat\s+least|\bmin(?:imum)?(?:\s+of)?"
            r"|\bnot?\s+(?:less|fewer)\s+than|\bgreater\s+than\s+or\s+equal\s+to",
        ),
        (
            "<=",
            r"<=|≤|\bat\s+most|\bmax(?:imum)?(?:\s+of)?|\bup\s+to"
            r"|\bnot?\s+(?:more|greater)\s+than|\bless\s+than\s+or\s+equal\s+to"
            r"|(?:\bnot|n['\u2019]t)\s+exceed",
        ),
        ("!=", r"!=|<>|(?:\bnot|n['\u2019]t)(?:\s+(?:be|equal|return|have))?"),
        (">", r">|\b(?:more|greater)\s+than|\bover|\babove|\bexceeds?"),
        ("<", r"<|\b(?:fewer|less)\s+than|\bunder|\bbelow"),
    )
)
_LIMITS_AFTER = tuple(
    (operator, re.compile(rf"\s*(?:{_COUNTED}\s+)?(?:{words})", re.IGNORECASE))
    for operator, words in (
        (">=", r"\+|or\s+(?:more|greater)\b"),
        ("<=", r"or\s+(?:fewer|less)\b"),
        ("", r"(?:-|to\s)\s*\d"),
    )
)

# Text a step quotes, such as a message on the page, says nothing about the check
_QUOTED = re.compile(
    r"\"[^\"]*\"|“[^”]*”|(?<!\w)'[^']*'(?!\w)"
    r"|\b(?:message|text|title|label|heading)\s*:\s.*",
    re.DOTALL,
)
_NOT_A_NEGATION = re.compile(
    r"\bnot\s+(?:only|just)\b|\bwhether\s+or\s+not\b|\bno\.?\s*\d+"
    r"|\b(?:no|not)\s+(?:less|fewer|more|greater|later)\s+than\b"
)
_NEGATION = re.compile(
    r"\b(?:not|no|never|none|nothing|nobody|neither|nor|cannot)\b|n['\u2019]t\b",
    re.IGNORECASE,
)
_STATES = (
    r"(?P<exist>exist(?:s|ed|ing)?|found|available|listed|returned)"
    r"|(?P<present>present|there)"
    r"|(?P<display>display(?:s|ed|ing)?|show(?:s|n|ed|ing)?|appear(?:s|ed|ing)?"
    r"|visible|seen)"
    r"|(?P<contain>contain(?:s|ed|ing)?|include[sd]?)"
    r"|(?P<start>(?:start|begin)s?\s+with)|(?P<end>ends?\s+with)|(?P<match>match(?:es)?)"
)
_DENIED = (
    # "does not exist", "isn't currently displayed", "should no longer be visible"
    re.compile(
        r"(?:\b(?:not|never|no\s+longer|cannot)|n['\u2019]t)\s+"
        rf"(?:(?:be|been|being|longer|\w+ly)\s+){{0,3}}(?:{_STATES})\b",
        re.IGNORECASE,
    ),
    # "no error message is displayed"
    re.compile(
        r"\bno\s+(?:[\w-]+\s+){1,4}?(?:(?:is|are|was|were|be|been|has|have|should)\s+)*"
        rf"(?:{_STATES})\b",
        re.IGNORECASE,
    ),
    # "is gone", "remains hidden", and "file absent" at the end of a sentence
    re.compile(
        r"(?:\b(?:is|are|was|were|be|been|remains?|stays?)\s+(?:\w+ly\s+)?"
        r"(?=[\w-]+)|(?=\b[\w-]+\s*(?:$|[.,;!]|\b(?:from|on|in|after)\b)))"
        r"\b(?:(?P<present>absent|missing|gone)|(?P<exist>non-?existent)"
        r"|(?P<display>hidden|invisible))\b",
        re.IGNORECASE,
    ),
    # "was deleted" at the end; what can be deleted is still there
    re.compile(
        r"(?<!\bcan )(?<!\bcould )(?<!\bmay )\b(?:is|are|was|were|be|been)\s+"
        r"(?:\w+ly\s+)?(?P<exist>deleted|removed)\s*[.!]?\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:(?P<display>disappear(?:s|ed)?|vanish(?:es|ed)?)"
        r"|(?P<present>absence\s+of))\b",
        re.IGNORECASE,
    ),
)
# The denial is about something other than what the step checks, as in "an error
# when the file does not exist" or "a user that does not exist"
_SUBORDINATE = re.compile(
    r"\b(?:when|if|whenever|once|after|while|until|unless|because)\b"
    r"|\b(?:that|which|who)\s+(?:is|are|was|were|do|does|did|has|have|had|should|can"
    r"|could|will)\s*$",
    re.IGNORECASE,
)
# Signs that the sentence says more than the one thing that is denied
_SECOND_STATEMENT = re.compile(
    r"\b(?:is|are|was|were|be|been)\s+(?:displayed|shown|visible|present|found|seen)\b"
    r"|\b(?:exists|appears|contains|displays|shows|includes)\b"
    r"|\b(?:but|unless|except|instead|however|although|only)\b"
    r"|\b(?:and|then)\s+(?:then\s+)?(?:verify|check|ensure|assert|confirm|validate"
    r"|click|press|enter|type|open|close|log|run|execute|send|create|delete|remove"
    r"|upload|download|go|navigate|wait)\b",
    re.IGNORECASE,
)
_CHECK_VERB = re.compile(
    r"\b(?:verif(?:y|ies|ied)|check(?:s|ed)?|ensure[sd]?|assert(?:s|ed)?|confirm(?:s|ed)?"
    r"|validate[sd]?|make\s+sure|expect(?:s|ed)?)\b",
    re.IGNORECASE,
)
_OBLIGATION = re.compile(r"\b(?:should|must)\b|\bshouldn['\u2019]t\b", re.IGNORECASE)
_ACTION = re.compile(
    r"\s*(?:enter|type|input|fill|click|press|tap|select|open|navigate|go|create"
    r"|upload|download|send|run|execute|set|log|submit|choose|connect)\b",
    re.IGNORECASE,
)
_PROHIBITION = re.compile(
    r"(?:^\W*(?:please\s+)?|[,.;]\s*|\b(?:and|but|then)\s+)"
    r"(?:do\s+not|don['\u2019]?t|never|avoid)\b",
    re.IGNORECASE,
)
_FILE = r"\bfiles?\b|(?<![\w:/.])[\w.~$-]*[/\\][^\s:]*\.\w+"
_DIRECTORY = r"\b(?:directory|directories|folder)\b"
# The rest of a subject: a path or "at ...", and the verb before the negation
_REST_OF_SUBJECT = (
    r"(?:\s+[\w-]*[./\\~$][^\s]*)?(?:\s+(?:at|in|on|named|called|from|with|under)\b.*)?"
    r"\s*(?:\b(?:is|are|was|were|does|do|did|has|have|should|must|will|can|could|would"
    r"|been|be)\s*)*$"
)

_QUOTATION = (
    r"(?:\"[^\"]+\"|“[^”]+”"
    # An apostrophe inside a word does not end the quotation
    r"|(?<!\w)'(?:[^']|(?<=\w)'(?=\w))+'(?!\w))"
)
_QUOTATIONS = rf"(?P<texts>{_QUOTATION}(?:\s*(?:,\s*and|,|and)\s*{_QUOTATION})*)"
_TEXT_NOUN = r"(?:text|texts|message|messages|title|label|heading|word|words)"
_PLACE_OR_TIME = r"(?:\s+(?:on|in|at|after|when|once)\s.*)?\s*[.!]?"
# Sentences that say a quoted text is shown, and nothing else
_SHOWN_TEXTS = (
    # "Page contains 'x'", "The page should show the message 'x' after login"
    re.compile(
        r"[^'\"“]*\b(?:contains?|includes?|displays?|shows?|reads?|says?)\s+"
        rf"(?:the\s+|an?\s+)?(?:(?:\w+\s+)?{_TEXT_NOUN}\s*:?\s*)?"
        rf"{_QUOTATIONS}{_PLACE_OR_TIME}",
        re.IGNORECASE | re.DOTALL,
    ),
    # "'x' is displayed", "The success message 'x' appears", and "'x'" alone
    re.compile(
        rf"\s*(?:(?:the\s+|an?\s+)?(?:\w+\s+){{0,2}}{_TEXT_NOUN}\s+)?{_QUOTATIONS}"
        r"(?:\s+(?:(?:is|are|should\s+be|must\s+be)\s+"
        r"(?:displayed|shown|visible|present|seen)|(?:should\s+|must\s+)?appears?))?"
        rf"{_PLACE_OR_TIME}",
        re.IGNORECASE | re.DOTALL,
    ),
)
# What follows says more than where or when the text is shown
_AND_MORE = re.compile(r"\b(?:and|or|but)\b", re.IGNORECASE)


def _statement(text: str) -> str:
    """Return the text without quotations and phrases that only look negative."""
    return _NOT_A_NEGATION.sub(" ", _QUOTED.sub(" ", text))


def read_check(text: str) -> Check:
    """Tell whether a sentence says that something is so or is not so."""
    text = _statement(text)
    match = next((m for m in (p.search(text) for p in _DENIED) if m), None)
    if not match:
        negated = _NEGATION.search(text)
        return Check(Polarity.UNCLEAR if negated else Polarity.POSITIVE)
    rest = f"{text[: match.start()]} , {text[match.end() :]}"
    if (
        _NEGATION.search(rest)
        or _SECOND_STATEMENT.search(rest)
        or _SUBORDINATE.search(text[: match.start()])
    ):
        return Check(Polarity.UNCLEAR)
    kind = next(name for name, value in match.groupdict().items() if value)
    return Check(Polarity.NEGATIVE, kind, text[: match.start()])


def expected_texts(expected: str) -> list[str]:
    """Return the texts that an expected result says are shown.

    "Page contains 'Welcome'" is about the word Welcome. A message that quotes
    something, such as "User 'bob' was created", is itself the text. So is a
    sentence that says more, because a part of it would make the check too weak.

    Returns:
        The quoted texts, or the whole expected result. Empty if there is none.
    """
    whole = expected.strip()
    match = next((m for m in (p.fullmatch(whole) for p in _SHOWN_TEXTS) if m), None)
    if (
        not match
        or _AND_MORE.search(whole[match.end("texts") :])
        or read_check(whole).polarity is not Polarity.POSITIVE
    ):
        return [whole] if whole else []
    quoted = re.findall(_QUOTATION, match.group("texts"))
    return [text[1:-1].strip() for text in quoted]


def is_check(text: str) -> bool:
    """Tell whether a step checks something, as opposed to doing it."""
    text = _statement(text)
    if _CHECK_VERB.search(text):
        return True
    return bool(_OBLIGATION.search(text) and not _ACTION.match(text))


def is_prohibition(text: str) -> bool:
    """Tell whether a step says what the tester must leave alone."""
    return bool(_PROHIBITION.search(_statement(text)))


def denies_existence_of(check: Check) -> str:
    """Return "file" or "directory" when the check says that there is none."""
    if check.is_negative and check.kind in ("exist", "present"):
        for name, pattern in (("file", _FILE), ("directory", _DIRECTORY)):
            if re.search(
                rf"(?:{pattern})" + _REST_OF_SUBJECT, check.subject, re.IGNORECASE
            ):
                return name
    return ""


def read_count(text: str) -> Count | None:
    """Return the number a text states and how a value compares to it."""
    if _NONE.search(text):
        return Count("==", "0")
    # "one of them" states no number
    numbers = [
        number
        for number in _NUMBER.finditer(text)
        if number.group("unit") or number.group("value")[0].isdigit()
    ]
    if not numbers:
        return None
    # "status 200 and 3 rows": the number next to what is counted
    counted = [number for number in numbers if number.group("unit")]
    if len(numbers) > 1 and len(counted) != 1:
        return Count("", "")
    number = (counted or numbers)[0]
    before, after = text[: number.start()], text[number.end("value") :]
    if _RANGE.search(before):
        return Count("", "")
    operator = next(
        (name for name, limit in _LIMITS_BEFORE if limit.search(before)), ""
    ) or next((name for name, limit in _LIMITS_AFTER if limit.match(after)), "==")
    value = number.group("value").lower().replace(",", "")
    return Count(operator, _NUMBER_WORDS.get(value, value))


def unconverted_step(*texts: str) -> str:
    """Return a step that fails and names the first of the texts that is not empty.

    A step that passes without doing anything would hide that a test is incomplete.
    """
    text = next((text for text in map(str.strip, texts) if text), "empty step")
    argument = to_robot_argument(unmark_imported_text(text))
    # Escaped so that the message shows variables instead of their values
    return "Fail    Step not converted: " + argument.replace("{", "\\x7b")


def refused_step(description: str, test_data: str = "", *, negatable: bool) -> str:
    """Return a failing step if converting this one would turn it around.

    Args:
        description: What the step says
        test_data: Named in the failing step when there is no description
        negatable: Whether the caller has a keyword for clearly negative checks

    Returns:
        The failing step, or an empty string if the step can be converted
    """
    check = read_check(description)
    refused = is_prohibition(description) or (
        is_check(description)
        and check.polarity is not Polarity.POSITIVE
        and not (check.is_negative and negatable)
    )
    return unconverted_step(description, test_data) if refused else ""


__all__ = [
    "Check",
    "Count",
    "Polarity",
    "denies_existence_of",
    "expected_texts",
    "is_check",
    "is_prohibition",
    "read_check",
    "read_count",
    "refused_step",
    "unconverted_step",
]
