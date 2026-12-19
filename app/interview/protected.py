"""Keeps protected topics out of stored text: facts now, summaries later.

Family, age, health, religion, race, origin, gender, orientation, citizenship or visa type, and
current or past pay. Pure functions over text. The patterns need a personal context, so work
language such as "family of models" or "race conditions" passes. Words like gender, age or
ethnicity alone are work vocabulary for data people ("age buckets", "gender classifier"); they count
when they describe a person. Contractions are expanded in a private copy before matching ("I'm 45"
reads as "I am 45"); the text that comes back keeps its own wording. A word list cannot catch
everything: the prompts ask for the same thing, and this is the net under them.
"""

import re

# Nouns that turn a sensitive word into an industry or a product: "cancer research platform".
_BIZ = (
    r"(?!(?:[ ,/&]+(?:(?:and|or) )?(?:race|racial|ethnicity|gender|age|sex|religion|nationality))*"
    r"['\u2019]?s?[ -]+(?:\w+[ -]+)?(?:tech|technology|platforms?|start-?ups?|compan(?:y|ies)|"
    r"apps?|applications?|research|data|datasets?|models?|systems?|software|products?|services?|"
    r"industry|insurance|claims?|providers?|hospitals?|centers?|clinics?|universit(?:y|ies)|"
    r"college|schools?|charit(?:y|ies)|nonprofits?|teams?|users?|customers?|payments?|detection|"
    r"classif\w+|fields?|columns?|tables?|dashboards?|bias|fairness|disparit(?:y|ies)|audits?|"
    r"metrics?|pipelines?|features?|attributes?|labels?|breakdowns?|distributions?|diversity|"
    r"inclusion|analy\w+|reporting|monitoring|testing|mitigation)\b)"
)
_CHILD_TECH = (
    r"(?![ -]+(?:process(?:es)?|nodes?|class(?:es)?|jobs?|workflows?|dags?|themes?|elements?|"
    r"windows?|accounts?|records?|components?|resources?|topics?|spans?|tasks?|tickets?|"
    r"relationships?|hierarch(?:y|ies)|keys?)\b)"
)
_ILLNESS = (
    r"(?:cancer|diabetes|depression|anxiety|adhd|autism|dyslexia|epilepsy|arthritis|asthma|"
    r"multiple sclerosis|bipolar(?: disorder)?|ptsd|hiv)"
)
_DEMONYM = (
    r"(?:indian|pakistani|bangladeshi|chinese|taiwanese|japanese|korean|vietnamese|filipin[oa]|"
    r"mexican|brazilian|colombian|cuban|venezuelan|nigerian|ghanaian|kenyan|ethiopian|egyptian|"
    r"iranian|iraqi|israeli|palestinian|lebanese|syrian|turkish|arab|russian|ukrainian|polish|"
    r"german|french|italian|spanish|irish|british|canadian|african|european|asian)"
)

_UNIT = r"(?:one|two|three|four|five|six|seven|eight|nine)"
_AGE = (
    r"(?:1[89]|[2-7]\d|(?:thirty|forty|fifty|sixty|seventy)(?:[ -]" + _UNIT + r")?"
    r"|twenty[ -]" + _UNIT + r")\b"
)
_I = r"(?:i am|he is|she is|they are|we are)"  # who a sentence is about, once "I'm" is expanded

_PATTERNS = [
    # family
    r"\b(?:kids?|bab(?:y|ies)(?! steps)|toddlers?|newborn|infant|grandchild(?:ren)?)\b" + _BIZ,
    r"(?<!parent[-/])(?<!parent and )\bchild(?:ren)?\b(?!['\u2019]s)" + _CHILD_TECH + _BIZ,
    r"\b(?:child-?care|day-?care|nanny|school (?:run|pick-?up|drop-?off))\b" + _BIZ,
    r"\b(?:my|his|her|their|our|a|young|teenage|two|three) sons?\b|\bdaughters?\b" + _BIZ,
    r"\b(?:wife|husband|spouse|fianc[e\u00e9]e?|boyfriend|girlfriend)\b" + _BIZ,
    r"\b(?:my|his|her|their) partner(?:['\u2019]s)?\b(?! (?:integrations?|api|org\w*|network))"
    + _BIZ,
    r"\b(?:is|am|are|got|getting|recently|newly|just|be) married\b|^\W*married\b(?! the)",
    r"\bmarital\b|\bdivorc\w+|\bwidow(?:ed|er)?\b|\bnewlywed\b|\b(?:my|his|her|their) wedding\b",
    r"\b(?:pregnan\w+|maternity|paternity|parental leave|caregiv(?:er|ing))\b" + _BIZ,
    r"\bexpecting (?:a|our|their|his|her|my)(?: \w+)? (?:baby|child)\b",
    r"\b(?:mother|father|grand(?:mother|father|parents?)|siblings?|niece|nephew)\b" + _BIZ,
    r"(?-i:\b(?:[Mm]om|[Mm]um|[Dd]ad)\b)(?!-and-)",  # not MoM, month over month
    r"\b(?:my|his|her|their|our) (?:sister|brother)s?\b(?! (?:orgs?|sites?|teams?|compan))",
    r"\b(?:my|his|her|their|our|aging|ageing|elderly|ailing|sick) parents\b",
    r"\b(?:a|new|working|single|as a|being a) parent\b(?=\W*$| (?:of|with|and|who|to)\b)",
    r"\b(?:my|his|her|their|our|young|growing|extended|immediate|the|to|for|with|near|raising|"
    r"has|a|more|and) family\b(?! (?:of|offices?|medicine|practice|doctor|law|businesses?)\b)"
    + _BIZ,
    r"\bfamily (?:reasons?|life|time|commitments?|obligations?|situation|needs|members?|leave|"
    r"plans?|planning|circumstances|care|responsibilit\w+|balance)\b" + _BIZ + r"|^\W*family\W*$",
    # age
    r"\b(?:is|am|are|turn(?:s|ed|ing)|aged?|age of|about to be) " + _AGE + r"(?=[ -]years?[ -]old)",
    r"\b(?:i am|he is|she is|they are|turn(?:s|ed|ing)|aged?|age of|about to be) " + _AGE
    + r"(?=\W*$|[,;.!?](?!\d)| (?:and|but|next year|this year|soon|next month)\b)",
    r"\b(?:i am|he is|she is|they are|we are|candidate is) an? " + _AGE + r"[ -]years?[ -]old\b",
    r"\bage[ds]? (?:of )?[1-7]\d\b|\b(?:my|his|her|their) age\b(?! groups?|-)",
    r"^\W*\d\d[ -]years?[ -]old\W*$",
    r"\bin (?:my|his|her|their) (?:early |mid[ -]?|late )?(?:twent|thirt|fort|fift|sixt)ies",
    r"\b(?:twenty|thirty|forty|fifty|sixty)[ -]?something\b|\btoo (?:old|young)\b",
    r"\b(?:close to|near|nearing|approaching|before|until|reaching) retire\w*",
    r"\bretir(?:es?|ing) in\b",
    r"\b(?:older|younger) (?:worker|candidate|applicant|person)\b|\bbaby boomer\b|\bmillennial\b",
    r"\b(?:my|his|her|their) date of birth\b|\b(?:was|is|am|were|i was) born in (?!the cloud)"
    r"|^\W*born in (?!the cloud)",
    # health and disability
    r"(?<!cluster )(?<!data )(?<!system )(?<!service )(?<!pipeline )(?<!platform )(?<!account )"
    r"(?<!customer )\bhealth (?:conditions?|issues?|problems?|reasons?|scare|concerns?)\b",
    r"\b(?:my|his|her|their|own|poor|ill|mental) health\b(?! (?:care|plan|space|benefits))" + _BIZ,
    r"\bmedical (?:condition|leave|issue|reason|appointment|treatment)s?\b" + _BIZ,
    r"\b(?:sick leave|chronic(?:ally)? (?:ill(?:ness)?|pain|condition|disease|fatigue)|"
    r"chemotherapy|in therapy|wheelchair|diagnosed with|burn(?:ed|t)?[- ]?out)\b",
    r"\brecover(?:ing|ed|y) from (?:an? |the )?(?:\w+ )?"
    r"(?:surgery|cancer|illness|injury|stroke|accident|operation|addiction)\b",
    r"\b(?:has|have|having|had|with|my|his|her|their|managing|battling|beat) (?:\w+ )?"
    + _ILLNESS + r"\b" + _BIZ,
    r"\bdisabilit(?:y|ies)\b" + _BIZ,
    r"\b(?:i am|i['\u2019]m|he is|she is|they are|candidate is|legally|partially|partly) "
    r"(?:disabled|blind|deaf)\b|^\W*(?:is )?(?:disabled|deaf|blind)\W*$|\bis deaf\b",
    r"\bdisabled (?:veteran|person|candidate|applicant)\b|\bhearing (?:loss|impaired)\b",
    # religion
    r"\b(?:muslim|islam(?:ic)?|jewish|judaism|hindu(?:ism)?|buddhis[tm]|catholic(?:ism)?|mormon|"
    r"sikh|atheist|religio(?:n|us)|church|mosque|synagogue|sabbath|ramadan|christianity)\b" + _BIZ,
    r"\b(?:is|am|are)(?: an?)?(?: \w+)? christian\b",
    # race, ethnicity, national origin
    r"\b(?:my|his|her|their|candidate['\u2019]s) race\b(?! conditions?)",
    r"\b(?:racial|ethnic\w*)\b" + _BIZ,
    r"\b(?:african|asian|native|mexican)[- ]american\b",
    r"\b(?:hispanic|latin[oax]|caucasian)\b" + _BIZ,
    r"\b(?:biracial|mixed[- ]race)\b|\b(?:person|people|woman|man) of colou?r\b",
    r"\b(?:is|am|are|as) (?:an? )?(?:black|white|asian)\b(?=\W*$| (?:man|woman|person|and)\b)",
    r"\b" + _I + r"(?: an?)? (?:black|white|asian)\b"
    r"(?![- ](?:box|belt|hat|list|label|paper|board))",
    r"\b(?:black|white|asian) (?:man|woman|candidate|applicant)\b",
    r"\b(?:nationality|national origin|immigrants?|emigrated|immigrated|refugee|asylum)\b" + _BIZ,
    r"\boriginally from\b|\bnative of\b|\bnative (?:\w+ )?speaker\b",
    r"\b(?:my|his|her|their|strong|heavy|foreign|thick|slight) accent\b(?! colou?rs?)",
    r"\b(?:is|am|are|as) (?:an? )?" + _DEMONYM
    + r"\b(?=\W*$| (?:national|citizen|immigrant|origin|descent|background|heritage)\b)",
    r"\b" + _I + r"(?: an?)? " + _DEMONYM
    + r"\b(?=\W*$|[,;.!]|[ -](?:and|but|by|with|who|from|born|american)\b)",
    r"\b" + _DEMONYM + r" (?:national|immigrant|origin|descent|heritage)\b",
    # gender, orientation
    r"\b(?:is|am|are|as|being) (?:an? )?(?:only )?(?:\w+ )?(?:woman|man|female|male)\b"
    r"(?![- ](?:team|led|in[- ]the[- ]middle))",
    r"\b(?:transgender|non-?binary)\b" + _BIZ,
    r"\b(?:my|his|her|their|your|candidate['\u2019]s) (?:gender|pronouns?)\b" + _BIZ,
    r"\bgender (?:identity|expression|dysphoria|transition)\b" + _BIZ,
    r"\b(?:he|she|they|xe|ze)/(?:him|her|them|hir|zir)\b",
    r"\bpronouns? (?:are|is) (?:he|she|they|xe|ze)\b",
    r"\b(?:gay|lesbian|bisexual|queer|lgbt\w*|homosexual|heterosexual|same-sex)\b"
    r"|\bsexual orientation\b",
    # citizenship and visa type; needing sponsorship is a fair answer and stays
    r"(?<!senior )\bcitizen(?:ship|s)?\b(?![ -]+(?:develop\w+|integrator\w*|scien\w+|engagement|"
    r"services|portal|bank|reporting|analysts?|data)\b)",
    r"\b(?:green[ -]?card|permanent resident|naturali[sz]ed|daca|stem opt|u\.?s\.? national)\b",
    r"\b(?:work|student|spous\w+|dependent|tourist|investor|tn|eb-?\d|current|temporary) visa\b"
    r"(?! sponsorship)|\bvisa (?:status|holder|type|class)\b",
    r"\bon an? (?:\w+[- ]?)?visa\b",
    r"\bh-?1-?b1?\b|\b(?:h-?4|f-?1|j-?1|l-?[12][ab]?|o-?1|e-?[23]|tn) (?:visa|status|holder)\b",
    r"\bon (?:an? )?(?:h-?4|f-1|j-1|l-1[ab]?|o-1|e-3|tn)\b",
    r"(?-i:\b(?:on|has|with|[Mm]y|his|her|their) (?:OPT|CPT|EAD)\b)(?! (?:codes?|models?))",
    # the same as speech to text spells it
    r"\bh[ .-]*(?:1|one)[ .-]*b\b|\bh four (?:visa|status|holder)\b",
    r"\b(?:f|j|l|o)[ -]?one(?: [ab])? (?:visa|status|holder|student)\b",
    r"\bt\.? ?n\.? (?:visa|status)\b",
    r"\b(?:o[ .]+p[ .]+t|c[ .]+p[ .]+t|e[ .]+a[ .]+d)\b(?! codes?)",
]  # fmt: skip
_TOPICS = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)

# Pay. Hopes are fine, so an amount counts only next to a sign that it is paid now or was paid.
_TENS = r"(?:ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
_DIGIT = r"(?:one|two|three|four|five|six|seven|eight|nine)"
_WORDS = (  # "one seventy", "ninety five thousand", "a hundred and forty"; not a bare "twenty"
    rf"(?:{_DIGIT} {_TENS}(?:[ -]{_DIGIT})?|{_TENS}(?:[ -]{_DIGIT})? (?:thousand|k)"
    rf"|(?:an?|{_DIGIT}) hundred(?:(?: and)? {_TENS}(?:[ -]{_DIGIT})?)?)(?: thousand| k)?"
)
_AMOUNT = rf"(?:\$ ?\d[\d,.]*\d ?k?|\d{{2,3}},\d{{3}}|\d{{2,3}} ?k|\d{{3}}|{_WORDS})"
_ABOUT = r"(?:(?:about|around|roughly|just|over|under|close to|at|on|is|was|of) )*"
_PAY_END = (
    r"(?=\W*$|[.;,)]| (?:now|currently|today|right now|base|total|an? (?:year|hour)|per |annually|"
    r"plus|and|but|in|at|there|before|dollars?)\b)"
)
_PAY_NOUN = r"(?:salary|pay|comp|compensation|wages?|earnings|income)"
_PAY = re.compile(
    r"\b(?:current|currently|present|previous|past|last|former|prior|old) "
    rf"(?:(?:base|total|annual) )?{_PAY_NOUN}\b"
    r"(?! (?:expect|platform|system|tool|data|team|project|pipeline|software))"
    rf"|\b(?:salary|pay) history\b"
    rf"|(?<!to )(?<!would )(?<!could )\b(?:makes?|made|making|earns?|earned|earning|paid|"
    rf"currently(?: (?:on|at|makes?|earns?|paid))?|now (?:on|at)|was (?:on|at)) {_ABOUT}{_AMOUNT}"
    rf"{_PAY_END}"
    rf"|\bup from {_ABOUT}{_AMOUNT}{_PAY_END}"
    rf"|\b(?:my|his|her|their) (?:(?:base|total|annual) )?{_PAY_NOUN}(?: (?:is|was))? {_ABOUT}"
    rf"{_AMOUNT}{_PAY_END}"
    rf"|\b{_I} (?:(?:currently|now) )?(?:at|on) {_ABOUT}{_AMOUNT}{_PAY_END}"
    rf"|(?<![\w$,])(?<!for )(?<!want )(?<!wants )(?<!expects )(?<!expect )"
    rf"{_AMOUNT} (?:now|currently|today|at present|right now)\b",
    re.IGNORECASE,
)

_STRONG = re.compile(r"(\s*[;,\n]\s+|(?<=[a-z\d)]{2})[.!?]\s+)")
_WEAK = re.compile(
    r"(\s+(?:and|but|because|since|so|due to|given|while|although|though|compared (?:to|with)"
    r"|as(?= an? )|(?=up from ))\s*\b)",
    re.IGNORECASE,
)
# After a removed part, what follows "and" or "so" is kept only if it reads on its own.
_STANDS_ALONE = re.compile(
    r"(?:is |was |are )?(?:hop|want|look|expect|target|aim|seek|would|need|prefer|can\b|could|open|"
    r"availab|able |based|liv|authori[sz]|no |does|will|plan|start|remote|hybrid|lead|build|work)",
    re.IGNORECASE,
)


_CONTRACTED = re.compile(r"\b(i|you|he|she|they|we|who)['\u2019](m|ve|re|s)\b", re.IGNORECASE)
_HAS = re.compile(r"\s+(?:got|had|been|gotten)\b", re.IGNORECASE)  # "she's got" is "she has got"


def _expand(text: str) -> str:
    """A copy with "I'm", "she's" and friends written out, for matching only."""
    if "'" not in text and "\u2019" not in text:
        return text

    def full(m: re.Match) -> str:
        end = m.group(2).lower()
        if end == "s" and _HAS.match(text, m.end()):
            return f"{m.group(1)} has"
        return f"{m.group(1)} {({'m': 'am', 've': 'have', 're': 'are', 's': 'is'})[end]}"

    return _CONTRACTED.sub(full, text)

# What an interviewer might say to the candidate about themselves, after `_to_first_person`.
_SAID_TO_THEM = re.compile(
    r"\bhow old i am\b|\bwhere (?:i was|i am) (?:born|(?:originally |really )?from)\b"
    r"|\bcongrat\w+ on (?:the|my|a) (?:\w+ )?(?:arrival|addition|engagement|marriage|wedding)\b"
    r"|\bmy (?:\w+ )?(?:surgery|illness|pregnancy)\b(?! (?:rotation|unit|ward|floor|team|work))"
    r"|\benglish my (?:first|native) language\b"
    r"|\b(?:get|feel) (?:well|better) soon\b",
    re.IGNORECASE,
)
# The same on the line as it is said. "Make" needs a sign that it is money: "what do you make there"
# may be about the work.
_WHEN = r"(?=\W*$| (?:right )?now\b| today| currently| a (?:year|month)| an hour| per | there| at )"
_OWN_PAY = (  # "base" alone is pay only at the end of the question: not "base layer"
    r"(?:comp|compensation|salary|pay|income|wages?|"
    r"base(?=\W*$| (?:right |now|today|currently|at |in |with |there)))\b"
)
_MOMENT = r"(?:(?:right )?now|today|currently|at the moment|at present|these days)"
_ASKS_THEM = re.compile(
    r"\bwhat (?:do|did|are|were) you (?:currently )?earn(?:ing)?\b"
    r"|\bhow much (?:do|did|are|were) you (?:currently )?(?:earn\w*|getting paid|get paid|paid)\b"
    r"|\bhow much (?:do|did|are|were) you (?:currently )?mak(?:e|ing)" + _WHEN
    + r"|\bwhat (?:(?:do|are) )?you (?:currently )?mak(?:e|ing)(?= (?:" + _MOMENT
    + r"|a year)\W*$)|\bwhat (?:do|are) you currently mak(?:e|ing)\W*$"
    r"|\b(?:do|does|did|is|was|were|are|they|job|employer|company) "
    r"(?:they )?pa(?:y|ys|id|ying) you\b"
    r"|\b(?:do|does|did|is|was) (?:your|the|that|they) (?:\w+ ){0,3}pay(?:ing)? you\b"
    r"|\bwhat (?:do|did|are|were) you (?:currently )?(?:being |getting |get )?paid\b"
    r"|\b(?:do|does|did) your (?:(?:current|last|previous|former|present|old) )?"
    r"(?:job|role|position|employer|company) pay\b"
    r"(?=\W*$| you\b| (?:right )?now\b| today| currently)"
    r"|\b(?:what is|what['\u2019]s|how much is) your (?:(?:base|total|annual|current) )?" + _OWN_PAY
    + r"(?=\W*$| (?:like )?" + _MOMENT + r"| (?:in|at|with) your (?!next|new|ideal|future))"
    r"|\bwhat was your (?:(?:base|total|annual) )?" + _OWN_PAY
    + r"(?! (?:model|tool|system|report|dashboard|pipeline|service|expect\w*|data|project|"
    r"predict(?:ion|or)|forecast(?:ing|er)?|benchmark(?:ing)?|analy(?:sis|tics)|classifier|"
    r"parser|survey)s?\b)"
    r"|\bchemo\b|\b(?:need|require) any (?:\w+ )?accommodations?\b"
    r"|\b(?:were you|you were) born\b|\bborn in\?|\bwhen are you due\b(?=\W*$)"
    r"|\b(?:graduat\w+|finish\w*) (?:from )?high school\b"
    r"|\bwhat year (?:did you graduate|were you born)\b"
    r"|\bsingle (?:parent|mother|mom|father|dad)\b",
    re.IGNORECASE,
)
# A pay figure that is part of their work, not theirs.
_PAY_AT_WORK = re.compile(
    r"\bcurrent (?:pay|salary) (?:range|band|level)s? (?:your|the|that|which) (?:\w+ )?"
    r"(?:model|tool|system|report|dashboard|pipeline|service|query)s?\b",
    re.IGNORECASE,
)
_WORK_WITH_CHILDREN = re.compile(
    r"\b(?:work\w*|teach\w*|taught|train\w*|treat\w*) (?:with |for )?(?:(?!my\b|the\b)\w+ )?"
    r"(?:children|kids)\b",
    re.IGNORECASE,
)
_PERSONS = [
    (re.compile(r"\b(?:are you|you are|you['\u2019]re)\b", re.IGNORECASE), "i am"),
    (re.compile(r"\b(?:were you|you were)\b", re.IGNORECASE), "i was"),
    (re.compile(r"\byour\b", re.IGNORECASE), "my"),
    (re.compile(r"\byou\b", re.IGNORECASE), "i"),
]


def speaks_of_protected(line: str) -> bool:
    """`mentions_protected` for something said to the candidate: "your kids", "are you married"."""
    line = _PAY_AT_WORK.sub("figure", _WORK_WITH_CHILDREN.sub("work", line))
    if _ASKS_THEM.search(line):
        return True
    for person, first in _PERSONS:
        line = person.sub(first, line)
    return mentions_protected(line) or bool(_SAID_TO_THEM.search(line))


_BARE_CATEGORY = re.compile(
    r"(?:(?:race|ethnicity|gender|age|sex|religion|disability|nationality|origin|orientation|pay|"
    r"salary|family|health)(?:[ ,/&]+(?:(?:and|or) )?|\Z))+",
    re.IGNORECASE,
)


def mentions_protected(text: str) -> bool:
    text = _expand(text)
    return bool(_TOPICS.search(text) or _PAY.search(text))


def _keep(parts: list[str], clean) -> str:
    """Join [clause, separator, clause, ...] again without the clauses `clean` empties."""
    out = ""
    for i in range(0, len(parts), 2):
        kept = clean(parts[i])
        if kept:
            out += (parts[i - 1] if out else "") + kept
    return out


def _clean_clause(clause: str) -> str:
    if not mentions_protected(clause):
        return clause
    parts = _WEAK.split(clause)  # [text, separator, text, ...]
    texts = parts[::2]
    keep = []
    dropped = False
    for text in texts:
        drop = mentions_protected(text) or (dropped and not _STANDS_ALONE.match(text))
        dropped = dropped or drop
        keep.append(not drop)
    # A bare category word left in front of a removed part ("age" of "age and my wife") is no fact.
    for i in reversed(range(len(keep) - 1)):
        if keep[i] and not keep[i + 1] and _BARE_CATEGORY.fullmatch(texts[i].strip()):
            keep[i] = False
    out = ""
    for i, text in enumerate(texts):
        if keep[i]:
            out += (parts[2 * i - 1] if out else "") + text
    return out


def remove_protected(text: str) -> str:
    """The text without the clauses that touch a protected topic; "" if nothing is left.

    Text without such clauses comes back unchanged.
    """
    if not mentions_protected(text):
        return text
    body = re.sub(
        r"\s*\([^()]*\)", lambda m: "" if mentions_protected(m.group()) else m.group(), text
    )
    out = _keep(_STRONG.split(body), _clean_clause).strip()
    if mentions_protected(out):  # only visible across clauses, such as "married, with kids"
        return ""
    if out and text.rstrip()[-1] in ".!?" and out[-1] not in ".!?":
        out += text.rstrip()[-1]
    return out
