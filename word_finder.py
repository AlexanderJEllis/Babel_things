#!/usr/bin/env python3
"""
word_finder.py - find Scrabble-dictionary words that can be built from a set of letters.

Each provided letter can be used at most once per word (like tiles on a rack).
Use '?' (or '_') for a blank tile that can stand in for any letter.
A number before a letter repeats it (run-length encoding): '5i3o6p' means
5 i's, 3 o's and 6 p's, and '2?' means two blanks. Plain and counted letters
can be mixed: 'retain2s' = r, e, t, a, i, n, s, s.

Optionally require a prefix and/or suffix. The prefix and suffix are themselves
built from the provided letters (they consume tiles), and they may not overlap
inside the word. Separate alternatives with commas for OR: '-p re,un' means
"starts with re OR un"; '-p re,un -s ing,ed' means (re OR un) AND (ing OR ed).

Dictionaries (downloaded on first use into ./dictionaries/ next to this script):
    twl      TWL06  - North American tournament word list
    sowpods  SOWPODS / Collins - international word list
    enable   ENABLE - public-domain word list used by many word games
    all      union of the above   (default)
You can also pass a path to any word-list file (one word per line).

Examples:
    python3 word_finder.py retains
    python3 word_finder.py 3a2e2rstn
    python3 word_finder.py "q?ueensbr" --min 5
    python3 word_finder.py abcdeiglnorst --prefix re --suffix ing
    python3 word_finder.py abcdeiglnorst --suffix s --dict sowpods
    python3 word_finder.py retainsdog --use-all
    python3 word_finder.py -i retainsdog          # interactive mode

--use-all (-a) finds combinations of words (each at least --min letters, so
three or more by default) that together use every provided letter exactly once.
With --prefix/--suffix/--require/--vowels/--consonants/--same-ends/--palindrome,
at least one word in each combination must match all of them; --count (N or -N)
applies to every word. With --pos, each combination must contain at
least one word of that part of speech, and the results are grouped by how many
such words they contain (most first) instead of by word count.

--pos (-t) keeps only words that WordNet lists as that part of speech (noun,
verb, adj or adv), including inflected forms such as plurals and past tenses.
Obscure Scrabble-only words are usually not in WordNet, so --pos drops them.
"""

import argparse
import os
import sys
import urllib.request
from collections import Counter
from itertools import groupby

MAX_LETTERS = 50
MAX_WORD_LEN = 15  # the width of a Scrabble board
BLANK_CHARS = {"?", "_"}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DICT_DIR = os.path.join(SCRIPT_DIR, "dictionaries")

DICTIONARIES = {
    "twl": (
        "twl06.txt",
        "https://raw.githubusercontent.com/redbo/scrabble/master/dictionary.txt",
    ),
    "sowpods": (
        "sowpods.txt",
        "https://raw.githubusercontent.com/jesstess/Scrabble/master/scrabble/sowpods.txt",
    ),
    "enable": (
        "enable1.txt",
        "https://raw.githubusercontent.com/dolph/dictionary/master/enable1.txt",
    ),
}

# Standard English Scrabble tile values, used for --sort score.
LETTER_SCORES = {
    **dict.fromkeys("aeilnorstu", 1),
    **dict.fromkeys("dg", 2),
    **dict.fromkeys("bcmp", 3),
    **dict.fromkeys("fhvwy", 4),
    "k": 5,
    **dict.fromkeys("jx", 8),
    **dict.fromkeys("qz", 10),
}


# --------------------------------------------------------------------------- #
# Dictionary loading
# --------------------------------------------------------------------------- #
def download(url, what):
    """Download `url` and return its bytes, retrying if the transfer is cut off."""
    print(f"Downloading {what} from {url} ...", file=sys.stderr)
    last_error = None
    for _ in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as resp:
                expected = resp.headers.get("Content-Length")
                data = resp.read()
            if expected is None or len(data) == int(expected):
                return data
            last_error = f"incomplete download ({len(data)} of {expected} bytes)"
        except Exception as exc:
            last_error = exc
    sys.exit(f"Error: could not download {what}: {last_error}")


def write_atomically(path, data):
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def ensure_dictionary(name):
    """Return the local path to a named dictionary, downloading it if needed."""
    filename, url = DICTIONARIES[name]
    path = os.path.join(DICT_DIR, filename)
    if not os.path.exists(path):
        os.makedirs(DICT_DIR, exist_ok=True)
        write_atomically(path, download(url, f"the {name} dictionary"))
    return path


def load_words(path):
    """Read a word list: one word per line, letters only, lower-cased."""
    words = set()
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            w = line.strip().lower()
            if w.isalpha() and w.isascii():
                words.add(w)
    return words


_DICT_CACHE = {}


def load_dictionary(spec):
    """Load a dictionary (cached, so interactive mode only reads each one once)."""
    if spec not in _DICT_CACHE:
        _DICT_CACHE[spec] = _load_dictionary(spec)
    return _DICT_CACHE[spec]


def _load_dictionary(spec):
    if spec == "all":
        words = set()
        for name in DICTIONARIES:
            words |= load_words(ensure_dictionary(name))
        return words
    if spec in DICTIONARIES:
        return load_words(ensure_dictionary(spec))
    if os.path.isfile(spec):
        return load_words(spec)
    sys.exit(
        f"Error: unknown dictionary '{spec}'. Use one of "
        f"{', '.join(list(DICTIONARIES) + ['all'])}, or a path to a word-list file."
    )


# --------------------------------------------------------------------------- #
# Parts of speech (WordNet)
# --------------------------------------------------------------------------- #
WORDNET_URL = "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/wordnet.zip"
WORDNET_DIR = os.path.join(DICT_DIR, "wordnet")
# Part-of-speech name -> WordNet file stem.
POS_FILES = {"noun": "noun", "verb": "verb", "adj": "adj", "adv": "adv"}
POS_ALIASES = {"n": "noun", "nouns": "noun", "v": "verb", "verbs": "verb",
               "a": "adj", "adjective": "adj", "adjectives": "adj",
               "adverb": "adv", "adverbs": "adv"}

# WordNet's standard rules for turning an inflected form back into its base form.
INFLECTION_RULES = {
    "noun": [("s", ""), ("ses", "s"), ("ves", "f"), ("xes", "x"), ("zes", "z"),
             ("ches", "ch"), ("shes", "sh"), ("men", "man"), ("ies", "y")],
    "verb": [("s", ""), ("ies", "y"), ("es", "e"), ("es", ""), ("ed", "e"),
             ("ed", ""), ("ing", "e"), ("ing", "")],
    "adj": [("er", ""), ("est", ""), ("er", "e"), ("est", "e")],
    "adv": [],
}


def ensure_wordnet():
    """Download WordNet once and keep only the files needed for part-of-speech lookups."""
    needed = [f"index.{stem}" for stem in POS_FILES.values()] + \
             [f"{stem}.exc" for stem in POS_FILES.values()]
    if all(os.path.exists(os.path.join(WORDNET_DIR, f)) for f in needed):
        return
    import io
    import zipfile
    data = download(WORDNET_URL, "WordNet (for part-of-speech filtering)")
    os.makedirs(WORDNET_DIR, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in needed:
            write_atomically(os.path.join(WORDNET_DIR, name), zf.read(f"wordnet/{name}"))
        write_atomically(os.path.join(WORDNET_DIR, "LICENSE"), zf.read("wordnet/LICENSE"))


def parse_pos(raw):
    """Turn 'noun,verb' (or repeated flags) into a set of part-of-speech names."""
    chosen = set()
    for item in raw:
        for part in item.lower().replace(",", " ").split():
            part = POS_ALIASES.get(part, part)
            if part not in POS_FILES:
                sys.exit(f"Error: unknown part of speech '{part}'. Use noun, verb, adj or adv.")
            chosen.add(part)
    return chosen


_POS_CACHE = {}


def load_pos_filter(parts):
    """Return a function word -> bool: True if the word can be any of `parts` (cached)."""
    key = frozenset(parts)
    if key not in _POS_CACHE:
        _POS_CACHE[key] = _load_pos_filter(parts)
    return _POS_CACHE[key]


def _load_pos_filter(parts):
    ensure_wordnet()
    lemmas, exceptions = {}, {}
    for pos in parts:
        stem = POS_FILES[pos]
        with open(os.path.join(WORDNET_DIR, f"index.{stem}"), encoding="utf-8") as fh:
            lemmas[pos] = {line.split(" ", 1)[0] for line in fh if not line.startswith(" ")}
        exc = {}
        with open(os.path.join(WORDNET_DIR, f"{stem}.exc"), encoding="utf-8") as fh:
            for line in fh:
                form, *bases = line.split()
                exc[form] = bases
        exceptions[pos] = exc

    def is_pos(word, pos):
        base = lemmas[pos]
        if word in base:
            return True
        if any(b in base for b in exceptions[pos].get(word, ())):
            return True
        return any(word.endswith(old) and word[: len(word) - len(old)] + new in base
                   for old, new in INFLECTION_RULES[pos])

    return lambda word: any(is_pos(word, pos) for pos in parts)


# --------------------------------------------------------------------------- #
# Word lengths
# --------------------------------------------------------------------------- #
def parse_lengths(raw):
    """Parse '7', '5,7', '5-7' or a mix like '3,5-7' into a set of lengths."""
    lengths = set()
    for part in raw.replace(" ", "").split(","):
        if not part:
            continue
        try:
            if "-" in part:
                low, high = (int(x) for x in part.split("-", 1))
            else:
                low = high = int(part)
        except ValueError:
            sys.exit(f"Error: --length must look like 7, 5,7 or 5-7 (got '{raw}').")
        if low < 1 or high < low:
            sys.exit(f"Error: --length range '{part}' is not valid.")
        if high > MAX_WORD_LEN:
            sys.exit(f"Error: --length can be at most {MAX_WORD_LEN}.")
        lengths.update(range(low, high + 1))
    if not lengths:
        sys.exit("Error: --length needs at least one length.")
    return lengths


# --------------------------------------------------------------------------- #
# Vowel / consonant counts
# --------------------------------------------------------------------------- #
VOWELS = set("aeiou")  # Y counts as a consonant, as in Scrabble.


def parse_count_range(name, raw):
    """Parse '3' (exactly 3), '2-4' (2 to 4), '3+' (3 or more) or '-2' (at most 2)."""
    text = raw.strip()
    try:
        if text.endswith("+"):
            low, high = int(text[:-1]), None
        elif text.startswith("-"):
            low, high = 0, int(text[1:])
        elif "-" in text:
            low, high = (int(x) for x in text.split("-", 1))
        else:
            low = high = int(text)
    except ValueError:
        sys.exit(f"Error: --{name} must look like 3, 2-4, 3+ or -2 (got '{raw}').")
    if low < 0 or (high is not None and high < low):
        sys.exit(f"Error: --{name} range '{raw}' is not valid.")
    return low, high


def in_range(n, bounds):
    low, high = bounds
    return n >= low and (high is None or n <= high)


def make_letter_count_filter(vowel_range, consonant_range):
    def keep(word):
        v = sum(ch in VOWELS for ch in word)
        return ((vowel_range is None or in_range(v, vowel_range)) and
                (consonant_range is None or in_range(len(word) - v, consonant_range)))
    return keep


# --------------------------------------------------------------------------- #
# Core logic
# --------------------------------------------------------------------------- #
def expand_counts(raw, what="letters"):
    """
    Read letters with optional run-length counts: a number before a letter (or
    blank) repeats it, so '5i3o6p' means 5 i's, 3 o's and 6 p's. Plain letters
    still count once each, and both can be mixed: 'ab2c' = a, b, c, c.
    Returns a list of (character, count) pairs, lower-cased.
    """
    pairs = []
    digits = ""
    for ch in raw.lower():
        if ch.isdigit():
            digits += ch
            continue
        if ch.isspace() or ch in ",-":
            if digits:
                sys.exit(f"Error: the number {digits} in {what} must be followed by a letter.")
            continue
        if not ((ch.isalpha() and ch.isascii()) or ch in BLANK_CHARS):
            sys.exit(f"Error: invalid character {ch!r} in {what}.")
        count = int(digits) if digits else 1
        if count == 0:
            sys.exit(f"Error: a count of 0 for '{ch}' in {what} is not allowed.")
        if count > MAX_LETTERS:
            sys.exit(f"Error: {count}{ch} in {what} is over the {MAX_LETTERS}-letter limit.")
        pairs.append((ch, count))
        digits = ""
    if digits:
        sys.exit(f"Error: the number {digits} at the end of {what} must be followed by a letter.")
    return pairs


def parse_rack(raw):
    """Turn user input into (Counter of letters, number of blanks)."""
    letters = Counter()
    blanks = 0
    for ch, count in expand_counts(raw):
        if ch in BLANK_CHARS:
            blanks += count
        else:
            letters[ch] += count
    total = sum(letters.values()) + blanks
    if total == 0:
        sys.exit("Error: no letters provided.")
    if total > MAX_LETTERS:
        sys.exit(f"Error: {total} letters provided; the limit is {MAX_LETTERS}.")
    return letters, blanks


def blanks_needed(word_counts, letters):
    """How many blanks are needed to cover the letters `letters` lacks for this word."""
    return sum(max(0, n - letters[ch]) for ch, n in word_counts.items())


def can_build(word, letters, blanks):
    return blanks_needed(Counter(word), letters) <= blanks


def parse_affixes(name, raw_list):
    """
    Turn --prefix/--suffix values into a list of alternatives (OR).
    Alternatives are separated by commas and/or given by repeating the flag:
    '-p re,un' and '-p re -p un' both mean "starts with re OR un".
    """
    options = []
    for raw in raw_list:
        for part in raw.lower().replace(" ", "").split(","):
            if not part:
                continue
            if not part.isalpha() or not part.isascii():
                sys.exit(f"Error: --{name} must contain letters only (got '{part}').")
            if part not in options:
                options.append(part)
    return options


def affix_pairs(prefixes, suffixes, letters, blanks):
    """
    Every (prefix, suffix) combination that can be built from the letters, or
    None when neither flag was given. Exits if no combination can be built.
    """
    if not prefixes and not suffixes:
        return None
    pairs = [(p, s) for p in (prefixes or [""]) for s in (suffixes or [""])
             if blanks_needed(Counter(p + s), letters) <= blanks]
    if not pairs:
        what = " and ".join(
            f"{kind} {' / '.join(repr(v) for v in vals)}"
            for kind, vals in (("prefix", prefixes), ("suffix", suffixes)) if vals)
        sys.exit(f"Error: the {what} cannot be made from the letters provided.")
    for kind, other, vals, idx in (("prefix", "suffix", prefixes, 0),
                                   ("suffix", "prefix", suffixes, 1)):
        for v in vals:
            if all(pair[idx] != v for pair in pairs):
                why = ("cannot be made from your letters"
                       if blanks_needed(Counter(v), letters) > blanks
                       else f"cannot be made together with any {other} from your letters")
                print(f"Note: {kind} '{v}' {why}, so it is skipped.", file=sys.stderr)
    return pairs


def affix_ok(word, pairs):
    """True if the word starts with one allowed prefix and ends with one allowed
    suffix, without the two overlapping."""
    return any(len(word) >= len(p) + len(s) and word.startswith(p) and word.endswith(s)
               for p, s in pairs)


def find_words(words, letters, blanks, affixes=None, min_len=2, max_len=None,
               required=None, keep=None, lengths=None):
    """
    `affixes` is a list of allowed (prefix, suffix) pairs from affix_pairs(), or None.
    `required` (a Counter) lists letters every word must contain, repeats included.
    `keep` is an optional extra test (word -> bool), e.g. a part-of-speech filter.
    `lengths` is an optional set of allowed word lengths.
    """
    total_tiles = sum(letters.values()) + blanks
    max_len = min(max_len or MAX_WORD_LEN, total_tiles, MAX_WORD_LEN)
    min_len = max(min_len, sum((required or {}).values()), 1)

    results = []
    for w in words:
        n = len(w)
        if n < min_len or n > max_len or (lengths and n not in lengths):
            continue
        if affixes and not affix_ok(w, affixes):
            continue
        if required and any(w.count(ch) < n for ch, n in required.items()):
            continue
        if can_build(w, letters, blanks) and (keep is None or keep(w)):
            results.append(w)
    return results


def word_score(word, letters):
    """Scrabble tile score; letters that had to come from blanks score 0."""
    remaining = Counter(letters)
    score = 0
    for ch in word:
        if remaining[ch] > 0:
            remaining[ch] -= 1
            score += LETTER_SCORES.get(ch, 0)
    return score


# --------------------------------------------------------------------------- #
# --use-all: combinations of words that together use every letter
# --------------------------------------------------------------------------- #
def find_full_combinations(candidates, letters, max_words=None, limit=None,
                           accept=None, time_limit=None):
    """
    Find multisets of words from `candidates` whose letters together use up
    `letters` exactly. Anagrams are grouped: each result is a list of "slots",
    and each slot is a sorted list of interchangeable words with the same letters.

    Returns (results, timed_out). Results are sorted by number of words (fewest
    first). `accept(slots)` can reject a result; `limit` caps how many are kept;
    `time_limit` (seconds) stops the search early.

    How duplicates are avoided: letters are ranked rarest-first, and each letter
    group ("signature") is keyed by its rarest letter. At every step the next word
    must contain the rarest letter still left over, and signatures are chosen in
    non-decreasing index order, so every combination is produced exactly once.

    Letter counts are packed into one integer, FIELD bits per letter, with a guard
    bit on top of each field: subtracting a word from (remaining | guards) leaves
    every guard bit set exactly when the word fits.
    """
    import time

    alphabet = sorted(letters, key=lambda ch: (letters[ch], ch))  # rarest first
    rank = {ch: i for i, ch in enumerate(alphabet)}
    FIELD = 7  # 6 bits hold counts up to 63 (> MAX_LETTERS), plus 1 guard bit
    guards = sum(1 << (i * FIELD + FIELD - 1) for i in range(len(alphabet)))
    low_mask = (1 << (FIELD - 1)) - 1

    def pack(counter):
        return sum(n << (rank[ch] * FIELD) for ch, n in counter.items())

    # Group anagrams under one signature.
    groups = {}
    for w in candidates:
        groups.setdefault("".join(sorted(w)), []).append(w)

    sigs = []  # (key rank, length, packed counts, words)
    for sig, ws in groups.items():
        key = min(rank[ch] for ch in sig)
        sigs.append((key, len(sig), pack(Counter(sig)), sorted(ws)))
    # Within each key letter, longest words first: finds few-word answers sooner.
    sigs.sort(key=lambda s: (s[0], -s[1], s[3][0]))

    block_start, block_end = {}, {}
    for i, s in enumerate(sigs):
        block_start.setdefault(s[0], i)
        block_end[s[0]] = i + 1

    results = []
    dead = set()  # (remaining, start) states from which no exact cover exists
    deadline = time.monotonic() + time_limit if time_limit else None
    calls = 0

    class Stop(Exception):
        pass

    def rarest_left(remaining):
        i = 0
        while not (remaining >> (i * FIELD)) & low_mask:
            i += 1
        return i

    def search(remaining, left_count, start, chosen):
        """Return True if any exact cover exists below this state (ignores `accept`)."""
        nonlocal calls
        if left_count == 0:
            slots = [sigs[i][3] for i in chosen]
            if accept is None or accept(slots):
                results.append(slots)
                if limit is not None and len(results) >= limit:
                    raise Stop
            return True
        if max_words and len(chosen) >= max_words:
            return False
        calls += 1
        if deadline and calls % 2000 == 0 and time.monotonic() > deadline:
            raise TimeoutError
        state = (remaining, start)
        if state in dead:
            return False
        need = rarest_left(remaining)
        found = False
        if need in block_start:
            guarded = remaining | guards
            for i in range(max(start, block_start[need]), block_end[need]):
                _, length, v, _ = sigs[i]
                if length > left_count:
                    continue
                diff = guarded - v
                if diff & guards != guards:
                    continue  # word needs a letter we don't have
                chosen.append(i)
                if search(diff ^ guards, left_count - length, i, chosen):
                    found = True
                chosen.pop()
        if not found and not max_words:
            dead.add(state)
        return found

    timed_out = False
    if sigs:
        sys.setrecursionlimit(max(1000, 4 * MAX_LETTERS))
        try:
            search(pack(letters), sum(letters.values()), 0, [])
        except Stop:
            pass
        except TimeoutError:
            timed_out = True
    results.sort(key=lambda slots: (len(slots), sorted(-len(ws[0]) for ws in slots)))
    return results, timed_out


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
DEFAULT_COMBO_LIMIT = 100


POS_NAMES = {"noun": ("noun", "nouns"), "verb": ("verb", "verbs"),
             "adj": ("adjective", "adjectives"), "adv": ("adverb", "adverbs")}


def pos_label(parts, n):
    """'1 adjective', '3 adjectives', '2 noun or verb words'."""
    if len(parts) == 1:
        singular, plural = POS_NAMES[next(iter(parts))]
        return f"{n} {singular if n == 1 else plural}"
    names = " or ".join(POS_NAMES[p][0] for p in sorted(parts))
    return f"{n} {names} word{'' if n == 1 else 's'}"


def run_use_all(args, words, letters, affixes, required,
                count_filter, pos_parts, pos_filter, count_test=None):
    # --count (N or -N) applies to every word in a combination, so it filters
    # the candidate words themselves.
    candidates = find_words(words, letters, 0, None, args.min_len, args.max_len,
                            keep=count_test, lengths=args.lengths)

    # Prefix, suffix, required letters, vowel/consonant counts and
    # --same-ends/--palindrome (folded into count_filter): at least one
    # word in the combination must meet all of them.
    def matches(w):
        return ((not affixes or affix_ok(w, affixes))
                and all(w.count(ch) >= n for ch, n in required.items())
                and (count_filter is None or count_filter(w)))

    has_word_tests = bool(affixes or required or count_filter)

    # A slot (a group of anagrams) counts toward the part of speech if any of its
    # words is that part of speech; those words are marked with '*'.
    def pos_count(slots):
        return sum(any(pos_filter(w) for w in slot) for slot in slots)

    def accept(slots):
        if has_word_tests and not any(matches(w) for slot in slots for w in slot):
            return False
        if pos_filter and pos_count(slots) < 1:
            return False
        return True

    limit = args.limit if args.limit else DEFAULT_COMBO_LIMIT
    combos, timed_out = find_full_combinations(
        candidates, letters, args.max_words, limit,
        accept if (has_word_tests or pos_filter) else None, args.time_limit or None)

    # Show each slot's anagrams as alternatives: "retains/retinas + dog".
    # Words in a combination are listed longest first; with --pos, words of
    # that part of speech come first in their slot and are marked with '*'.
    def fmt_slot(ws):
        if not pos_filter:
            return "/".join(ws)
        hits = [w + "*" for w in ws if pos_filter(w)]
        return "/".join(hits + [w for w in ws if not pos_filter(w)])

    def fmt(slots):
        slots = sorted(slots, key=lambda ws: (-len(ws[0]), ws[0]))
        return " + ".join(fmt_slot(ws) for ws in slots)

    if pos_filter:
        # Most matching words first, then fewest words.
        combos.sort(key=lambda c: (-pos_count(c), len(c)))
        group_key = pos_count
        heading = lambda n: pos_label(pos_parts, n)
    else:
        group_key = len
        heading = lambda n: f"{n} word{'s' if n != 1 else ''}"

    if args.plain:
        print("\n".join(fmt(c) for c in combos))
        return
    timeout_note = (f"the search stopped after its {args.time_limit:g}s time limit; "
                    f"use --time-limit to allow longer")
    if not combos:
        print(f"No combinations found ({timeout_note})." if timed_out
              else "No combinations use all the letters provided.")
        return

    if len(combos) >= limit:
        note = f" (stopped at the limit of {limit}; use -n to raise it)"
    elif timed_out:
        note = f" ({timeout_note})"
    else:
        note = ""
    print(f"{len(combos)} combination(s) found{note}:")
    print("Words separated by '/' are anagrams: pick any one of them.")
    if pos_filter:
        kind = " or ".join(POS_NAMES[p][1] for p in sorted(pos_parts))
        print(f"Words marked * are {kind}.")
    for n, group in groupby(combos, key=group_key):
        print(f"\n=== {heading(n)} ===")
        for c in group:
            print("  " + fmt(c))


# --------------------------------------------------------------------------- #
# Interactive mode
# --------------------------------------------------------------------------- #
INTERACTIVE_HELP = """
Commands
  -FLAGS ...        search your rack with any of the usual flags, e.g.  -l 5 -t noun
  find              search with no flags (or with the flags after it: find -l 7)
  <Enter>           repeat the last search
  play WORD         play a word: its tiles are removed from your rack (blanks
                    cover missing letters), then the last search runs again
  force WORD        play a word even if it is not in the dictionary
  undo              put back the tiles from the last play
  add LETTERS       add tiles to your rack (5e2? style counts work)
  remove LETTERS    take tiles off your rack without playing a word
  new LETTERS       replace the whole rack with these tiles and clear the history
  rack              show your rack
  flags             show the session flags (applied to every search)
  flags -FLAGS ...  replace the session flags, e.g.  flags --count -1 -l 5-7
  flags clear       remove all session flags
  history           show the words played so far
  help              show this help
  quit              leave (or press Ctrl-D)

Flags are the same as on the command line; run  find -h  to list them all.
Flags given when starting (python3 word_finder.py -i LETTERS -FLAGS) become the
session flags. Flags typed at the prompt are added to them: a value such as
-l 7 replaces the session's -l, but on/off flags like -e can't be switched off
and -p/-s options add to the session's.
""".strip("\n")


def rack_to_text(letters, blanks):
    """Rack as input text, with counts for repeats: {a:1, e:2, s:1} + 1 blank -> 'a2es?'."""
    parts = [f"{n}{ch}" if n > 1 else ch for ch, n in sorted(letters.items()) if n > 0]
    if blanks:
        parts.append(f"{blanks}?" if blanks > 1 else "?")
    return "".join(parts)


def rack_display(letters, blanks):
    tiles = "".join(ch * n for ch, n in sorted(letters.items())) + "?" * blanks
    total = sum(letters.values()) + blanks
    if not total:
        return "Rack is empty."
    return f"Rack ({total} tile{'s' if total != 1 else ''}): {' '.join(tiles.upper())}"


def take_tiles(word, letters, blanks):
    """Remove the tiles for `word` from the rack. Returns (letters, blanks, blank_letters)
    or None if the word cannot be made. Real tiles are used before blanks."""
    need = Counter(word)
    short = blanks_needed(need, letters)
    if short > blanks:
        return None
    new_letters = Counter(letters)
    blank_letters = []
    for ch, n in sorted(need.items()):
        from_rack = min(n, new_letters[ch])
        new_letters[ch] -= from_rack
        blank_letters += [ch] * (n - from_rack)
    new_letters = +new_letters  # drop zero counts
    return new_letters, blanks - short, blank_letters


def session_flags_from_argv(parser, tokens):
    """
    The flags typed alongside -i, minus -i itself and the letters, so they can be
    applied to every search in the session. Option values (e.g. the 5 in -l 5)
    are kept with their option; the first bare token is taken as the letters.
    """
    flags = []
    letters_seen = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        i += 1
        if tok in ("-i", "--interactive"):
            continue
        if tok.startswith("-") and len(tok) > 1 and not tok[1:].isdigit():
            flags.append(tok)
            action = parser._option_string_actions.get(tok)
            # An option that takes a value, written as "-l 5" (not "-l5"/"--length=5").
            if action is not None and action.nargs != 0 and i < len(tokens):
                flags.append(tokens[i])
                i += 1
            continue
        if not letters_seen:
            letters_seen = True  # the letters themselves
            continue
        flags.append(tok)
    return flags


def run_interactive(initial_letters, dict_spec, session_flags=()):
    import shlex
    try:
        import readline  # noqa: F401  (arrow keys and history at the prompt)
    except ImportError:
        pass

    def read(prompt):
        try:
            return input(prompt)
        except EOFError:
            print()
            return None

    def parse_tiles(raw):
        letters, blanks = Counter(), 0
        for ch, n in expand_counts(raw, "tiles"):
            if ch in BLANK_CHARS:
                blanks += n
            else:
                letters[ch] += n
        return letters, blanks

    def safely(fn, *a):
        """Run fn, turning the script's exits (errors, -h) into printed messages."""
        try:
            return fn(*a)
        except SystemExit as exc:
            if isinstance(exc.code, str):
                print(exc.code)
            return None

    print("Interactive mode. Type 'help' for commands.")
    letters, blanks = Counter(), 0
    raw = initial_letters
    while True:
        if raw is None:
            raw = read("Enter your tiles (e.g. retains? or 3e2s...): ")
            if raw is None or raw.strip().lower() in ("quit", "exit", "q"):
                return
        rack = safely(parse_rack, raw)
        raw = None
        if rack:
            letters, blanks = rack
            break

    print("Loading dictionary ...", end=" ", flush=True)
    words = load_dictionary(dict_spec)
    print(f"{len(words):,} words.")

    history = []          # (word, letters before, blanks before, blank letters)
    last_flags = []
    # Flags given when the session started apply to every search; flags typed at
    # the prompt are added after them (so -l, --count etc. typed later win).
    session = list(session_flags)

    def show_session_flags():
        if session:
            print("Session flags (applied to every search): " + shlex.join(session))
        else:
            print("No session flags.")

    def search(flags):
        nonlocal last_flags
        last_flags = flags
        if not (sum(letters.values()) + blanks):
            print("Rack is empty: nothing to search. Use 'undo', 'add' or 'new'.")
            return
        print(rack_display(letters, blanks))
        main._in_session = True
        try:
            safely(main, [rack_to_text(letters, blanks), "-d", dict_spec] + session + flags)
        finally:
            main._in_session = False

    def play(word, force=False):
        nonlocal letters, blanks
        word = word.lower()
        if not word.isalpha() or not word.isascii():
            print("A word can only contain letters.")
            return
        if not force and word not in words:
            print(f"'{word}' is not in the dictionary. Use 'force {word}' to play it anyway.")
            return
        taken = take_tiles(word, letters, blanks)
        if taken is None:
            print(f"You can't make '{word}' from your rack.")
            return
        history.append((word, letters, blanks, taken[2]))
        letters, blanks, blank_letters = taken
        note = f" (blank{'s' if len(blank_letters) > 1 else ''} used for " \
               f"{', '.join(c.upper() for c in blank_letters)})" if blank_letters else ""
        print(f"Played {word.upper()}{note}.")
        if not (sum(letters.values()) + blanks):
            print("Rack is empty: every tile has been used!")
            return
        search(last_flags)

    if session:
        show_session_flags()
    print(rack_display(letters, blanks))
    while True:
        line = read("> ")
        if line is None:
            return
        line = line.strip()
        if not line:
            search(last_flags)
            continue
        try:
            parts = shlex.split(line)
        except ValueError as exc:
            print(f"Could not read that: {exc}")
            continue
        cmd, rest = parts[0].lower(), parts[1:]

        if cmd.startswith("-"):
            search(parts)
        elif cmd in ("find", "search", "f"):
            search(rest)
        elif cmd in ("play", "use", "p") and rest:
            for word in rest:
                play(word)
        elif cmd == "force" and rest:
            for word in rest:
                play(word, force=True)
        elif cmd == "undo":
            if not history:
                print("Nothing to undo.")
            else:
                word, letters, blanks, _ = history.pop()
                print(f"Took back {word.upper()}.")
                print(rack_display(letters, blanks))
        elif cmd == "add" and rest:
            added = safely(parse_tiles, "".join(rest))
            if added:
                total = sum(letters.values()) + blanks + sum(added[0].values()) + added[1]
                if total > MAX_LETTERS:
                    print(f"That would make {total} tiles; the limit is {MAX_LETTERS}.")
                else:
                    letters, blanks = letters + added[0], blanks + added[1]
                    print(rack_display(letters, blanks))
        elif cmd == "remove" and rest:
            removed = safely(parse_tiles, "".join(rest))
            if removed:
                if any(letters[ch] < n for ch, n in removed[0].items()) or removed[1] > blanks:
                    print("You don't have all of those tiles.")
                else:
                    letters, blanks = +(letters - removed[0]), blanks - removed[1]
                    print(rack_display(letters, blanks))
        elif cmd == "new" and rest:
            rack = safely(parse_rack, "".join(rest))
            if rack:
                letters, blanks = rack
                history.clear()
                print(rack_display(letters, blanks))
        elif cmd == "flags":
            if not rest:
                show_session_flags()
            elif rest == ["clear"]:
                session = []
                print("Session flags cleared.")
            else:
                session = rest
                show_session_flags()
        elif cmd in ("rack", "r"):
            print(rack_display(letters, blanks))
        elif cmd == "history":
            if not history:
                print("No words played yet.")
            for i, (word, _, _, bl) in enumerate(history, 1):
                extra = f"  (blanks: {', '.join(c.upper() for c in bl)})" if bl else ""
                print(f"  {i}. {word.upper()}{extra}")
        elif cmd in ("help", "h", "?"):
            print(INTERACTIVE_HELP)
        elif cmd in ("quit", "exit", "q"):
            return
        else:
            print(f"Unknown command '{line}'. Type 'help' for commands.")


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Find Scrabble words that can be made from a set of letters.",
        epilog="Use '?' or '_' for blank tiles. Quote the letters if they contain '?'.",
    )
    p.add_argument("letters", nargs="?", default=None, help=f"available letters (max {MAX_LETTERS}); a number before a "
                                    f"letter repeats it, e.g. 5i3o6p = iiiiiooopppppp")
    p.add_argument("-p", "--prefix", action="append", default=[], metavar="PREFIX",
                   help="word must start with this (built from your letters). "
                        "Separate alternatives with commas for OR: -p re,un,pre")
    p.add_argument("-s", "--suffix", action="append", default=[], metavar="SUFFIX",
                   help="word must end with this (built from your letters). "
                        "Separate alternatives with commas for OR: -s ing,ed")
    p.add_argument("-r", "--require", default="",
                   help="letters (from your letters) that every word must contain; "
                        "repeat a letter or put a number before it to require it more than once, "
                        "e.g. -r zee or -r z2e")
    p.add_argument("-t", "--pos", action="append", default=[], metavar="TYPE",
                   help="only words that can be this part of speech: noun, verb, adj (or adv). "
                        "Give several as 'noun,verb' to allow any of them. Uses WordNet")
    p.add_argument("-e", "--same-ends", action="store_true",
                   help="only words that start and end with the same letter (e.g. stress, gang)")
    p.add_argument("--count", type=int, default=None, metavar="N",
                   help="N: only words where some letter appears at least N times. "
                        "-N: only words where no letter appears more than N times")
    p.add_argument("-P", "--palindrome", action="store_true",
                   help="only words that read the same backwards (e.g. level, radar)")
    p.add_argument("--vowels", default="", metavar="N",
                   help="number of vowels (a e i o u) in each word: 3, 2-4, 3+ or -2 (at most 2)")
    p.add_argument("--consonants", default="", metavar="N",
                   help="number of consonants (including y) in each word: 3, 2-4, 3+ or -2")
    p.add_argument("-d", "--dict", default="all",
                   help="all (default), twl, sowpods, enable, or a path to a word list")
    p.add_argument("-l", "--length", default="", metavar="N",
                   help="only words of these lengths: 7, 5,7 or 5-7 (overrides --min/--max)")
    p.add_argument("--min", type=int, default=3, dest="min_len",
                   help="minimum word length (default 3, so two-letter words are left out)")
    p.add_argument("--max", type=int, default=None, dest="max_len", help=f"maximum word length (default and upper limit {MAX_WORD_LEN})")
    p.add_argument("--sort", choices=["alpha", "score"], default="alpha",
                   help="order of words within each line (default: alpha)")
    p.add_argument("-n", "--limit", type=int, default=None,
                   help=f"show at most N words (with --use-all: N combinations, default {DEFAULT_COMBO_LIMIT})")
    p.add_argument("--plain", action="store_true", help="print one result per line, nothing else")
    p.add_argument("-a", "--use-all", action="store_true",
                   help="find combinations of words (each at least --min letters) that together "
                        "use every provided letter exactly once")
    p.add_argument("--max-words", type=int, default=None,
                   help="with --use-all: most words allowed in one combination")
    p.add_argument("--time-limit", type=float, default=60,
                   help="with --use-all: stop searching after this many seconds (default 60; 0 = no limit)")
    p.add_argument("-i", "--interactive", action="store_true",
                   help="start an interactive session: search, play words to remove their "
                        "tiles from your rack, and search again with what's left")
    args = p.parse_args(argv)

    if args.interactive:
        if argv is not None and getattr(main, "_in_session", False):
            sys.exit("Error: you are already in interactive mode.")
        raw = list(argv) if argv is not None else sys.argv[1:]
        run_interactive(args.letters, args.dict, session_flags_from_argv(p, raw))
        return
    if args.letters is None:
        p.error("the letters argument is required (or use -i for interactive mode)")

    args.lengths = parse_lengths(args.length) if args.length else None
    if args.lengths:
        args.min_len, args.max_len = min(args.lengths), max(args.lengths)
    if args.max_len is not None and args.max_len > MAX_WORD_LEN:
        sys.exit(f"Error: --max can be at most {MAX_WORD_LEN}.")
    letters, blanks = parse_rack(args.letters)
    prefixes = parse_affixes("prefix", args.prefix)
    suffixes = parse_affixes("suffix", args.suffix)
    required = Counter()
    for ch, count in expand_counts(args.require, "--require"):
        if ch in BLANK_CHARS:
            sys.exit("Error: --require takes letters, not blanks.")
        required[ch] += count

    # Required letters must come from the letters provided (not from blanks).
    short = sorted(ch for ch, n in required.items() if letters[ch] < n)
    if short:
        listing = ", ".join(f"'{ch}' (need {required[ch]}, provided {letters[ch]})" for ch in short)
        sys.exit(f"Error: --require asks for more letters than you provided: {listing}.")

    # Each prefix/suffix combination must be buildable from the provided letters.
    affixes = affix_pairs(prefixes, suffixes, letters, blanks)

    words = load_dictionary(args.dict)
    # Extra per-word tests: part of speech, vowel and consonant counts.
    pos_parts = parse_pos(args.pos) if args.pos else set()
    pos_filter = load_pos_filter(pos_parts) if pos_parts else None
    count_filter = None
    if args.vowels or args.consonants:
        count_filter = make_letter_count_filter(
            parse_count_range("vowels", args.vowels) if args.vowels else None,
            parse_count_range("consonants", args.consonants) if args.consonants else None)
    if args.same_ends:
        before_ends = count_filter
        count_filter = (lambda w: w[0] == w[-1] and (before_ends is None or before_ends(w)))
    # --count is kept separate: with --use-all it applies to every word.
    count_test = None
    if args.count is not None:
        # --count N: some letter appears at least N times.
        # --count -N: no letter appears more than N times.
        if args.count == 0:
            sys.exit("Error: --count must be a positive or negative number, not 0.")
        if args.count > 0:
            count_test = lambda w: max(Counter(w).values()) >= args.count
        else:
            count_test = lambda w: max(Counter(w).values()) <= -args.count
    if args.palindrome:
        before_pal = count_filter
        count_filter = (lambda w: w == w[::-1] and (before_pal is None or before_pal(w)))
    tests = [t for t in (pos_filter, count_filter, count_test) if t]
    word_filter = (lambda w: all(t(w) for t in tests)) if tests else None

    if args.use_all:
        if blanks:
            sys.exit("Error: blank tiles ('?' or '_') are not supported with --use-all.")
        run_use_all(args, words, letters, affixes, required,
                    count_filter, pos_parts, pos_filter, count_test)
        return

    results = find_words(words, letters, blanks, affixes, args.min_len, args.max_len,
                         required, word_filter)

    # Always shortest to longest, then grouped by first letter;
    # --sort only orders the words within each line.
    if args.sort == "score":
        results.sort(key=lambda w: (len(w), w[0], -word_score(w, letters), w))
    else:
        results.sort(key=lambda w: (len(w), w))

    shown = results[: args.limit] if args.limit else results

    if args.plain:
        print("\n".join(shown))
        return

    if not results:
        print("No words found.")
        return

    print(f"{len(results)} word(s) found" + (f", showing {len(shown)}" if len(shown) < len(results) else "") + ":")

    def fmt(w):
        return f"{w} ({word_score(w, letters)})" if args.sort == "score" else w

    # One heading per word length; one line per first letter within that length.
    for length, by_length in groupby(shown, key=len):
        print(f"\n=== {length} letters ===")
        for _, line in groupby(by_length, key=lambda w: w[0]):
            print("  " + ", ".join(fmt(w) for w in line))

if __name__ == "__main__":
    main()
